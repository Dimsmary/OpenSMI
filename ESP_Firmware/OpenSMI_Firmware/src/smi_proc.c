/* Streaming (causal) version of smi_count.py:
 *   y      = median_filter(x, M, mode='nearest')
 *   score  = median(y[i:i+W]) - median(y[i-W:i])
 *   score  = optional first-order high-pass(score), cutoff hp_hz
 *   |score|>=thr candidates, merged when gap<=merge_gap
 *   event  = argmax|score| in group; mixed polarity -> not counted
 * Output latency = (M-1)/2 + W-1 samples; count step is applied when a
 * group closes (merge_gap+1 samples after its last candidate).            */
#include <string.h>
#include <math.h>
#include "smi_proc.h"

static void sorted_replace(int32_t *a, int n, int32_t oldv, int32_t newv)
{
    int lo = 0, hi = n - 1;
    while (lo < hi) {
        int mid = (lo + hi) >> 1;
        if (a[mid] < oldv) lo = mid + 1;
        else hi = mid;
    }
    int i = lo;
    if (newv > oldv) {
        while (i + 1 < n && a[i + 1] < newv) { a[i] = a[i + 1]; i++; }
    } else {
        while (i > 0 && a[i - 1] > newv) { a[i] = a[i - 1]; i--; }
    }
    a[i] = newv;
}

static inline float median_sorted(const int32_t *s, int n)
{
    return (n & 1) ? (float)s[n / 2] : 0.5f * (float)(s[n / 2 - 1] + s[n / 2]);
}

static inline int32_t yget(const smi_proc_t *p, int64_t i)
{
    return i < 0 ? p->y0 : p->yring[i & SMI_RING_MASK];
}

void smi_update_light(smi_proc_t *p, const smi_params_t *prm)
{
    p->thr = prm->thr_mv;
    p->gap = prm->merge_gap;
    p->pol = prm->polarity >= 0 ? 1 : -1;
    /* Called at ADC block boundaries. Do not reset sample indices or count
     * when only the high-pass cutoff changes. Discard the unfinished group
     * so one event never combines scores from different filter settings. */
    if (p->hp_hz != prm->hp_hz || p->hp_fs != prm->fs_hz) {
        p->hp_hz = prm->hp_hz;
        p->hp_fs = prm->fs_hz;
        p->hp_ready = false;
        p->hp_x1 = p->hp_y1 = 0.0f;
        p->in_group = false;
        if (p->hp_hz > 0.0f) {
            /* Bilinear RC high-pass, prewarped to the requested -3 dB cutoff.
             * Coefficients are computed only on configuration changes.
             * fs_hz is the ADC/DSP rate, NOT the telemetry-decimated rate. */
            const float k = tanf(3.14159265358979323846f * p->hp_hz / (float)p->hp_fs);
            p->hp_b = 1.0f / (1.0f + k);
            p->hp_a = (1.0f - k) / (1.0f + k);
        }
    }
}

void smi_init(smi_proc_t *p, const smi_params_t *prm, bool keep_count)
{
    const int32_t c = keep_count ? p->count : 0;
    const uint32_t ne = keep_count ? p->n_events : 0;
    const uint32_t nm = keep_count ? p->n_mixed : 0;
    memset(p, 0, sizeof(*p));
    p->M = prm->median;
    p->h = (p->M - 1) / 2;
    p->W = prm->window;
    smi_update_light(p, prm);
    p->count = c;
    p->n_events = ne;
    p->n_mixed = nm;
}

static void finalize_group(smi_proc_t *p, smi_out_t *o)
{
    const int sign = p->g_best_s > 0 ? 1 : -1;
    const bool mixed = sign > 0 ? p->g_neg : p->g_pos;
    if (!mixed) {
        p->count += p->pol * sign;
    } else {
        p->n_mixed++;
    }
    p->n_events++;
    o->has_event = true;
    o->ev.index = (uint32_t)p->g_best;
    o->ev.sign = (int8_t)sign;
    o->ev.mixed = mixed ? 1 : 0;
    o->ev.jump_mv = p->g_best_s;
    o->ev.count = p->count;
    p->in_group = false;
}

static float highpass_score(smi_proc_t *p, float x)
{
    if (p->hp_hz <= 0.0f) return x;  /* exact original behavior */
    if (!p->hp_ready) {
        /* Prime with the current input: no artificial step at startup. */
        p->hp_x1 = x;
        p->hp_y1 = 0.0f;
        p->hp_ready = true;
        return 0.0f;
    }
    const float y = p->hp_b * (x - p->hp_x1) + p->hp_a * p->hp_y1;
    p->hp_x1 = x;
    p->hp_y1 = y;
    return y;
}

bool smi_push(smi_proc_t *p, int16_t x, smi_out_t *o)
{
    const int64_t k = p->k++;
    p->xring[k & SMI_RING_MASK] = x;

    /* --- running median, 'nearest' padding at the start --- */
    if (k == 0) {
        for (int i = 0; i < p->M; i++) { p->med_ring[i] = x; p->med_sorted[i] = x; }
        p->med_pos = 0;
    }
    const int32_t old = p->med_ring[p->med_pos];
    p->med_ring[p->med_pos] = x;
    if (++p->med_pos >= p->M) p->med_pos = 0;
    sorted_replace(p->med_sorted, p->M, old, x);

    const int64_t c = k - p->h;              /* index of filtered sample */
    if (c < 0) return false;
    const int32_t y = p->med_sorted[p->h];
    p->yring[c & SMI_RING_MASK] = y;

    const int W = p->W;
    if (c == 0) {
        p->y0 = y;
        for (int i = 0; i < W; i++) { p->Ls[i] = y; p->Rs[i] = y; }
    } else {
        const int64_t s1 = c - W;            /* = s - 1 */
        sorted_replace(p->Ls, W, yget(p, s1 - W), yget(p, s1));
        sorted_replace(p->Rs, W, yget(p, s1), y);
    }
    const int64_t s = c - W + 1;             /* score index */
    if (s < 0) return false;

    const float score_raw = median_sorted(p->Rs, W) - median_sorted(p->Ls, W);
    const float score = highpass_score(p, score_raw);
    o->index = s;
    o->raw = p->xring[s & SMI_RING_MASK];
    o->filt = (int16_t)yget(p, s);
    o->score = score;
    o->has_event = false;

    if (p->in_group && (s - p->g_last) > p->gap) finalize_group(p, o);

    /* s < W corresponds to py 'edge' -> ignored */
    if (s >= W && fabsf(score) >= p->thr) {
        if (!p->in_group) {
            p->in_group = true;
            p->g_pos = false;
            p->g_neg = false;
            p->g_best = s;
            p->g_best_s = score;
        }
        if (fabsf(score) > fabsf(p->g_best_s)) { p->g_best = s; p->g_best_s = score; }
        if (score > 0) p->g_pos = true;
        else p->g_neg = true;
        p->g_last = s;
    }
    o->count = p->count;
    return true;
}
