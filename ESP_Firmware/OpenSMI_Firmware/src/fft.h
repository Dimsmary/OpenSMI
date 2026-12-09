#pragma once
#include "app.h"
void fft_init(void);
void fft_request(void); /* may be called by UI or communication task */
void fft_push_count(int32_t count, uint32_t index, uint32_t fs, float wavelength_nm, uint32_t dec);
void fft_discontinuity(void); /* ADC task only: restart incomplete capture */
bool fft_service(void); /* UI task only */
float fft_peak_in_range(const float *mag, float fs, float lo, float hi);
