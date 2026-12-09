#include <stdio.h>
#include <string.h>
#include <math.h>
#include "esp_timer.h"
#include "app.h"
#include "oled.h"
#include "fft.h"
#include "version.h"
#include "boot_logo.h"

typedef enum { PG_DISP = 0, PG_WAVE, PG_FFT, PG_MENU } page_t;
enum { EV_NONE = 0, EV_SHORT, EV_LONG, EV_REPEAT };

typedef struct {
    gpio_num_t pin;
    bool raw, stable, long_fired;
    uint32_t t_change, t_press, t_rep;
} btn_t;

static btn_t s_btn[3] = { { .pin = PIN_SW1 }, { .pin = PIN_SW2 }, { .pin = PIN_SW3 } };

enum { MI_MEDIAN, MI_WINDOW, MI_HP, MI_THR, MI_GAP, MI_POL, MI_WL, MI_FS, MI_SPAN, MI_DEC, MI_STREAM,
       MI_FFT_DEC, MI_FFT_MIN, MI_FFT_MAX, MI_RESET, MI_DEFAULTS, MI_FW, MI_HW, MI_COUNT };
static const char *const MI_NAME[MI_COUNT] = {
    "Median", "Window", "Score HP", "Threshold", "Merge gap", "Polarity", "Lambda", "Sample rate",
    "OLED span", "Stream dec", "Stream", "FFT dec", "FFT low", "FFT high", "Reset count", "Defaults", "Firmware", "Hardware" };
static const uint32_t HP_LIST[]   = { 0, 1, 2, 5, 10, 20, 30, 50, 80, 100, 150, 200, 300, 500, 1000, 2000 };
static const uint32_t FS_LIST[]   = { 2000, 5000, 10000, 20000, 40000, 80000 };
static const uint32_t SPAN_LIST[] = { 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 30000, 60000 };
static const uint32_t DEC_LIST[]  = { 1, 2, 4, 5, 8, 10, 20, 50, 100 };
#define NELEM(a) ((int)(sizeof(a) / sizeof((a)[0])))

static page_t     s_page = PG_DISP, s_ret_page = PG_DISP;
static int        s_sel;
static bool       s_hold;
static disp_col_t s_cols[DISP_COLS];
static uint32_t   s_ncols;
static double     s_history_ms;
static float      s_history_wavelength = 655.0f;
static float      s_plot[DISP_COLS];
static float      s_fftv[FFT_N / 2];
static char       s_toast[28];
static uint32_t   s_toast_until;

static uint32_t now_ms(void) { return (uint32_t)(esp_timer_get_time() / 1000); }

static void toast(const char *t)
{
    strlcpy(s_toast, t, sizeof s_toast);
    s_toast_until = now_ms() + 1200;
}

static int btn_poll(btn_t *b, uint32_t now, bool repeat)
{
    const bool pressed = gpio_get_level(b->pin) == 0;
    int ev = EV_NONE;
    if (pressed != b->raw) { b->raw = pressed; b->t_change = now; }
    if (pressed != b->stable && now - b->t_change >= 25) {
        b->stable = pressed;
        if (pressed) {
            b->t_press = now;
            b->long_fired = false;
        } else if (!b->long_fired) {
            ev = EV_SHORT;
        }
    }
    if (b->stable && !b->long_fired && now - b->t_press >= 700) {
        b->long_fired = true;
        b->t_rep = now + 150;
        ev = EV_LONG;
    } else if (b->stable && b->long_fired && repeat && (int32_t)(now - b->t_rep) >= 0) {
        b->t_rep = now + 120;
        ev = EV_REPEAT;
    }
    return ev;
}

static uint32_t list_step(const uint32_t *l, int n, uint32_t cur, int dir)
{
    int best = 0;
    for (int i = 0; i < n; i++) {
        if (l[i] <= cur) best = i;
    }
    int j = best + dir;
    if (dir < 0 && l[best] < cur) j = best;
    if (dir > 0 && l[0] > cur) j = 0;
    if (j < 0) j = 0;
    if (j >= n) j = n - 1;
    return l[j];
}


/* ---------------- settings ---------------- */
static void menu_value(int it, const smi_params_t *p, char *b, size_t n)
{
    switch (it) {
    case MI_FW: snprintf(b, n, "%s", SMI_FIRMWARE_VERSION); break;
    case MI_HW: snprintf(b, n, "%s", SMI_HARDWARE_VERSION); break;
    case MI_MEDIAN:  snprintf(b, n, "%u", (unsigned)p->median); break;
    case MI_WINDOW:  snprintf(b, n, "%u", (unsigned)p->window); break;
    case MI_FFT_DEC: snprintf(b, n, "%u", (unsigned)p->fft_dec); break;
    case MI_FFT_MIN: snprintf(b, n, "%.1fHz", p->fft_min_hz); break;
    case MI_FFT_MAX: snprintf(b, n, "%.1fHz", p->fft_max_hz); break;
    case MI_HP:
        if (p->hp_hz <= 0.0f) snprintf(b, n, "OFF");
        else snprintf(b, n, "%.1fHz", p->hp_hz);
        break;
    case MI_THR:     snprintf(b, n, "%.1fmV", p->thr_mv); break;
    case MI_GAP:     snprintf(b, n, "%u", (unsigned)p->merge_gap); break;
    case MI_POL:     snprintf(b, n, "%s", p->polarity > 0 ? "+1" : "-1"); break;
    case MI_WL:      snprintf(b, n, "%.0fnm", p->wavelength_nm); break;
    case MI_FS:      snprintf(b, n, "%.1fkHz", p->fs_hz / 1000.0f); break;
    case MI_SPAN:    snprintf(b, n, "%ums", (unsigned)p->span_ms); break;
    case MI_DEC:     snprintf(b, n, "%u", (unsigned)p->stream_dec); break;
    case MI_STREAM:  snprintf(b, n, "%s", p->stream_on ? "ON" : "OFF"); break;
    default:         snprintf(b, n, "[SW3]"); break;
    }
}

static void menu_adjust(int dir, bool is_short)
{
    smi_params_t p;
    params_get(&p);
    switch (s_sel) {
    case MI_MEDIAN: {
        int m = (int)p.median + 2 * dir;
        p.median = (uint16_t)(m < 1 ? 1 : m);
        break;
    }
    case MI_WINDOW: {
        int w = (int)p.window + dir;
        p.window = (uint16_t)(w < 10 ? 10 : w);
        break;
    }
    case MI_FFT_DEC: {
        int d = (int)p.fft_dec + dir;
        p.fft_dec = (uint32_t)(d < 1 ? 1 : d);
        break;
    }
    case MI_FFT_MIN:
    case MI_FFT_MAX: {
        float *v = s_sel == MI_FFT_MIN ? &p.fft_min_hz : &p.fft_max_hz;
        float step = *v < 100.0f ? 1.0f : (*v < 1000.0f ? 10.0f : 100.0f);
        *v += dir * step;
        break;
    }
    case MI_HP:
        p.hp_hz = (float)list_step(HP_LIST, NELEM(HP_LIST), (uint32_t)p.hp_hz, dir);
        break;
    case MI_THR: {
        float st = p.thr_mv < 10.0f ? 0.5f : (p.thr_mv < 50.0f ? 1.0f : (p.thr_mv < 200.0f ? 5.0f : 20.0f));
        p.thr_mv += st * (float)dir;
        break;
    }
    case MI_GAP: {
        int st = p.merge_gap < 50 ? 1 : (p.merge_gap < 500 ? 10 : 50);
        int g = (int)p.merge_gap + st * dir;
        p.merge_gap = (uint16_t)(g < 0 ? 0 : g);
        break;
    }
    case MI_POL:
        if (!is_short) return;
        p.polarity = (int8_t)(-p.polarity);
        break;
    case MI_WL:
        p.wavelength_nm += (float)dir;
        break;
    case MI_FS:
        if (!is_short) return;
        p.fs_hz = list_step(FS_LIST, NELEM(FS_LIST), p.fs_hz, dir);
        break;
    case MI_SPAN:
        p.span_ms = (uint16_t)list_step(SPAN_LIST, NELEM(SPAN_LIST), p.span_ms, dir);
        break;
    case MI_DEC:
        p.stream_dec = (uint16_t)list_step(DEC_LIST, NELEM(DEC_LIST), p.stream_dec, dir);
        break;
    case MI_STREAM:
        if (!is_short) return;
        p.stream_on = !p.stream_on;
        break;
    case MI_RESET:
        if (is_short && dir > 0) {
            g_reset_req = true;
            toast("Count reset");
        }
        return;
    case MI_DEFAULTS:
        if (!(is_short && dir > 0)) return;
        params_defaults(&p);
        toast("Defaults loaded");
        break;
    default:
        return;
    }
    params_clamp(&p);
    params_put(&p);
}

static void span_step(int dir)
{
    smi_params_t p;
    params_get(&p);
    p.span_ms = (uint16_t)list_step(SPAN_LIST, NELEM(SPAN_LIST), p.span_ms, dir);
    params_put(&p);
    char t[24];
    snprintf(t, sizeof t, "Span %ums", (unsigned)p.span_ms);
    toast(t);
}

/* ---------------- pages ---------------- */
static void plot_line(const float *v, int n, int ytop, int ybot)
{
    float lo = v[0], hi = v[0];
    for (int i = 1; i < n; i++) {
        if (v[i] < lo) lo = v[i];
        if (v[i] > hi) hi = v[i];
    }
    if (hi - lo < 1e-6f) { hi += 1.0f; lo -= 1.0f; }
    const int x0 = DISP_COLS - n;
    int py = 0;
    for (int i = 0; i < n; i++) {
        const int y = ybot - (int)lroundf((v[i] - lo) / (hi - lo) * (float)(ybot - ytop));
        if (i) oled_line(x0 + i - 1, py, x0 + i, y);
        else oled_pixel(x0, y, true);
        py = y;
    }
}

/* Positive excursion size; compact enough for a 128x64 display. */
static void fmt_amplitude(char *s, size_t n, double nm)
{
    const char *unit = "nm";
    if (nm >= 1e9) { nm *= 1e-9; unit = "m"; }
    else if (nm >= 1e6) { nm *= 1e-6; unit = "mm"; }
    else if (nm >= 1e3) { nm *= 1e-3; unit = "um"; }
    snprintf(s, n, "%.3g%s", nm, unit);
}

/* Keep the signed displacement within 10 large glyphs (120 pixels). */
static void fmt_large_displacement(char *s, size_t n, double nm)
{
    const double a = fabs(nm);
    if (a < 1000.0) snprintf(s, n, "%+.1fnm", nm);
    else if (a < 1e6) snprintf(s, n, "%+.2fum", nm * 1e-3);
    else if (a < 1e9) snprintf(s, n, "%+.2fmm", nm * 1e-6);
    else snprintf(s, n, "%+.2fm", nm * 1e-9);
}

static void draw_disp(const smi_params_t *p)
{
    char s[32], pv[16];
    const int n = (int)s_ncols;
    /* In HOLD, show the same stored count and extrema as the frozen trace. */
    const int32_t cnt = s_hold && n ? s_cols[n-1].count : g_count;
    snprintf(s, sizeof s, "N:%+ld", (long)cnt);
    oled_text(0, 0, s, 1);
    fmt_large_displacement(s, sizeof s, (double)cnt * s_history_wavelength * 0.5);
    oled_text(0, 9, s, 2);
    if (s_hold) oled_text(104, 0, "HOLD", 1);
    if (!n) { oled_text(0, 32, "Waiting for data", 1); return; }
    int32_t lo = s_cols[0].count_min, hi = s_cols[0].count_max;
    for (int i = 0; i < n; i++) {
        if (s_cols[i].count_min < lo) lo = s_cols[i].count_min;
        if (s_cols[i].count_max > hi) hi = s_cols[i].count_max;
        s_plot[i] = (float)((int64_t)s_cols[i].count - s_cols[0].count);
    }
    const double pp = (double)((int64_t)hi - lo) * (double)s_history_wavelength * 0.5;
    fmt_amplitude(pv, sizeof pv, pp);
    snprintf(s, sizeof s, "PP:%s", pv);
    oled_text(0, 27, s, 1);
    (void)p;
    snprintf(s, sizeof s, "%.0fms", s_history_ms);
    oled_text(128 - oled_text_width(s, 1), 27, s, 1);
    if (n >= 2) plot_line(s_plot, n, 38, 63);
}

static void draw_wave(const smi_params_t *p)
{
    char s[32];
    snprintf(s, sizeof s, "WAVE %ums", (unsigned)p->span_ms);
    oled_text(0, 0, s, 1);
    snprintf(s, sizeof s, "thr%.0f", p->thr_mv);
    oled_text(128 - oled_text_width(s, 1), 0, s, 1);
    const int n = (int)s_ncols;
    if (n < 2) { oled_text(0, 30, "Waiting for data", 1); return; }
    int lo = s_cols[0].vmin, hi = s_cols[0].vmax;
    for (int i = 1; i < n; i++) {
        if (s_cols[i].vmin < lo) lo = s_cols[i].vmin;
        if (s_cols[i].vmax > hi) hi = s_cols[i].vmax;
    }
    snprintf(s, sizeof s, "%d..%d mV", lo, hi);
    oled_text(0, 8, s, 1);
    if (hi - lo < 2) { hi += 1; lo -= 1; }
    const int yt = 17, yb = 63, x0 = DISP_COLS - n;
    for (int i = 0; i < n; i++) {
        const int ya = yb - (s_cols[i].vmax - lo) * (yb - yt) / (hi - lo);
        const int yc = yb - (s_cols[i].vmin - lo) * (yb - yt) / (hi - lo);
        oled_vline(x0 + i, ya, yc);
    }
}

static void draw_fft(const smi_params_t *p)
{
    char s[32];
    const char *mode = g_fft_auto ? "AUTO" : (g_fft_state == FFT_CAPTURING ? "WAIT" : "SNGL");
    if (g_fft_seq == 0) {
        oled_text(0, 0, "DISP FFT (nm)", 1);
        oled_text(0, 24, "SW3: capture", 1);
        oled_text(0, 36, "SW2: auto on/off", 1);
        return;
    }
    xSemaphoreTake(g_fft_lock, portMAX_DELAY);
    memcpy(s_fftv, g_fft_mag, sizeof s_fftv);
    const float pk = g_fft_peak_hz;
    const float fs = g_fft_res_fs;
    const uint32_t fft_dec = g_fft_res_dec;
    const float lo = g_fft_res_min_hz, hi = g_fft_res_max_hz;
    xSemaphoreGive(g_fft_lock);
    (void)p;
    oled_text(0, 0, "FFT peak", 1);
    if (!isfinite(pk)) snprintf(s, sizeof s, "-- Hz");
    else if (pk < 1000.0f) snprintf(s, sizeof s, "%.2fHz", pk);
    else snprintf(s, sizeof s, "%.2fkHz", pk / 1000.0f);
    oled_text(0, 10, s, 2);
    oled_text(128 - oled_text_width(mode, 1), 0, mode, 1);
    snprintf(s, sizeof s, "df%.2f D%u", fs / FFT_N, (unsigned)fft_dec);
    oled_text(0, 27, s, 1);
    snprintf(s, sizeof s, "%.0f..%.0fHz", lo, hi);
    oled_text(0, 56, s, 1);
    float col[DISP_COLS] = {0};
    float peak = 0.0f;
    int nbins = 0;
    for (int k = 1; k < FFT_N / 2; k++) {
        const float f = (float)k * fs / FFT_N;
        if (f < lo || f > hi || hi <= lo) continue;
        nbins++;
        int c = (int)((f - lo) / (hi - lo) * DISP_COLS);
        if (c >= DISP_COLS) c = DISP_COLS - 1;
        if (s_fftv[k] > col[c]) col[c] = s_fftv[k];
        if (s_fftv[k] > peak) peak = s_fftv[k];
    }
    /* Spectrum visibility is independent of dominant-peak validity.
     * Zero/no in-band data is represented by the baseline, not hidden. */
    oled_line(0, 55, 127, 55);
    if (!nbins || peak <= 1e-9f) return;
    /* Relative dB bars; g_fft_mag and the transmitted spectrum remain nm. */
    for (int c = 0; c < DISP_COLS; c++) {
        if (col[c] <= 0.0f) continue;
        int h = (int)((20.0f * log10f(col[c] / peak) + 60.0f) / 60.0f * 20.0f);
        if (h < 0) h = 0;
        if (h > 20) h = 20;
        if (h) oled_vline(c, 55 - h, 55);
    }
}

static void draw_menu(const smi_params_t *p)
{
    char t[24], v[16];
    snprintf(t, sizeof t, "SETTINGS %d/%d", s_sel + 1, MI_COUNT);
    oled_text(0, 0, t, 1);
    oled_invert_rect(0, 0, 128, 8);
    int first = s_sel - 2;
    if (first > MI_COUNT - 6) first = MI_COUNT - 6;
    if (first < 0) first = 0;
    for (int r = 0; r < 6 && first + r < MI_COUNT; r++) {
        const int it = first + r, y = 8 + r * 8;
        oled_text(2, y, MI_NAME[it], 1);
        menu_value(it, p, v, sizeof v);
        oled_text(126 - oled_text_width(v, 1), y, v, 1);
        if (it == s_sel) oled_invert_rect(0, y, 128, 8);
    }
    oled_text(0, 56, "S1 next S2- S3+ L:ok", 1);
}

static void draw_toast(uint32_t now)
{
    if ((int32_t)(s_toast_until - now) <= 0) return;
    int w = oled_text_width(s_toast, 1) + 8;
    if (w > 128) w = 128;
    const int x = (128 - w) / 2;
    oled_fill_rect(x, 44, w, 14, false);
    oled_text(x + 4, 47, s_toast, 1);
    oled_invert_rect(x, 44, w, 14);
}

static void handle_buttons(int e1, int e2, int e3)
{
    if (s_page == PG_MENU) {
        if (e1 == EV_SHORT) {
            s_sel = (s_sel + 1) % MI_COUNT;
        } else if (e1 == EV_LONG) {
            s_page = s_ret_page;
            toast(params_save() ? "Saved" : "Save failed");
        }
        if (e2 != EV_NONE) menu_adjust(-1, e2 == EV_SHORT);
        if (e3 != EV_NONE) menu_adjust(+1, e3 == EV_SHORT);
        return;
    }
    if (e1 == EV_SHORT) {
        s_page = (page_t)((s_page + 1) % 3);
        s_hold = false;
        return;
    }
    if (e1 == EV_LONG) {
        s_ret_page = s_page;
        s_page = PG_MENU;
        return;
    }
    switch (s_page) {
    case PG_DISP:
        if (e2 == EV_SHORT) s_hold = !s_hold;
        if (e3 == EV_SHORT) toast("Hold SW3 = reset");
        else if (e3 == EV_LONG) { g_reset_req = true; toast("Count reset"); }
        break;
    case PG_WAVE:
        if (e2 != EV_NONE) span_step(-1);
        if (e3 != EV_NONE) span_step(+1);
        break;
    case PG_FFT:
        if (e2 == EV_SHORT) {
            g_fft_auto = !g_fft_auto;
            if (g_fft_auto) fft_request();
            toast(g_fft_auto ? "FFT auto ON" : "FFT auto OFF");
        }
        if (e3 == EV_SHORT) { fft_request(); toast("FFT capture"); }
        break;
    default:
        break;
    }
}

void ui_init(void)
{
    gpio_config_t io = {
        .pin_bit_mask = (1ULL << PIN_SW1) | (1ULL << PIN_SW2) | (1ULL << PIN_SW3),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&io);
    oled_init();
    oled_clear();
    for (int y = 0; y < 64; y++)
        for (int x = 0; x < 128; x++)
            oled_pixel(x, y, (SMI_BOOT_LOGO[x + (y >> 3) * 128] >> (y & 7)) & 1u);
    oled_flush();
}

void ui_task(void *arg)
{
    uint32_t last_draw = 0;
    vTaskDelay(pdMS_TO_TICKS(1500));
    for (;;) {
        const uint32_t now = now_ms();
        const int e1 = btn_poll(&s_btn[0], now, false);
        const int e2 = btn_poll(&s_btn[1], now, true);
        const int e3 = btn_poll(&s_btn[2], now, true);
        handle_buttons(e1, e2, e3);
        fft_service();
        if (now - last_draw >= 50) {
            last_draw = now;
            smi_params_t p;
            params_get(&p);
            if (!s_hold) {
                disp_snapshot(s_cols, &s_ncols);
                uint64_t dec = (uint64_t)p.fs_hz * p.span_ms / 1000u / DISP_COLS;
                if (!dec) dec = 1;
                s_history_ms = (double)s_ncols * dec * 1000.0 / p.fs_hz;
                s_history_wavelength = p.wavelength_nm;
            }
            oled_clear();
            switch (s_page) {
            case PG_DISP: draw_disp(&p); break;
            case PG_WAVE: draw_wave(&p); break;
            case PG_FFT:  draw_fft(&p);  break;
            default:      draw_menu(&p); break;
            }
            draw_toast(now);
            oled_flush();
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
