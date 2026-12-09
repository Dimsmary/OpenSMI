#pragma once
#include <stdint.h>
#include <stdbool.h>
void oled_init(void);
void oled_clear(void);
void oled_flush(void);
void oled_pixel(int x, int y, bool on);
void oled_line(int x0, int y0, int x1, int y1);
void oled_vline(int x, int y0, int y1);
void oled_fill_rect(int x, int y, int w, int h, bool on);
void oled_invert_rect(int x, int y, int w, int h);
int  oled_text(int x, int y, const char *s, int scale);
int  oled_text_width(const char *s, int scale);
