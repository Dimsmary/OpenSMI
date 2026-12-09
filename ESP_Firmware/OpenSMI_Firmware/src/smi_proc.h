#pragma once
#include "app.h"

#define SMI_RING      256
#define SMI_RING_MASK (SMI_RING - 1)

typedef struct {
    int64_t index;      /* sample index of this output (same as py index) */
    int16_t raw;
    int16_t filt;
    float   score;
    int32_t count;
    bool    has_event;
    smi_event_t ev;
} smi_out_t;

typedef struct {
    int M, h, W, gap, pol;
    float thr;
    float hp_hz, hp_a, hp_b, hp_x1, hp_y1;
    uint32_t hp_fs;
    bool hp_ready;
    int med_pos;
    int32_t med_ring[SMI_MAX_MEDIAN];
    int32_t med_sorted[SMI_MAX_MEDIAN];
    int32_t yring[SMI_RING];
    int16_t xring[SMI_RING];
    int32_t Ls[SMI_MAX_WINDOW];
    int32_t Rs[SMI_MAX_WINDOW];
    int32_t y0;
    int64_t k;
    bool    in_group, g_pos, g_neg;
    int64_t g_last, g_best;
    float   g_best_s;
    int32_t count;
    uint32_t n_events, n_mixed;
} smi_proc_t;

void smi_init(smi_proc_t *p, const smi_params_t *prm, bool keep_count);
void smi_update_light(smi_proc_t *p, const smi_params_t *prm);
bool smi_push(smi_proc_t *p, int16_t x, smi_out_t *o);
