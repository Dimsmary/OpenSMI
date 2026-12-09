/* Binary frames MCU->PC:  A5 5A | type | len(u16 LE) | payload | CRC16-CCITT(0xFFFF) over type..payload
 * ASCII commands PC->MCU (one per line):
 *   GET | SET <key> <value> | RESET | FFT | FFTAUTO 0/1 | SAVE | DEFAULT | PING
 *   keys: fs median window thr gap pol stream wl dec span hp fft_min fft_max fft_dec                 */
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include "esp_err.h"
#include "app.h"
#include "fft.h"
#include "version.h"
#if SMI_USE_USB_SERIAL_JTAG
#include "driver/usb_serial_jtag.h"
#else
#include "driver/uart.h"
#endif

enum { FT_DATA = 1, FT_EVENT = 2, FT_FFT = 3, FT_PARAMS = 4, FT_STATUS = 5, FT_TEXT = 6, FT_DISP_FFT = 7, FT_DECIM_FFT = 8, FT_INFO = 9 };
#define MAX_SMP 100

typedef struct __attribute__((packed)) { uint32_t seq, first, fs; uint16_t dec, n; } data_hdr_t;
typedef struct __attribute__((packed)) { int16_t raw, filt, score; int32_t count; } data_smp_t;
typedef struct __attribute__((packed)) { uint32_t index; int8_t sign; uint8_t mixed; float jump; int32_t count; } ev_wire_t;
typedef struct __attribute__((packed)) {
    uint32_t fs; uint16_t median, window; float thr; uint16_t gap;
    int8_t pol; uint8_t stream; float wl; uint16_t dec, span;
    float hp; /* original 24-byte prefix + high-pass extension */
    float fft_min, fft_max;
    uint32_t fft_dec;
} par_wire_t;
typedef struct __attribute__((packed)) { int32_t count; uint32_t events, mixed, adc_ovf, drop; float disp_nm; } st_wire_t;
/* FT_DECIM_FFT: exact rational fs = adc_fs / dec; amplitudes in nm. */
typedef struct __attribute__((packed)) {
    uint32_t adc_fs, dec; uint16_t n; float peak, fmin, fmax;
} fft_hdr_t;
_Static_assert(sizeof(fft_hdr_t) == 22, "displacement FFT header");

_Static_assert(sizeof(data_hdr_t) == 16, "hdr");
_Static_assert(sizeof(data_smp_t) == 10, "smp");
_Static_assert(sizeof(ev_wire_t) == 14, "ev");
_Static_assert(sizeof(par_wire_t) == 40, "par");
_Static_assert(sizeof(st_wire_t) == 24, "st");

#define PAYLOAD_MAX (sizeof(fft_hdr_t) + FFT_N / 2 * sizeof(float))
static uint8_t  s_pl[PAYLOAD_MAX];
static uint8_t  s_tx[PAYLOAD_MAX + 8];
static uint32_t s_seq;
static uint32_t s_tx_drop;          /* frames the transport could not queue */
static bool     s_force_params;

static void tp_init(void)
{
#if SMI_USE_USB_SERIAL_JTAG
    usb_serial_jtag_driver_config_t c = { .tx_buffer_size = 16384, .rx_buffer_size = 1024 };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&c));
#else
    uart_config_t c = {
        .baud_rate = SMI_UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_ERROR_CHECK(uart_driver_install(UART_NUM_0, 1024, 16384, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_0, &c));
#endif
}

/* Returns true if the whole buffer was queued. On USB Serial/JTAG the driver
 * either queues the whole block or nothing, so a failure never leaves a
 * half frame in the TX ring. After a failure (host not reading / port closed)
 * frames are dropped for TP_HOLD_MS so comm_task is not blocked on every frame. */
#define TP_WRITE_TIMEOUT_MS 20
#define TP_HOLD_MS          100

static bool tp_write(const uint8_t *d, size_t n)
{
#if SMI_USE_USB_SERIAL_JTAG
    static bool      hold;
    static TickType_t hold_until;
    if (hold) {
        if ((int32_t)(xTaskGetTickCount() - hold_until) < 0) return false;
        hold = false;
    }
    if (usb_serial_jtag_write_bytes(d, n, pdMS_TO_TICKS(TP_WRITE_TIMEOUT_MS)) != (int)n) {
        hold = true;
        hold_until = xTaskGetTickCount() + pdMS_TO_TICKS(TP_HOLD_MS);
        return false;
    }
    return true;
#else
    return uart_write_bytes(UART_NUM_0, d, n) == (int)n;
#endif
}

static int tp_read(uint8_t *d, size_t n)
{
#if SMI_USE_USB_SERIAL_JTAG
    return usb_serial_jtag_read_bytes(d, n, 0);
#else
    return uart_read_bytes(UART_NUM_0, d, n, 0);
#endif
}

static uint16_t crc16(const uint8_t *d, size_t n)
{
    uint16_t c = 0xFFFF;
    while (n--) {
        c ^= (uint16_t)(*d++) << 8;
        for (int i = 0; i < 8; i++) c = (c & 0x8000) ? (uint16_t)((c << 1) ^ 0x1021) : (uint16_t)(c << 1);
    }
    return c;
}

static void send_frame(uint8_t type, const void *pl, uint16_t len)
{
    if (len > PAYLOAD_MAX) return;
    s_tx[0] = 0xA5; s_tx[1] = 0x5A; s_tx[2] = type;
    s_tx[3] = (uint8_t)len; s_tx[4] = (uint8_t)(len >> 8);
    memcpy(&s_tx[5], pl, len);
    const uint16_t c = crc16(&s_tx[2], len + 3u);
    s_tx[5 + len] = (uint8_t)c;
    s_tx[6 + len] = (uint8_t)(c >> 8);
    if (!tp_write(s_tx, len + 7u)) s_tx_drop++;
}

static void send_text(const char *s)
{
    size_t n = strlen(s);
    if (n > 200) n = 200;
    send_frame(FT_TEXT, s, (uint16_t)n);
}

/* Versioned newline-delimited ASCII metadata; independent of NVS settings. */
static void send_info(void)
{
    static const char info[] = SMI_INFO_PROTOCOL "\n" SMI_PROJECT_NAME "\n"
        SMI_FIRMWARE_VERSION "\n" SMI_HARDWARE_VERSION "\n" SMI_PROJECT_URL;
    send_frame(FT_INFO, info, sizeof(info) - 1);
}

static uint32_t send_params(void)
{
    smi_params_t p;
    const uint32_t v = params_get(&p);
    par_wire_t w = {
        .fs = p.fs_hz, .median = p.median, .window = p.window, .thr = p.thr_mv,
        .gap = p.merge_gap, .pol = p.polarity, .stream = p.stream_on,
        .wl = p.wavelength_nm, .dec = p.stream_dec, .span = p.span_ms, .hp = p.hp_hz,
        .fft_min = p.fft_min_hz, .fft_max = p.fft_max_hz, .fft_dec = p.fft_dec,
    };
    send_frame(FT_PARAMS, &w, sizeof w);
    return v;
}

static void send_status(void)
{
    smi_params_t p;
    params_get(&p);
    st_wire_t s = {
        .count = g_count, .events = g_events, .mixed = g_mixed,
        .adc_ovf = g_adc_overflow, .drop = g_stream_drop + s_tx_drop,
        .disp_nm = (float)g_count * p.wavelength_nm * 0.5f,
    };
    send_frame(FT_STATUS, &s, sizeof s);
}

static void send_fft(void)
{
    fft_hdr_t *h = (fft_hdr_t *)s_pl;
    xSemaphoreTake(g_fft_lock, portMAX_DELAY);
    h->adc_fs = g_fft_res_adc_fs;
    h->dec = g_fft_res_dec;
    h->n = FFT_N / 2;
    h->peak = g_fft_peak_hz;
    h->fmin = g_fft_res_min_hz;
    h->fmax = g_fft_res_max_hz;
    memcpy(s_pl + sizeof(fft_hdr_t), g_fft_mag, sizeof g_fft_mag);
    xSemaphoreGive(g_fft_lock);
    send_frame(FT_DECIM_FFT, s_pl, (uint16_t)(sizeof(fft_hdr_t) + sizeof g_fft_mag));
}

static void send_event(const smi_event_t *e)
{
    ev_wire_t w = { .index = e->index, .sign = e->sign, .mixed = e->mixed, .jump = e->jump_mv, .count = e->count };
    send_frame(FT_EVENT, &w, sizeof w);
}

static void send_stream(void)
{
    const uint32_t head = __atomic_load_n(&g_s_head, __ATOMIC_ACQUIRE);
    uint32_t tail = g_s_tail;
    while (tail != head) {
        data_hdr_t *hd = (data_hdr_t *)s_pl;
        data_smp_t *sm = (data_smp_t *)(s_pl + sizeof(data_hdr_t));
        const stream_entry_t *e0 = &g_sring[tail & (SRING_N - 1)];
        hd->seq = s_seq++;
        hd->first = e0->index;
        hd->fs = e0->fs;
        hd->dec = e0->dec;
        uint16_t n = 0;
        uint32_t expect = e0->index;
        while (tail != head && n < MAX_SMP) {
            const stream_entry_t *e = &g_sring[tail & (SRING_N - 1)];
            if (e->index != expect || e->fs != hd->fs || e->dec != hd->dec) break;
            sm[n].raw = e->raw; sm[n].filt = e->filt; sm[n].score = e->score; sm[n].count = e->count;
            n++;
            expect += e->dec;
            tail++;
        }
        hd->n = n;
        send_frame(FT_DATA, s_pl, (uint16_t)(sizeof(data_hdr_t) + n * sizeof(data_smp_t)));
        __atomic_store_n(&g_s_tail, tail, __ATOMIC_RELEASE);
    }
}

static void handle_line(char *line)
{
    char *save = NULL;
    char *cmd = strtok_r(line, " \t", &save);
    if (!cmd) return;
    char *a1 = strtok_r(NULL, " \t", &save);
    char *a2 = strtok_r(NULL, " \t", &save);

    if (!strcasecmp(cmd, "GET")) {
        s_force_params = true;
        send_info();
    } else if (!strcasecmp(cmd, "INFO") || !strcasecmp(cmd, "VERSION")) {
        send_info();
    } else if (!strcasecmp(cmd, "SET") && a1 && a2) {
        char *end = NULL;
        const float v = strtof(a2, &end);
        if (end == a2) send_text("ERR bad value");
        else if (params_set_key(a1, v)) send_text("OK");
        else send_text("ERR unknown key");
    } else if (!strcasecmp(cmd, "RESET")) {
        g_reset_req = true;
        send_text("OK count reset");
    } else if (!strcasecmp(cmd, "FFT")) {
        fft_request();
        send_text("OK fft armed");
    } else if (!strcasecmp(cmd, "FFTAUTO") && a1) {
        g_fft_auto = atoi(a1) != 0;
        if (g_fft_auto) fft_request();
        send_text(g_fft_auto ? "OK fft auto on" : "OK fft auto off");
    } else if (!strcasecmp(cmd, "SAVE")) {
        send_text(params_save() ? "OK saved" : "ERR save failed");
    } else if (!strcasecmp(cmd, "DEFAULT")) {
        smi_params_t p;
        params_defaults(&p);
        params_put(&p);
        send_text("OK defaults");
    } else if (!strcasecmp(cmd, "PING")) {
        send_text("OpenSMI ready");
    } else {
        send_text("ERR unknown command");
    }
}

void comm_init(void) { tp_init(); }

void comm_task(void *arg)
{
    static char line[96];
    int len = 0;
    uint32_t sent_ver = 0, fft_seq = 0;
    TickType_t last_st = 0;
    uint8_t rb[64];

    for (;;) {
        const int n = tp_read(rb, sizeof rb);
        for (int i = 0; i < n; i++) {
            const char c = (char)rb[i];
            if (c == '\n' || c == '\r') {
                if (len) { line[len] = 0; handle_line(line); len = 0; }
            } else if (len < (int)sizeof(line) - 1) {
                line[len++] = c;
            }
        }
        if (params_version() != sent_ver || s_force_params) {
            sent_ver = send_params();
            s_force_params = false;
        }
        send_stream();
        smi_event_t e;
        while (evring_pop(&e)) send_event(&e);
        if (g_fft_seq != fft_seq) { fft_seq = g_fft_seq; send_fft(); }
        const TickType_t now = xTaskGetTickCount();
        if (now - last_st >= pdMS_TO_TICKS(200)) { last_st = now; send_status(); }
        vTaskDelay(pdMS_TO_TICKS(5));
    }
}
