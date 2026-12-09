#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""绘制 OpenSMI CSV：原始/滤波信号、跳变评分、计数、位移。

安装：pip install numpy pandas matplotlib
运行：python plot_smi_csv.py
      python plot_smi_csv.py "D:/data/measurement.csv"
      python plot_smi_csv.py measurement.csv --start 309 --end 315 --zero
      python plot_smi_csv.py measurement.csv --unit um --threshold 35
      python plot_smi_csv.py measurement.csv --no-show --output result.png

不传路径时弹出文件选择框。默认在 CSV 同目录保存 *_plot.png。
只绘制文件中已有的数据，不重新滤波或重建位移。
"""
from pathlib import Path
import argparse
import sys

import numpy as np
import pandas as pd

REQUIRED = ["time_s", "raw_mV", "filtered_mV", "jump_score_mV", "count", "displacement_nm"]


def choose_file():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        path = filedialog.askopenfilename(
            title="Select OpenSMI CSV",
            filetypes=[("CSV / TSV files", "*.csv *.tsv *.txt"), ("All files", "*.*")],
        )
        root.destroy()
        return path
    except Exception as exc:
        raise RuntimeError("无法打开文件选择框，请使用：python plot_smi_csv.py 文件路径.csv") from exc


def read_csv(path):
    # 自动识别逗号、分号或制表符；兼容 Excel 导出的 UTF-8 BOM。
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            df = pd.read_csv(path, sep=None, engine="python", encoding=encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("无法识别文件编码，请另存为 UTF-8 CSV。")
    df.columns = [str(c).strip().lstrip("\ufeff") for c in df.columns]
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"缺少列：{', '.join(missing)}\n实际列名：{list(df.columns)}")
    if df.empty:
        raise ValueError("CSV 没有数据行。")
    for c in REQUIRED:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "mcu_index" in df:
        df["mcu_index"] = pd.to_numeric(df["mcu_index"], errors="coerce")
    # 保留信号中的 NaN，使曲线断开，避免把缺失数据连成真实波形。
    good_time = np.isfinite(df["time_s"].to_numpy())
    if not good_time.all():
        raise ValueError("time_s 含空值或非数字，请先检查时间列。")
    for c in REQUIRED[1:]:
        df.loc[~np.isfinite(df[c].to_numpy()), c] = np.nan
    if not any(df[c].notna().any() for c in REQUIRED[1:]):
        raise ValueError("所有信号列均为空或非数字。")
    return df


def segments(df):
    """时间/MCU 索引回退时分段，避免把设备重启前后直接连线。"""
    reset = np.diff(df["time_s"].to_numpy()) < 0
    if "mcu_index" in df:
        reset |= np.diff(df["mcu_index"].to_numpy()) < 0
    return np.split(np.arange(len(df)), np.flatnonzero(reset) + 1)


def plot_data(df, source, *, unit="nm", zero=False, threshold=None):
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.grid": True,
                         "grid.alpha": 0.22, "agg.path.chunksize": 20000})
    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(13, 10), constrained_layout=True)
    fig.suptitle("OpenSMI — " + source.name, fontsize=14, fontweight="bold")
    scale = {"nm": 1., "um": 1000., "mm": 1_000_000.}[unit]
    for k, ix in enumerate(segments(df)):
        part = df.iloc[ix]
        t = part["time_s"].to_numpy()
        disp = part["displacement_nm"].to_numpy().copy()
        if zero:
            finite = np.flatnonzero(np.isfinite(disp))
            if finite.size:
                disp -= disp[finite[0]]
        axes[0].plot(t, part["raw_mV"], color="#98a2b3", lw=0.8,
                     label="Raw" if k == 0 else None)
        axes[0].plot(t, part["filtered_mV"], color="#167d9a", lw=1.1,
                     label="Filtered" if k == 0 else None)
        axes[1].plot(t, part["jump_score_mV"], color="#8756ac", lw=0.9)
        axes[2].step(t, part["count"], where="post", color="#c27b22", lw=1.1)
        axes[3].step(t, disp / scale, where="post", color="#218e6c", lw=1.1)
    axes[0].set_ylabel("Signal (mV)")
    axes[0].legend(loc="upper right", ncol=2)
    axes[1].set_ylabel("Jump score (mV)")
    axes[1].axhline(0, color="gray", lw=0.7)
    if threshold is not None:
        for sign in (-1, 1):
            axes[1].axhline(sign * threshold, color="#ce4b4b", ls="--", lw=1,
                            label="Threshold" if sign == 1 else None)
        axes[1].legend(loc="upper right")
    axes[2].set_ylabel("Signed count")
    axes[3].set_ylabel(("Relative displacement" if zero else "Displacement") + f" ({unit})")
    axes[3].set_xlabel("Time (s)")
    for ax in axes:
        ax.ticklabel_format(axis="both", style="plain", useOffset=False)
        ax.margins(x=0.01)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", nargs="?", help="CSV 文件路径；省略时弹出选择框")
    parser.add_argument("--unit", choices=["nm", "um", "mm"], default="nm", help="位移显示单位，默认 nm")
    parser.add_argument("--zero", action="store_true", help="每段位移减去所显示的首个有效值；不修改计数")
    parser.add_argument("--start", type=float, help="只显示 time_s >= 此值")
    parser.add_argument("--end", type=float, help="只显示 time_s <= 此值")
    parser.add_argument("--threshold", type=float, help="可选：跳变评分图画出 ±阈值（mV）；不重新计数")
    parser.add_argument("--output", type=Path, help="保存图片的路径，默认 CSV 同目录 *_plot.png")
    parser.add_argument("--dpi", type=int, default=180)
    parser.add_argument("--no-show", action="store_true", help="只保存图，不弹出窗口")
    args = parser.parse_args()
    if args.start is not None and args.end is not None and args.start > args.end:
        parser.error("--start 不能大于 --end")
    if args.dpi <= 0 or (args.threshold is not None and args.threshold <= 0):
        parser.error("dpi 和 threshold 必须大于零")
    try:
        path = args.csv or choose_file()
        if not path:
            print("已取消选择。")
            return 0
        source = Path(path).expanduser().resolve()
        df = read_csv(source)
        # 保持原有顺序，不对时间排序或猜测采样率。
        if args.start is not None:
            df = df[df["time_s"] >= args.start]
        if args.end is not None:
            df = df[df["time_s"] <= args.end]
        if df.empty:
            raise ValueError("所选时间范围内没有数据。")
        if (np.diff(df["time_s"].to_numpy()) == 0).any():
            print("提示：存在重复时间值，按 CSV 原始时间绘图；请勿据此推算精确采样间隔。")
        if args.no_show:
            import matplotlib
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig = plot_data(df, source, unit=args.unit, zero=args.zero, threshold=args.threshold)
        output = args.output or source.with_name(source.stem + "_plot.png")
        if output.resolve() == source:
            raise ValueError("输出路径不能覆盖原始 CSV。")
        output.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output, dpi=args.dpi)
        print(f"绘制 {len(df):,} 行，图片已保存：{output.resolve()}")
        if not args.no_show:
            plt.show()
        plt.close(fig)
        return 0
    except (OSError, ValueError, RuntimeError, pd.errors.ParserError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
