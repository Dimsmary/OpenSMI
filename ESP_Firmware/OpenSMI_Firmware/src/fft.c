/* Displacement FFT. Capture state is owned by the ADC producer; requests
 * are atomic and publication is protected by g_fft_lock. Units: nm. */
#include <math.h>
#include <string.h>
#include "fft.h"

float             g_fft_in[FFT_N];
volatile int      g_fft_state = FFT_IDLE;
volatile uint32_t g_fft_pos, g_fft_fs, g_fft_dec;
float             g_fft_mag[FFT_N / 2];
float             g_fft_peak_hz = NAN;
float             g_fft_res_fs;
uint32_t          g_fft_res_adc_fs, g_fft_res_dec;
float             g_fft_res_min_hz, g_fft_res_max_hz;
volatile uint32_t g_fft_seq;
volatile bool     g_fft_auto;
SemaphoreHandle_t g_fft_lock;

static float s_re[FFT_N], s_im[FFT_N];
static bool s_request;
/* The following capture fields are accessed only by the ADC task. */
static bool s_restart;
static int32_t s_origin;
static uint32_t s_last_index, s_block_n;
static uint64_t s_seen;
static int64_t s_block_sum;
static float s_wavelength;
static float s_requested_min, s_requested_max;

void fft_init(void)
{
    g_fft_lock = xSemaphoreCreateMutex();
    configASSERT(g_fft_lock);
}

void fft_request(void)
{
    /* At most one pending request. Never overwrite a capture in progress. */
    __atomic_store_n(&s_request, true, __ATOMIC_RELEASE);
}

void fft_discontinuity(void) { s_restart = true; } /* ADC task only */

void fft_push_count(int32_t count, uint32_t index, uint32_t fs, float wavelength_nm, uint32_t dec)
{
    if (!fs) return;
    if (!dec) dec = 1;
    if (dec > 1000) dec = 1000;
    int state = __atomic_load_n(&g_fft_state, __ATOMIC_ACQUIRE);
    if (state == FFT_IDLE) {
        if (!__atomic_exchange_n(&s_request, false, __ATOMIC_ACQ_REL)) return;
        s_restart = true;
        __atomic_store_n(&g_fft_state, FFT_CAPTURING, __ATOMIC_RELEASE);
        state = FFT_CAPTURING;
    }
    if (state != FFT_CAPTURING) return;
    if (s_restart || fs != g_fft_fs || dec != g_fft_dec || wavelength_nm != s_wavelength ||
        (s_seen && (uint32_t)(index - s_last_index) != 1u)) {
        g_fft_pos = 0;
        s_block_n = 0;
        s_block_sum = 0;
        s_seen = 0;
        g_fft_fs = fs;
        g_fft_dec = dec;
        s_wavelength = wavelength_nm;
        s_origin = count;
        s_restart = false;
    }
    /* D-tap boxcar low-pass then decimate by D. Integer sum preserves small
     * count changes at large absolute positions; no full-rate float filtering.
     * This modest anti-alias filter is NOT a sharp brick-wall low-pass. */
    s_block_sum += (int64_t)count - s_origin;
    s_block_n++;
    s_seen++;
    s_last_index = index;
    if (s_block_n == dec) {
        g_fft_in[g_fft_pos++] = (float)((double)s_block_sum / dec * wavelength_nm * 0.5);
        s_block_n = 0;
        s_block_sum = 0;
        if (g_fft_pos == FFT_N)
            __atomic_store_n(&g_fft_state, FFT_READY, __ATOMIC_RELEASE);
    }
}

static void fft_radix2(float *re, float *im, int n)
{
    for (int i = 1, j = 0; i < n; i++) {
        int bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) {
            float t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t;
        }
    }
    for (int len = 2; len <= n; len <<= 1) {
        const float ang = -2.0f * (float)M_PI / (float)len;
        const float wr = cosf(ang), wi = sinf(ang);
        for (int i = 0; i < n; i += len) {
            float cr = 1.0f, ci = 0.0f;
            for (int k = 0; k < len / 2; k++) {
                const int a = i + k, b = a + len / 2;
                const float tr = re[b] * cr - im[b] * ci;
                const float ti = re[b] * ci + im[b] * cr;
                re[b] = re[a] - tr; im[b] = im[a] - ti;
                re[a] += tr;        im[a] += ti;
                const float nr = cr * wr - ci * wi;
                ci = cr * wi + ci * wr;
                cr = nr;
            }
        }
    }
}

/* Search only represented non-DC bins in the requested range. */
float fft_peak_in_range(const float *mag, float fs, float lo, float hi)
{
    if (!fs || !isfinite(lo) || !isfinite(hi) || hi <= lo) return NAN;
    const float df = (float)fs / FFT_N;
    int best = -1, bins = 0;
    float amp = 1e-9f;
    for (int k = 1; k < FFT_N / 2; k++) {
        const float f = k * df;
        if (f >= lo && f <= hi) bins++;
        if (f >= lo && f <= hi && isfinite(mag[k]) && mag[k] > amp) {
            best = k;
            amp = mag[k];
        }
    }
    /* A single coarse bin or a peak at the first AC bin is not a resolved
     * oscillation estimate. Do not report 78.125 Hz for a 10 Hz ramp fragment. */
    if (bins < 3 || best <= 1) return NAN;
    float delta = 0.0f;
    if (best > 1 && best < FFT_N / 2 - 1) {
        const float a = logf(mag[best-1] + 1e-9f);
        const float b = logf(mag[best] + 1e-9f);
        const float c = logf(mag[best+1] + 1e-9f);
        const float den = a - 2.0f * b + c;
        if (fabsf(den) > 1e-12f) delta = 0.5f * (a - c) / den;
        delta = fminf(fmaxf(delta, -0.5f), 0.5f);
    }
    return fminf(fmaxf((best + delta) * df, lo), hi);
}

static void update_range_locked(const smi_params_t *p)
{
    s_requested_min = p->fft_min_hz;
    s_requested_max = p->fft_max_hz;
    g_fft_res_max_hz = fminf(p->fft_max_hz, 0.5f * g_fft_res_fs);
    g_fft_res_min_hz = fminf(p->fft_min_hz, g_fft_res_max_hz);
    g_fft_peak_hz = fft_peak_in_range(g_fft_mag, g_fft_res_fs,
                                     g_fft_res_min_hz, g_fft_res_max_hz);
}

bool fft_service(void)
{
    smi_params_t p;
    params_get(&p);
    if (__atomic_load_n(&g_fft_state, __ATOMIC_ACQUIRE) != FFT_READY) {
        /* A range change also updates the last spectrum's peak, without
         * requiring a new measurement or changing its captured sample rate. */
        if (g_fft_seq && (p.fft_min_hz != s_requested_min || p.fft_max_hz != s_requested_max)) {
            xSemaphoreTake(g_fft_lock, portMAX_DELAY);
            update_range_locked(&p);
            g_fft_seq++;
            xSemaphoreGive(g_fft_lock);
        }
        return false;
    }
    const uint32_t adc_fs = g_fft_fs, dec = g_fft_dec;
    const float fs = (float)adc_fs / dec;
    double sum = 0.0;
    for (int i = 0; i < FFT_N; i++) sum += g_fft_in[i];
    const float mean = (float)(sum / FFT_N);
    float wsum = 0.0f;
    for (int i = 0; i < FFT_N; i++) {
        const float w = 0.5f - 0.5f * cosf(2.0f * (float)M_PI * i / (FFT_N - 1));
        s_re[i] = (g_fft_in[i] - mean) * w;
        s_im[i] = 0.0f;
        wsum += w;
    }
    /* Release input only after the complete snapshot was copied. */
    __atomic_store_n(&g_fft_state, FFT_IDLE, __ATOMIC_RELEASE);
    fft_radix2(s_re, s_im, FFT_N);
    xSemaphoreTake(g_fft_lock, portMAX_DELAY);
    for (int k = 0; k < FFT_N / 2; k++) {
        const float scale = k == 0 ? 1.0f : 2.0f;
        g_fft_mag[k] = scale * sqrtf(s_re[k] * s_re[k] + s_im[k] * s_im[k]) / wsum;
    }
    g_fft_res_fs = fs;
    g_fft_res_adc_fs = adc_fs;
    g_fft_res_dec = dec;
    update_range_locked(&p);
    g_fft_seq++;
    xSemaphoreGive(g_fft_lock);
    if (g_fft_auto) fft_request();
    return true;
}
