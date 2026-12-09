#include <string.h>
#include <math.h>
#include "esp_err.h"
#include "esp_log.h"
#include "esp_idf_version.h"
#include "nvs_flash.h"
#include "esp_adc/adc_continuous.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "soc/soc_caps.h"
#include "app.h"
#include "smi_proc.h"
#include "fft.h"

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 2, 0)
#define SMI_ADC_ATTEN ADC_ATTEN_DB_12
#else
#define SMI_ADC_ATTEN ADC_ATTEN_DB_11
#endif

#define ADC_FRAME_SAMPLES 256
#define ADC_FRAME_BYTES   (ADC_FRAME_SAMPLES * SOC_ADC_DIGI_RESULT_BYTES)

volatile int32_t  g_count;
volatile uint32_t g_events, g_mixed, g_adc_overflow, g_stream_drop;
volatile bool     g_reset_req;
stream_entry_t    g_sring[SRING_N];
volatile uint32_t g_s_head, g_s_tail;

static smi_event_t       s_ev[EVRING_N];
static volatile uint32_t s_ev_head, s_ev_tail;
static disp_col_t        s_disp[DISP_COLS];
static uint32_t          s_disp_head;
static portMUX_TYPE      s_disp_mux = portMUX_INITIALIZER_UNLOCKED;

static adc_continuous_handle_t s_adc;
static int16_t    s_lut[4096];
static uint8_t    s_adc_buf[ADC_FRAME_BYTES] __attribute__((aligned(4)));
static smi_proc_t s_proc;

/* ---------- lock-free SPSC rings ---------- */
static void sring_push(const stream_entry_t *e)
{
    uint32_t h = g_s_head;
    if (h - __atomic_load_n(&g_s_tail, __ATOMIC_ACQUIRE) >= SRING_N) { g_stream_drop++; return; }
    g_sring[h & (SRING_N - 1)] = *e;
    __atomic_store_n(&g_s_head, h + 1, __ATOMIC_RELEASE);
}

static void evring_push(const smi_event_t *e)
{
    uint32_t h = s_ev_head;
    if (h - __atomic_load_n(&s_ev_tail, __ATOMIC_ACQUIRE) >= EVRING_N) return;
    s_ev[h % EVRING_N] = *e;
    __atomic_store_n(&s_ev_head, h + 1, __ATOMIC_RELEASE);
}

bool evring_pop(smi_event_t *e)
{
    uint32_t t = s_ev_tail;
    if (t == __atomic_load_n(&s_ev_head, __ATOMIC_ACQUIRE)) return false;
    *e = s_ev[t % EVRING_N];
    __atomic_store_n(&s_ev_tail, t + 1, __ATOMIC_RELEASE);
    return true;
}

/* ---------- OLED history ---------- */
static void disp_push(int32_t count, int32_t cmin, int32_t cmax, int16_t vmin, int16_t vmax)
{
    portENTER_CRITICAL(&s_disp_mux);
    disp_col_t *c = &s_disp[s_disp_head % DISP_COLS];
    c->count = count; c->count_min = cmin; c->count_max = cmax;
    c->vmin = vmin; c->vmax = vmax;
    s_disp_head++;
    portEXIT_CRITICAL(&s_disp_mux);
}

static void disp_reset(void)
{
    portENTER_CRITICAL(&s_disp_mux);
    s_disp_head = 0;
    portEXIT_CRITICAL(&s_disp_mux);
}

void disp_snapshot(disp_col_t *out, uint32_t *n_out)
{
    portENTER_CRITICAL(&s_disp_mux);
    const uint32_t h = s_disp_head;
    const uint32_t n = h < DISP_COLS ? h : DISP_COLS;
    for (uint32_t i = 0; i < n; i++) out[i] = s_disp[(h - n + i) % DISP_COLS];
    portEXIT_CRITICAL(&s_disp_mux);
    *n_out = n;
}

/* ---------- ADC ---------- */
static bool IRAM_ATTR adc_ovf_cb(adc_continuous_handle_t h, const adc_continuous_evt_data_t *e, void *arg)
{
    g_adc_overflow++;
    return false;
}

static void build_lut(void)
{
    adc_cali_handle_t cali = NULL;
    adc_cali_curve_fitting_config_t cfg = {
        .unit_id = ADC_UNIT_1,
        .atten = SMI_ADC_ATTEN,
        .bitwidth = ADC_BITWIDTH_12,
    };
    if (adc_cali_create_scheme_curve_fitting(&cfg, &cali) == ESP_OK) {
        for (int i = 0; i < 4096; i++) {
            int mv = 0;
            adc_cali_raw_to_voltage(cali, i, &mv);
            s_lut[i] = (int16_t)mv;
        }
        adc_cali_delete_scheme_curve_fitting(cali);
    } else {
        for (int i = 0; i < 4096; i++) s_lut[i] = (int16_t)(i * 3100 / 4095);
    }
}

static void adc_start(uint32_t fs)
{
    adc_continuous_handle_cfg_t hc = {
        .max_store_buf_size = ADC_FRAME_BYTES * 8,
        .conv_frame_size = ADC_FRAME_BYTES,
    };
    ESP_ERROR_CHECK(adc_continuous_new_handle(&hc, &s_adc));
    adc_digi_pattern_config_t pat = {
        .atten = SMI_ADC_ATTEN,
        .channel = SMI_ADC_CHANNEL,
        .unit = ADC_UNIT_1,
        .bit_width = SOC_ADC_DIGI_MAX_BITWIDTH,
    };
    adc_continuous_config_t cfg = {
        .pattern_num = 1,
        .adc_pattern = &pat,
        .sample_freq_hz = fs,
        .conv_mode = ADC_CONV_SINGLE_UNIT_1,
        .format = ADC_DIGI_OUTPUT_FORMAT_TYPE2,
    };
    ESP_ERROR_CHECK(adc_continuous_config(s_adc, &cfg));
    adc_continuous_evt_cbs_t cbs = { .on_pool_ovf = adc_ovf_cb };
    ESP_ERROR_CHECK(adc_continuous_register_event_callbacks(s_adc, &cbs, NULL));
    ESP_ERROR_CHECK(adc_continuous_start(s_adc));
}

static void adc_stop(void)
{
    adc_continuous_stop(s_adc);
    adc_continuous_deinit(s_adc);
    s_adc = NULL;
}

static uint32_t disp_dec_for(const smi_params_t *p)
{
    uint64_t d = (uint64_t)p->fs_hz * p->span_ms / 1000u / DISP_COLS;
    return d < 1 ? 1 : (uint32_t)d;
}

static int16_t sat16(float v)
{
    long r = lroundf(v);
    if (r > 32767) r = 32767;
    if (r < -32767) r = -32767;
    return (int16_t)r;
}

static void adc_task(void *arg)
{
    smi_params_t p;
    uint32_t ver = params_get(&p);
    smi_init(&s_proc, &p, false);
    adc_start(p.fs_hz);
    uint32_t ddec = disp_dec_for(&p), dn = 0;
    int16_t vmin = INT16_MAX, vmax = INT16_MIN;
    int32_t cmin = INT32_MAX, cmax = INT32_MIN;
    smi_out_t o;
    uint32_t fft_ovf_seen = g_adc_overflow;

    for (;;) {
        if (params_version() != ver) {
            smi_params_t np;
            ver = params_get(&np);
            const bool fs_changed = np.fs_hz != p.fs_hz;
            if (fs_changed) { adc_stop(); adc_start(np.fs_hz); }
            if (fs_changed || np.median != p.median || np.window != p.window) {
                smi_init(&s_proc, &np, true);
            } else {
                smi_update_light(&s_proc, &np);
            }
            if (fs_changed || np.median != p.median || np.window != p.window ||
                np.hp_hz != p.hp_hz || np.thr_mv != p.thr_mv ||
                np.merge_gap != p.merge_gap || np.polarity != p.polarity ||
                np.wavelength_nm != p.wavelength_nm || np.fft_dec != p.fft_dec) fft_discontinuity();
            if (fs_changed || np.span_ms != p.span_ms) disp_reset();
            p = np;
            ddec = disp_dec_for(&p);
            dn = 0; vmin = INT16_MAX; vmax = INT16_MIN;
            cmin = INT32_MAX; cmax = INT32_MIN;
        }
        if (g_reset_req) {
            g_reset_req = false;
            s_proc.count = 0;
            /* Restart the index and pending groups as well: host FFT must
             * see a segment break instead of transforming a reset step. */
            smi_init(&s_proc, &p, true);
            fft_discontinuity();
            disp_reset();
            dn = 0; vmin = INT16_MAX; vmax = INT16_MIN;
            cmin = INT32_MAX; cmax = INT32_MIN;
        }

        uint32_t got = 0;
        if (adc_continuous_read(s_adc, s_adc_buf, sizeof s_adc_buf, &got, 100) != ESP_OK) continue;

        if (g_adc_overflow != fft_ovf_seen) {
            /* The exact location of lost samples in the DMA pool is unknown.
             * Discard this read and the queued pool instead of pretending
             * samples on both sides of the loss are uniformly spaced. */
            adc_stop();
            fft_ovf_seen = g_adc_overflow;
            adc_start(p.fs_hz);
            smi_init(&s_proc, &p, true);
            fft_discontinuity();
            disp_reset();
            dn = 0; vmin = INT16_MAX; vmax = INT16_MIN;
            cmin = INT32_MAX; cmax = INT32_MIN;
            continue;
        }
        for (uint32_t i = 0; i + SOC_ADC_DIGI_RESULT_BYTES <= got; i += SOC_ADC_DIGI_RESULT_BYTES) {
            const adc_digi_output_data_t *d = (const adc_digi_output_data_t *)&s_adc_buf[i];
            if (d->type2.channel != SMI_ADC_CHANNEL) continue;
            const int16_t mv = s_lut[d->type2.data & 0xFFF];

            if (!smi_push(&s_proc, mv, &o)) continue;
            fft_push_count(o.count, (uint32_t)o.index, p.fs_hz, p.wavelength_nm, p.fft_dec);
            if (o.has_event) evring_push(&o.ev);

            if (p.stream_on && (o.index % p.stream_dec) == 0) {
                stream_entry_t se = {
                    .index = (uint32_t)o.index, .fs = p.fs_hz, .count = o.count,
                    .raw = o.raw, .filt = o.filt, .score = sat16(o.score * 10.0f),
                    .dec = p.stream_dec,
                };
                sring_push(&se);
            }
            if (o.filt < vmin) vmin = o.filt;
            if (o.filt > vmax) vmax = o.filt;
            if (o.count < cmin) cmin = o.count;
            if (o.count > cmax) cmax = o.count;
            if (++dn >= ddec) {
                disp_push(o.count, cmin, cmax, vmin, vmax);
                dn = 0; vmin = INT16_MAX; vmax = INT16_MIN;
                cmin = INT32_MAX; cmax = INT32_MIN;
            }
        }
        g_count = s_proc.count;
        g_events = s_proc.n_events;
        g_mixed = s_proc.n_mixed;
    }
}

void app_main(void)
{
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        nvs_flash_erase();
        e = nvs_flash_init();
    }
    ESP_ERROR_CHECK(e);
    params_load();
    build_lut();
    fft_init();
    comm_init();
    esp_log_level_set("*", ESP_LOG_ERROR);       /* keep binary link clean */
    esp_log_level_set("i2c.master", ESP_LOG_NONE);
    ui_init();

    xTaskCreatePinnedToCore(adc_task,  "adc",  4096, NULL, 20, NULL, 1);
    xTaskCreatePinnedToCore(comm_task, "comm", 4096, NULL, 8,  NULL, 0);
    xTaskCreatePinnedToCore(ui_task,   "ui",   6144, NULL, 5,  NULL, 0);
}
