#include <string.h>
#include <stddef.h>
#include <strings.h>
#include <math.h>
#include "nvs_flash.h"
#include "nvs.h"
#include "app.h"

#define PARAM_MAGIC_V2 0x534D4902u
#define PARAM_MAGIC_V3 0x534D4903u
#define PARAM_MAGIC_V4 0x534D4904u
#define PARAM_MAGIC    0x534D4905u
typedef struct { uint32_t magic; smi_params_t p; } blob_t;
/* v2 stored exactly the first 24 bytes of smi_params_t, before hp_hz. */
_Static_assert(offsetof(smi_params_t, hp_hz) == 24, "v2 parameter layout");
_Static_assert(offsetof(blob_t, p) == 4, "NVS blob layout");
_Static_assert(offsetof(smi_params_t, fft_min_hz) == 28, "v3 parameter layout");
_Static_assert(offsetof(smi_params_t, fft_dec) == 36, "v4 parameter layout");
_Static_assert(sizeof(blob_t) == 44, "v5 NVS blob size");

static smi_params_t s_p;
static uint32_t s_ver = 1;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

static int clampi(int v, int lo, int hi) { return v < lo ? lo : (v > hi ? hi : v); }

void params_defaults(smi_params_t *p)
{
    memset(p, 0, sizeof(*p));
    p->fs_hz = 10000;
    p->median = 21;
    p->window = 25;
    p->thr_mv = 35.0f;       /* py: 0.035 V */
    p->merge_gap = 40;
    p->polarity = 1;
    p->stream_on = 1;
    p->wavelength_nm = 655.0f;
    p->stream_dec = 2;
    p->span_ms = 500;
    p->hp_hz = 20.0f;       /* initial trial value; 0 disables high-pass */
    p->fft_min_hz = 0.0f;
    p->fft_max_hz = 500.0f;
    p->fft_dec = 10;
}

void params_clamp(smi_params_t *p)
{
    if (p->fs_hz < 1000) p->fs_hz = 1000;
    if (p->fs_hz > 80000) p->fs_hz = 80000;
    int m = clampi(p->median, 1, SMI_MAX_MEDIAN);
    if (!(m & 1)) m = (m + 1 > SMI_MAX_MEDIAN) ? m - 1 : m + 1;
    p->median = (uint16_t)m;
    p->window = (uint16_t)clampi(p->window, 10, SMI_MAX_WINDOW);
    if (!isfinite(p->thr_mv)) p->thr_mv = 35.0f;
    p->thr_mv = fminf(fmaxf(p->thr_mv, 0.5f), 3000.0f);
    p->merge_gap = (uint16_t)clampi(p->merge_gap, 0, 5000);
    p->polarity = p->polarity < 0 ? -1 : 1;
    p->stream_on = p->stream_on ? 1 : 0;
    if (!isfinite(p->wavelength_nm)) p->wavelength_nm = 655.0f;
    p->wavelength_nm = fminf(fmaxf(p->wavelength_nm, 200.0f), 2000.0f);
    p->stream_dec = (uint16_t)clampi(p->stream_dec, 1, 1000);
    p->span_ms = (uint16_t)clampi(p->span_ms, 10, 60000);
    if (!isfinite(p->hp_hz)) p->hp_hz = 0.0f;
    p->hp_hz = fminf(fmaxf(p->hp_hz, 0.0f), fminf(2000.0f, 0.2f * p->fs_hz));
    if (p->hp_hz > 0.0f && p->hp_hz < 0.1f) p->hp_hz = 0.1f;
    p->fft_dec = (uint32_t)clampi((int)p->fft_dec, 1,
                                  (int)(p->fs_hz / 2u < 1000u ? p->fs_hz / 2u : 1000u));
    const float fft_nyquist = 0.5f * p->fs_hz / p->fft_dec;
    if (!isfinite(p->fft_min_hz)) p->fft_min_hz = 0.0f;
    if (!isfinite(p->fft_max_hz)) p->fft_max_hz = 500.0f;
    p->fft_max_hz = fminf(fmaxf(p->fft_max_hz, 1.0f), fft_nyquist);
    p->fft_min_hz = fminf(fmaxf(p->fft_min_hz, 0.0f), p->fft_max_hz - 1.0f);
}

uint32_t params_get(smi_params_t *out)
{
    portENTER_CRITICAL(&s_mux);
    *out = s_p;
    uint32_t v = s_ver;
    portEXIT_CRITICAL(&s_mux);
    return v;
}

void params_put(const smi_params_t *p)
{
    portENTER_CRITICAL(&s_mux);
    s_p = *p;
    s_ver++;
    portEXIT_CRITICAL(&s_mux);
}

uint32_t params_version(void) { return s_ver; }

bool params_set_key(const char *k, float v)
{
    if (!isfinite(v)) return false;
    v = fmaxf(fminf(v, 1e7f), -1e7f);
    const int iv = (int)lroundf(v);
    const int pos = iv < 0 ? 0 : iv;
    smi_params_t p;
    params_get(&p);
    if (!strcasecmp(k, "fs"))           p.fs_hz = (uint32_t)pos;
    else if (!strcasecmp(k, "median"))  p.median = (uint16_t)clampi(pos, 0, 65535);
    else if (!strcasecmp(k, "window"))  p.window = (uint16_t)clampi(pos, 0, 65535);
    else if (!strcasecmp(k, "thr"))     p.thr_mv = v;
    else if (!strcasecmp(k, "hp"))      p.hp_hz = v;
    else if (!strcasecmp(k, "fft_dec")) p.fft_dec = (uint32_t)clampi(pos, 1, 1000);
    else if (!strcasecmp(k, "fft_min")) p.fft_min_hz = v;
    else if (!strcasecmp(k, "fft_max")) p.fft_max_hz = v;
    else if (!strcasecmp(k, "gap"))     p.merge_gap = (uint16_t)clampi(pos, 0, 65535);
    else if (!strcasecmp(k, "pol"))     p.polarity = (int8_t)(v < 0 ? -1 : 1);
    else if (!strcasecmp(k, "stream"))  p.stream_on = (uint8_t)(iv != 0);
    else if (!strcasecmp(k, "wl"))      p.wavelength_nm = v;
    else if (!strcasecmp(k, "dec"))     p.stream_dec = (uint16_t)clampi(pos, 0, 65535);
    else if (!strcasecmp(k, "span"))    p.span_ms = (uint16_t)clampi(pos, 0, 65535);
    else return false;
    params_clamp(&p);
    params_put(&p);
    return true;
}

void params_load(void)
{
    smi_params_t p;
    params_defaults(&p);
    nvs_handle_t h;
    if (nvs_open("smi", NVS_READONLY, &h) == ESP_OK) {
        blob_t b = {0};
        size_t sz = sizeof b;
        if (nvs_get_blob(h, "cfg", &b, &sz) == ESP_OK) {
            if (sz == sizeof b && b.magic == PARAM_MAGIC) {
                p = b.p;
            } else if (sz == 40 && b.magic == PARAM_MAGIC_V4) {
                memcpy(&p, &b.p, offsetof(smi_params_t, fft_dec));
            } else if (sz == 32 && b.magic == PARAM_MAGIC_V3) {
                memcpy(&p, &b.p, offsetof(smi_params_t, fft_min_hz));
            } else if (sz == 28 && b.magic == PARAM_MAGIC_V2) {
                /* Keep all saved settings; hp_hz keeps the new default. */
                memcpy(&p, &b.p, offsetof(smi_params_t, hp_hz));
            }
        }
        nvs_close(h);
    }
    params_clamp(&p);
    params_put(&p);
}

bool params_save(void)
{
    blob_t b;
    memset(&b, 0, sizeof b);
    b.magic = PARAM_MAGIC;
    params_get(&b.p);
    nvs_handle_t h;
    if (nvs_open("smi", NVS_READWRITE, &h) != ESP_OK) return false;
    esp_err_t e = nvs_set_blob(h, "cfg", &b, sizeof b);
    if (e == ESP_OK) e = nvs_commit(h);
    nvs_close(h);
    return e == ESP_OK;
}
