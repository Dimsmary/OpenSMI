
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/gpio.h"
#include "hal/adc_types.h"

/* ---------------- Hardware ---------------- */
#define PIN_SW1          GPIO_NUM_3
#define PIN_SW2          GPIO_NUM_2
#define PIN_SW3          GPIO_NUM_1
#define PIN_I2C_SDA      GPIO_NUM_12
#define PIN_I2C_SCL      GPIO_NUM_13
#define SMI_ADC_CHANNEL  ADC_CHANNEL_7      /* GPIO8 = ADC1_CH7 on ESP32-S3 */
#define OLED_I2C_ADDR    0x3C
#define OLED_I2C_HZ      400000

/* ---------------- Host link ----------------
 * 0: UART0 via the USB-UART bridge ("COM"/"UART" port)
 * 1: native USB Serial/JTAG CDC-ACM ("USB" port, GPIO19/20), much faster.
 *    Baud rate is ignored by the host in this mode.                        */
#define SMI_USE_USB_SERIAL_JTAG 1
#define SMI_UART_BAUD           921600   /* only used when the switch above is 0 */

/* ---------------- Sizes ---------------- */
#define FFT_N           1024
#define DISP_COLS       128
#define SMI_MAX_MEDIAN  63
#define SMI_MAX_WINDOW  64
#define SRING_N         4096     /* power of 2 */
#define EVRING_N        64

typedef struct {
    uint32_t fs_hz;          /* ADC sample rate */
    uint16_t median;         /* median filter size, odd */
    uint16_t window;         /* level-difference window (samples) */
    float    thr_mv;         /* jump threshold, mV at ADC pin */
    uint16_t merge_gap;      /* candidate merge distance (samples) */
    int8_t   polarity;       /* +1 / -1 */
    uint8_t  stream_on;
    float    wavelength_nm;
    uint16_t stream_dec;     /* send every Nth processed sample */
    uint16_t span_ms;        /* OLED time span */
    float    hp_hz;          /* jump-score high-pass cutoff, Hz; 0 = bypass */
    float    fft_min_hz;     /* display + dominant-peak search range */
    float    fft_max_hz;
    uint32_t fft_dec;        /* independent FFT block-average decimation */
} smi_params_t;

typedef struct {
    uint32_t index;
    uint32_t fs;
    int32_t  count;
    int16_t  raw, filt, score;   /* mV, mV, 0.1 mV */
    uint16_t dec;
} stream_entry_t;

typedef struct {
    uint32_t index;
    int32_t  count;
    float    jump_mv;
    int8_t   sign;
    uint8_t  mixed;
} smi_event_t;

typedef struct {
    int32_t count, count_min, count_max; /* full-rate extrema in this OLED column */
    int16_t vmin, vmax;
} disp_col_t;

enum { FFT_IDLE = 0, FFT_CAPTURING = 1, FFT_READY = 2 };

/* params.c */
void     params_defaults(smi_params_t *p);
void     params_clamp(smi_params_t *p);
uint32_t params_get(smi_params_t *out);
void     params_put(const smi_params_t *p);
uint32_t params_version(void);
bool     params_set_key(const char *key, float v);
void     params_load(void);
bool     params_save(void);

/* main.c */
extern volatile int32_t  g_count;
extern volatile uint32_t g_events, g_mixed, g_adc_overflow, g_stream_drop;
extern volatile bool     g_reset_req;
extern stream_entry_t    g_sring[SRING_N];
extern volatile uint32_t g_s_head, g_s_tail;
bool evring_pop(smi_event_t *e);
void disp_snapshot(disp_col_t *out, uint32_t *n);

/* fft.c */
extern float             g_fft_in[FFT_N];
extern volatile int      g_fft_state;
extern volatile uint32_t g_fft_pos, g_fft_fs, g_fft_dec;
extern float             g_fft_mag[FFT_N / 2];
extern float             g_fft_peak_hz;
extern float             g_fft_res_fs; /* exact effective rate = ADC fs / FFT dec */
extern uint32_t          g_fft_res_adc_fs, g_fft_res_dec;
extern float             g_fft_res_min_hz, g_fft_res_max_hz;
extern volatile uint32_t g_fft_seq;
extern volatile bool     g_fft_auto;
extern SemaphoreHandle_t g_fft_lock;

/* comm.c / ui.c */
void comm_init(void);
void comm_task(void *arg);
void ui_init(void);
void ui_task(void *arg);
