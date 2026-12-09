#!/usr/bin/env python3
"""OpenSMI 128x64 SSD1306 logo converter. GUI or --input/--output CLI.
Requires Pillow. SVG additionally requires PyQt5 or PySide6 (QtSvg).
"""
import argparse
import io
import os
from pathlib import Path
from PIL import Image, ImageOps

_QT_APP = None

def load_image(path):
    global _QT_APP
    path = Path(path)
    if path.suffix.lower() != '.svg':
        with Image.open(path) as im:
            return ImageOps.exif_transpose(im).convert('RGBA')
    try:
        from PyQt5 import QtCore, QtGui, QtSvg
    except ImportError:
        try:
            from PySide6 import QtCore, QtGui, QtSvg
        except ImportError as exc:
            raise RuntimeError('SVG needs PyQt5 or PySide6. Install one, or export the SVG as PNG.') from exc
    if QtGui.QGuiApplication.instance() is None:
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        _QT_APP = QtGui.QGuiApplication([])
    renderer = QtSvg.QSvgRenderer(str(path))
    if not renderer.isValid():
        raise ValueError('Invalid SVG file')
    size = renderer.defaultSize()
    if size.width() <= 0 or size.height() <= 0:
        raise ValueError('SVG has no valid size')
    scale = min(2048 / size.width(), 2048 / size.height())
    w, h = max(1, round(size.width()*scale)), max(1, round(size.height()*scale))
    fmt = getattr(QtGui.QImage, 'Format', QtGui.QImage).Format_ARGB32
    qimage = QtGui.QImage(w, h, fmt)
    qimage.fill(0)
    painter = QtGui.QPainter(qimage)
    renderer.render(painter)
    painter.end()
    buf = QtCore.QBuffer()
    mode = getattr(QtCore.QIODevice, 'OpenModeFlag', QtCore.QIODevice).WriteOnly
    buf.open(mode)
    if not qimage.save(buf, 'PNG'):
        raise RuntimeError('Cannot rasterize SVG')
    return Image.open(io.BytesIO(bytes(buf.data()))).convert('RGBA')


def convert(im, threshold=95, mode='alpha', invert=False, crop=True):
    """White = lit OLED pixel. Alpha mode ignores color; dark mode uses dark ink."""
    im = im.convert('RGBA')
    if mode == 'alpha':
        ink = im.getchannel('A')
    else:
        bg = Image.new('RGBA', im.size, 'white' if mode == 'dark' else 'black')
        gray = Image.alpha_composite(bg, im).convert('L')
        ink = ImageOps.invert(gray) if mode == 'dark' else gray
    if crop:
        box = ink.point(lambda v: 255 if v > 8 else 0).getbbox()
        if box:
            ink = ink.crop(box)
    # Fit inside 124x56, preserving aspect ratio and a small margin.
    ratio = min(124 / ink.width, 56 / ink.height)
    ink = ink.resize((max(1, round(ink.width*ratio)), max(1, round(ink.height*ratio))), Image.Resampling.LANCZOS)
    canvas = Image.new('L', (128, 64), 0)
    canvas.paste(ink, ((128-ink.width)//2, (64-ink.height)//2))
    canvas = canvas.point(lambda v: 255 if v >= threshold else 0)
    return ImageOps.invert(canvas) if invert else canvas


def pack_bitmap(im):
    if im.size != (128, 64):
        raise ValueError('Bitmap must be 128x64')
    return bytes(sum((1 << b) for b in range(8) if im.getpixel((x, page*8+b)))
                 for page in range(8) for x in range(128))


def export(im, path):
    path = Path(path)
    data = pack_bitmap(im)
    lines = ['#pragma once', '#include <stdint.h>',
             '/* 128x64. SSD1306 page order; bit 0 = top pixel; 1 = lit. */',
             'static const uint8_t SMI_BOOT_LOGO[1024] = {']
    lines += ['    ' + ','.join(f'0x{v:02x}' for v in data[i:i+16]) + ',' for i in range(0, 1024, 16)]
    lines += ['};', '']
    path.write_text('\n'.join(lines), encoding='utf-8')
    preview = path.with_name(path.stem + '_preview.png')
    im.save(preview)
    return preview


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from PIL import ImageTk
    root = tk.Tk()
    root.title('OpenSMI OLED Logo Converter - 128x64')
    state = {'source': None, 'bitmap': None, 'photo': None}
    mode = tk.StringVar(value='alpha')
    threshold = tk.IntVar(value=95)
    crop = tk.BooleanVar(value=True)
    invert = tk.BooleanVar(value=False)
    note = tk.StringVar(value='Open SVG, PNG, JPG or BMP. White pixels will light up on the OLED.')
    frame = ttk.Frame(root, padding=12); frame.pack(fill='both', expand=True)
    preview = ttk.Label(frame); preview.pack()
    def refresh(*_):
        if state['source'] is None:
            return
        im = convert(state['source'], threshold.get(), mode.get(), invert.get(), crop.get())
        state['bitmap'] = im
        state['photo'] = ImageTk.PhotoImage(im.resize((768,384), Image.Resampling.NEAREST))
        preview.configure(image=state['photo'])
    def open_file():
        path = filedialog.askopenfilename(filetypes=[('Images','*.svg *.png *.jpg *.jpeg *.bmp *.webp'),('All files','*.*')])
        if not path:
            return
        try:
            im = load_image(path)
            state['source'] = im
            mode.set('alpha' if im.getchannel('A').getextrema()[0] < 255 else 'dark')
            note.set(Path(path).name); refresh()
        except Exception as exc:
            messagebox.showerror('Open failed', str(exc))
    def save_file():
        if state['bitmap'] is None:
            messagebox.showinfo('Export', 'Open an image first.'); return
        path = filedialog.asksaveasfilename(initialfile='boot_logo.h', defaultextension='.h', filetypes=[('C header','*.h')])
        if not path:
            return
        if Path(path).exists() and not messagebox.askyesno('Replace header?', f'Replace {path}?'):
            return
        try:
            png = export(state['bitmap'], path)
            messagebox.showinfo('Exported', f'{path}\n{png}\n1024 bytes. Copy boot_logo.h into your MCU project.')
        except Exception as exc:
            messagebox.showerror('Export failed', str(exc))
    controls = ttk.Frame(frame); controls.pack(fill='x', pady=8)
    ttk.Button(controls, text='Open image', command=open_file).pack(side='left')
    ttk.Button(controls, text='Export boot_logo.h', command=save_file).pack(side='right')
    for value, label in [('alpha','Transparent logo (alpha)'),('dark','Dark ink on light background'),('light','Light ink on dark background')]:
        ttk.Radiobutton(frame,text=label,variable=mode,value=value,command=refresh).pack(anchor='w')
    ttk.Checkbutton(frame,text='Crop empty margins',variable=crop,command=refresh).pack(anchor='w')
    ttk.Checkbutton(frame,text='Invert final OLED pixels',variable=invert,command=refresh).pack(anchor='w')
    tk.Scale(frame,from_=1,to=254,orient='horizontal',label='Threshold',variable=threshold,command=refresh,length=740).pack()
    ttk.Label(frame,textvariable=note,wraplength=740).pack(anchor='w')
    root.mainloop()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path)
    p.add_argument('--output', type=Path, default=Path('boot_logo.h'))
    p.add_argument('--threshold', type=int, default=95)
    p.add_argument('--mode', choices=['alpha','dark','light'], default='alpha')
    p.add_argument('--invert', action='store_true')
    p.add_argument('--no-crop', action='store_true')
    a = p.parse_args()
    if not 1 <= a.threshold <= 254:
        p.error('threshold must be between 1 and 254')
    if a.input:
        im = convert(load_image(a.input), a.threshold, a.mode, a.invert, not a.no_crop)
        print('Exported:', a.output, export(im, a.output))
    else:
        gui()

if __name__ == '__main__':
    main()
