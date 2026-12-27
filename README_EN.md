![OpenSMI_logo](IMG/OpenSMI_logo.svg)

[中文](README.md) | [ENGLISH](README_EN.md)

- [1. Introduction](#1-introduction)
- [2. The Assembled OpenSMI Interferometer](#2-the-assembled-opensmi-interferometer)
- [3. OpenSMI Repository Layout](#3-opensmi-repository-layout)
- [4. Circuit Block Diagram](#4-circuit-block-diagram)
- [5. Measurement Accuracy Example](#5-measurement-accuracy-example)
- [6. Build Notes](#6-build-notes)
- [7. Assembly Diagram and Bill of Materials](#7-assembly-diagram-and-bill-of-materials)
  - [7.1. Main Components](#71-main-components)
  - [7.2. Additional Components](#72-additional-components)
- [8. Flashing the ESP32-S3 Firmware](#8-flashing-the-esp32-s3-firmware)
- [9. Setting Up and Running the Desktop Application](#9-setting-up-and-running-the-desktop-application)
- [10. How Self-Mixing Signal Detection Works](#10-how-self-mixing-signal-detection-works)
- [11. Adjusting the Amplifiers](#11-adjusting-the-amplifiers)
  - [11.1. Adjustable Components](#111-adjustable-components)
  - [11.2. Adjustment Procedure](#112-adjustment-procedure)
- [12. Tuning the Self-Mixing Signal](#12-tuning-the-self-mixing-signal)
  - [12.1. Obtaining a Usable Self-Mixing Signal](#121-obtaining-a-usable-self-mixing-signal)
  - [12.2. Assessing Signal Quality](#122-assessing-signal-quality)
  - [12.3. Tuning Software Parameters](#123-tuning-software-parameters)
  - [12.4. Checking the Reconstructed Displacement](#124-checking-the-reconstructed-displacement)
- [13. Operating the Self-Mixing Interferometer](#13-operating-the-self-mixing-interferometer)
  - [13.1. Quick Start](#131-quick-start)
    - [13.1.1. Using Only the MCU and OLED](#1311-using-only-the-mcu-and-oled)
    - [13.1.2. Using the Desktop Application](#1312-using-the-desktop-application)
  - [13.2. MCU Button Controls](#132-mcu-button-controls)
    - [13.2.1. General Controls](#1321-general-controls)
    - [13.2.2. Displacement Page](#1322-displacement-page)
    - [13.2.3. WAVE Page](#1323-wave-page)
    - [13.2.4. FFT Page](#1324-fft-page)
  - [13.3. MCU Settings Menu](#133-mcu-settings-menu)
    - [13.3.1. How Filtering Affects Counting](#1331-how-filtering-affects-counting)
  - [13.4. Desktop Interface](#134-desktop-interface)
    - [13.4.1. Connection and Scope](#1341-connection-and-scope)
    - [13.4.2. Current Displacement and PP](#1342-current-displacement-and-pp)
    - [13.4.3. Displacement Smoothing Window](#1343-displacement-smoothing-window)
    - [13.4.4. Sending and Saving Settings](#1344-sending-and-saving-settings)
  - [13.5. Configuring and Using the Displacement FFT](#135-configuring-and-using-the-displacement-fft)
    - [13.5.1. Settings for 80 kHz Sampling and Motion Near 10 Hz](#1351-settings-for-80-khz-sampling-and-motion-near-10-hz)
    - [13.5.2. Decimation Factor and Frequency Range](#1352-decimation-factor-and-frequency-range)
    - [13.5.3. FFT Processing](#1353-fft-processing)
    - [13.5.4. Comparing the MCU and GUI FFTs](#1354-comparing-the-mcu-and-gui-ffts)
    - [13.5.5. Frequency Resolution and Interpreting the Dominant Peak](#1355-frequency-resolution-and-interpreting-the-dominant-peak)
  - [13.6. Recording Data and Exporting CSV Files](#136-recording-data-and-exporting-csv-files)
    - [13.6.1. Recording Procedure](#1361-recording-procedure)
    - [13.6.2. Export waveform CSV](#1362-export-waveform-csv)
    - [13.6.3. Export events CSV](#1363-export-events-csv)
    - [13.6.4. Export FFT CSV](#1364-export-fft-csv)
  - [13.7. Status Indicators and Troubleshooting](#137-status-indicators-and-troubleshooting)
  - [13.8. Saving Settings and Running Experiments](#138-saving-settings-and-running-experiments)
  - [13.9. Operating Checklist (Appendix)](#139-operating-checklist-appendix)


# 1. Introduction

- OpenSMI uses self-mixing interferometry (SMI) to measure nanoscale displacements at very low cost.

- As the diagram shows, a self-mixing interferometer can use a single laser diode. For example, the QL65D5SA costs CNY 4.80 and provides a basic displacement resolution of half a wavelength (**325 nm** at λ = 650 nm). With fringe doubling, the resolution reaches a quarter of a wavelength (**162.5 nm** at λ = 650 nm).

[Video demonstration](https://www.bilibili.com/video/BV1oDCsz4EBx)

![SMI_SCHEMATIC](IMG/SMI_SCHEMATIC.svg)

- OpenSMI consists of a desktop application, a laser driver, a circuit that filters and amplifies the self-mixing signal, and a microcontroller (MCU). **The estimated total component cost is under CNY 200.**

# 2. The Assembled OpenSMI Interferometer

![SMI_Sch2](IMG/SMI_Sch1.png)

![SMI_Sch1](IMG/SMI_Sch2.png)

# 3. OpenSMI Repository Layout

| Directory | Contents |
| ------------ | ------------------------------------------------- |
| 3DPrint | Enclosure files for 3D printing and CNC machining, plus the 3D model project files |
| ESP_Firmware | ESP32-S3 source code and prebuilt firmware binaries |
| ExpData | Sample data from successful measurements of self-mixing interference fringes |
| IMG | Images used in this README |
| PCB | PCB schematics, project files, and fabrication files |
| Software | Desktop control application, SMI data playback tool, and a utility for converting the startup logo to a bitmap array |

# 4. Circuit Block Diagram

![Analog_diagram](IMG/Analog_diagram.png)

# 5. Measurement Accuracy Example

![SMIError](IMG/SMIError.svg)

A piezoelectric stack generated the displacement. Its built-in strain gauge provided the reference measurement (Reference).

# 6. Build Notes

Use the supplied files to fabricate the PCB and enclosure. Refer to the 3D model project files during assembly.

# 7. Assembly Diagram and Bill of Materials

![Installation](IMG/Installation.png)

## 7.1. Main Components

Purchase the components listed in **PCB>BOM_SMI_OpenSource_SMI_OpenSource_2026-12-09.xlsx**.

## 7.2. Additional Components

1. A QSI QL65D5SA laser diode or another Type A laser diode in a 5.6 mm TO package. In a Type A device, the laser diode anode and the monitor photodiode cathode share a common pin.
2. A test socket for a 5.6 mm TO laser diode, such as the LD-T018-3P-A. Solder the socket to the laser diode pads on the PCB.
3. A Lichuang ESP32-S3 development board.
4. A straight 1 × 20 female header with a 2.54 mm pitch.

# 8. Flashing the ESP32-S3 Firmware

Choose one of two methods.

- **Option A — Build and flash from source.** Choose this option if you plan to modify the firmware or develop new features.
- **Option B — Flash the prebuilt firmware.** Most users can use this option without installing PlatformIO or ESP-IDF.

For detailed instructions, consult the flashing guide for your PlatformIO project or prebuilt ESP32-S3 firmware.

The following example uses the Python package `esptool` to flash the firmware.

```shell
# Install esptool
py -m pip install --upgrade esptool
# Flash the firmware
py -m esptool --chip esp32s3 --port COM5 --baud 115200 write_flash 0x0 OpenSMI_ESP32S3.bin
```

# 9. Setting Up and Running the Desktop Application

Create a Python 3.10 virtual environment, install the dependencies, and start the oscilloscope application.

Open a terminal in the project root and run the following commands.

```shell
# Create a virtual environment
py -3.10 -m venv .venv-scope

# Upgrade pip
.\.venv-scope\Software\python.exe -m pip install --upgrade pip

# Install packages for numerical computing, plotting, the GUI, and serial communication
.\.venv-scope\Software\python.exe -m pip install "numpy<2" "pyqtgraph==0.13.7" "PyQt5==5.15.11" pyserial

# Start the oscilloscope application
.\.venv-scope\Software\python.exe scope.py
```

# 10. How Self-Mixing Signal Detection Works

![PEAKCOUNT](IMG/PEAKCOUNT.svg)

When the laser illuminates a moving target, some of the reflected light reenters the laser cavity. The resulting self-mixing interference causes the laser output power to vary with target displacement.

The figure shows the four steps in displacement reconstruction.

- **(a) Target displacement.** As the target moves, it changes the length of the external laser cavity.
- **(b) Self-mixing interference signal.** At a suitable optical feedback level, the signal exhibits sawtooth fringes whose orientation depends on the direction of motion. Each complete fringe corresponds to a displacement of half a laser wavelength.
- **(c) Differentiation and peak detection.** Differentiate the signal and apply thresholds to detect positive and negative peaks. The polarity of each peak indicates the direction of motion.
- **(d) Displacement reconstruction.** Increment or decrement the count for each detected peak, then convert the fringe count into a staircase displacement trace.

The following equation gives the reconstructed displacement.

$$
x(t)=x_0+\frac{\lambda}{2}[N_-(t)-N_+(t)]
$$

Here, $\lambda$ is the laser wavelength, $N_+(t)$ and $N_-(t)$ are the cumulative numbers of positive and negative peaks, respectively, and $x_0$ is the initial displacement.

For the 650 nm laser used in this OpenSMI example, peak counting gives a theoretical displacement step of 325 nm.

$$
\Delta x=\frac{\lambda}{2}=325\,\mathrm{nm}
$$

# 11. Adjusting the Amplifiers

## 11.1. Adjustable Components

| Designator | Value | Function |
| ---- | --------- | ------------------------- |
| R2 | 10 kΩ | Sets the laser operating current |
| R4 | 10 kΩ | Sets the gain of the transimpedance amplifier (TIA) |
| C10 | 5.5–30 pF | Adjusts TIA bandwidth and stability |
| R8 | 500 kΩ | Sets the AC gain of the second amplifier stage |

## 11.2. Adjustment Procedure

1. **R2 — Laser current.** Before applying power, set R2 to its minimum effective resistance. Power on and slowly increase the resistance while monitoring the laser current. Keep the current within the rated operating range. Never look directly into the laser beam or its reflections.
2. **R4 — TIA gain.** Adjust the relative positions of the laser and target. Gradually increase the resistance of R4 until the interference signal is clear, keeping the TIA output below saturation.
3. **C10 — Feedback capacitance.** Watch the waveform while adjusting C10 with an insulated tool. Increasing the capacitance reduces bandwidth and suppresses high-frequency oscillations. Decreasing it increases bandwidth. Aim for clear fringes with no visible ringing.
4. **R8 — AC gain.** Connect to the device in the OpenSMI GUI and watch the raw ADC waveform. Gradually increase the gain until the signal has a moderate amplitude with no clipping.

# 12. Tuning the Self-Mixing Signal

## 12.1. Obtaining a Usable Self-Mixing Signal

1. Aim the laser at the target so that some reflected light returns to the laser cavity. Glass-bead retroreflective tape or a sheet of A4 paper works well as a target. Never look directly into the beam or its specular reflections.
2. Move the target back and forth periodically. Open the OpenSMI GUI and observe the raw ADC waveform.
3. Fine-tune the distance, angle, and focus between the laser and the target until clear interference fringes appear.
4. Adjust R4 and R8 for a moderate signal amplitude without clipping. If necessary, adjust C10 to reduce high-frequency oscillations while preserving sharp fringe edges.

## 12.2. Assessing Signal Quality

| Waveform | Interpretation and action |
| -------------------------- | ---------------------------------------- |
| Few or no visible fringes | Check the optical alignment, the amount of light returning to the laser, and the amplifier gain. |
| Nearly sinusoidal fringes | Optical feedback is weak. The direction of motion may be difficult to determine. |
| Clear sawtooth fringes that reverse orientation with motion | Usually suitable for edge-based fringe counting and direction detection. |
| Double peaks or irregular jumps | Check for excessive optical feedback, multiple reflections, noise, or circuit ringing. |
| Flat tops or bottoms | Reduce the analog gain and check the ADC input range. |
| Slowly drifting baseline | Check the stability of the optical setup and apply high-pass filtering as needed. |

## 12.3. Tuning Software Parameters

Inspect the raw waveform first. Then enable filtering and displacement reconstruction one step at a time.

| Parameter | How to adjust it |
| -------------------- | ------------------------------------------------------------ |
| Low-pass cutoff frequency | Lower the cutoff gradually to suppress high-frequency noise while preserving sharp fringe transitions. |
| High-pass cutoff frequency | Start low and increase the cutoff gradually to remove baseline drift. Make sure fringes remain visible during slow motion. |
| Peak or edge detection threshold | Start high and lower the threshold until the detector captures all valid fringes without counting noise. |
| Minimum peak spacing (if supported) | Prevent double counting while keeping adjacent fringes distinguishable during fast motion. |
| Displacement interpolation and smoothing window | Start with a short window and lengthen it just enough to smooth the staircase trace without obscuring detail. |
| Displacement decimation factor | Start at 1. Increase it only after confirming that reconstruction works correctly. Ensure adequate anti-alias filtering before decimation. |
| FFT frequency range | Set the range according to the actual vibration frequency of the target, which can differ from the fringe frequency. |

## 12.4. Checking the Reconstructed Displacement

- Count each valid fringe exactly once. Check for missed or duplicate counts.
- As the target moves back and forth, the reconstructed displacement should increase in one direction and decrease in the other.
- The count should remain stable when the target is stationary.
- The displacement trace should show no appreciable cumulative drift during periodic motion.
- If you have a reference sensor, compare the displacement traces and vibration frequencies.

Tune the system in this order — **optical alignment → analog gain → filtering → detection threshold → displacement smoothing → decimation → FFT**.

> **Note** — Interpolation and smoothing alone do not guarantee better measurement accuracy. Parameter names, ranges, and optimal values depend on the firmware version, sampling rate, optical feedback, and target speed.

# 13. Operating the Self-Mixing Interferometer

**Firmware** BETA 1.0.0  
**Desktop script** BETA 1.0.0

## 13.1. Quick Start

### 13.1.1. Using Only the MCU and OLED

1. Power on the device and wait for data to appear on the displacement page.
2. With the target at the reference position, press and hold **SW3** to zero the count and displacement.
3. Move the target and watch the large displacement readout and the waveform below it.
4. Briefly press **SW1** to open the WAVE page and check the waveform shape.
5. Briefly press **SW1** again to open the FFT page. Briefly press **SW3** for a single FFT acquisition or **SW2** to enable automatic FFT updates.
6. Press and hold **SW1** to enter the settings menu. After making changes, press and hold **SW1** again to save and exit.

### 13.1.2. Using the Desktop Application

```shell
.\.venv-scope\Scripts\scope.py
```

1. Connect the development board via USB. Close any serial monitor using the same port.
2. Click **Refresh**, select the correct **Port**, and click **Connect**.
3. Wait for the GUI to read the MCU settings and verify that **Streaming on** is checked.
4. Click **Reset count** to set the current position as zero.
5. Inspect the signal, jump score, and displacement traces. Adjust the settings as needed.
6. Once the system is stable, click **Save to flash**.
7. To collect experimental data, click **Start recording**. When finished, click **Stop recording** and export the data as CSV.

## 13.2. MCU Button Controls

A short press takes effect when you release the button. The long-press threshold is about **0.7 seconds**. For settings that support continuous adjustment, hold SW2 to decrease the value or SW3 to increase it.

### 13.2.1. General Controls

| Current screen | Action | Function |
| ---------- | -------- | ----------------------------------------------------- |
| Any main page | Short press SW1 | Cycle through Displacement → WAVE → FFT → Displacement and release HOLD. |
| Any main page | Long press SW1 | Open the settings menu. |
| Settings menu | Short press SW1 | Select the next item, wrapping back to the first after the last. |
| Settings menu | SW2 | Decrease the value or toggle the option. |
| Settings menu | SW3 | Increase the value or toggle the option. |
| Settings menu | Long press SW1 | Save settings to flash and return to the previous page. |

Menu changes take effect immediately. On exit, `Saved` confirms that the settings were saved. If you see `Save failed`, the changes may be lost on restart.

### 13.2.2. Displacement Page

The signed count appears at the top, with the current displacement in large type in the center. The lower section shows the peak-to-peak displacement (PP), the time interval used to calculate it, and the displacement trace. The OLED automatically selects nm, um, mm, or m.

| Action | Function |
| -------- | --------------------------------- |
| Short press SW2 | Toggle HOLD to freeze or resume the display. |
| Short press SW3 | Display `Hold SW3 = reset` without resetting the count. |
| Long press SW3 | Reset the count and set the current position as zero. |

HOLD freezes only the display. ADC sampling, fringe counting, displacement reconstruction, and communication continue. If you reset the count while HOLD is active, the old display may remain visible until you release HOLD.

The device converts the count to displacement using the following formula.

```text
displacement_nm = count × wavelength_nm / 2
```

The default wavelength is 655 nm, giving 327.5 nm per valid count. The sign of the displacement depends on both `Polarity` and the detected transition direction. Verify the sign by moving the target in a known direction.

PP is the maximum displacement minus the minimum displacement over the displayed history. If the window covers less than one cycle, PP may underestimate the full range of motion. This version does not display PP/2.

### 13.2.3. WAVE Page

This page shows the median-filtered voltage waveform. Each OLED column preserves the maximum and minimum voltages for its time interval. The top of the screen shows the time span and threshold.

| Action | Function |
| ------------------ | -------------------------------- |
| Press or hold SW2 | Shorten the OLED time span to see more detail. |
| Press or hold SW3 | Extend the OLED time span to see a longer interval. |

These controls change `OLED span`, which also sets the history window on the displacement page. The ADC sampling rate stays the same. To retain the setting, enter the menu and hold SW1 to save it.

### 13.2.4. FFT Page

The FFT uses **displacement calculated from the fringe count and downsampled separately by block averaging**. Neither the GUI smoothing window nor the raw ADC voltage serves as input to the FFT.

| Action or indicator | Function or meaning |
| -------------------- | ---------------------------------------------------------- |
| Short press SW3 | Request a new FFT acquisition. |
| Short press SW2 | Toggle automatic FFT updates. |
| `AUTO` | The device repeats FFT acquisition and calculation automatically. |
| `WAIT` | A single acquisition is in progress. |
| `SNGL` | Single-shot mode. The last completed result remains on screen. |
| Large frequency readout | Frequency of the strongest non-DC spectral peak in the selected band, in Hz or kHz. |
| `df` / `D` | Frequency bin spacing and decimation factor for the last completed FFT. |
| Frequency range at the bottom | Current lower and upper FFT frequency limits. |
| `-- Hz` | No dominant peak is available to report. |
| `No AC displacement` | The selected band contains no valid non-DC displacement amplitude. |
| `Too few FFT bins` | The selected band contains fewer than 3 non-DC bins. |
| `Peak unresolved` | The observation is too short to report a reliable peak, for example when the strongest peak falls in the first non-DC bin. |

The bar chart uses a logarithmic amplitude scale relative to the dominant peak. Spectral amplitudes sent to the desktop application remain in nm. The automatic FFT setting is a runtime switch. It is omitted from the settings saved to flash, so enable it again after restarting.

## 13.3. MCU Settings Menu

The table lists settings in menu order and gives the ranges allowed by the firmware. For some settings, the OLED menu offers only discrete values.

| Menu item | Desktop control | Default | Function and range |
| ------------- | --------------------------- | -------- | ------------------------------------------------------------ |
| `Median` | Median size (odd) | 21 | Median filter length in samples. Use an odd number from 1 to 63. A value of 1 disables median smoothing. |
| `Window` | Level window (samples) | 25 | Window length for the level difference used to calculate the jump score, 10–64 samples. |
| `Score HP` | Score high-pass (Hz, 0=OFF) | 20 Hz | High-pass cutoff for the jump score before counting. Set to 0 to disable, or choose 0.1 Hz to min(2000 Hz, Fs/5). |
| `Threshold` | Threshold (mV) | 35 mV | Positive and negative thresholds applied to the high-pass-filtered score, 0.5–3000 mV. |
| `Merge gap` | Merge gap (samples) | 40 | Gap for merging candidate transitions, 0–5000 samples. |
| `Polarity` | Polarity | +1 | Maps transition direction to count direction, +1 or −1. |
| `Lambda` | Wavelength (nm) | 655 nm | Wavelength used to convert counts to displacement, 200–2000 nm. |
| `Sample rate` | Sample rate (Hz) | 10000 Hz | ADC and DSP sampling rate, 1000–80000 Hz. |
| `OLED span` | OLED span (ms) | 500 ms | Time span of the waveform history on the OLED, 10–60000 ms. |
| `Stream dec` | Stream decimation | 2 | Transmit one in every N processed samples, with N from 1 to 1000. The MCU counting rate stays the same. |
| `Stream` | Streaming on | ON | Toggle continuous waveform transmission. MCU acquisition and reconstruction continue. |
| `FFT dec` | FFT decimation (MCU / host) | 10 | Independent FFT block averaging factor D, from 1 to min(1000, floor(Fs/2)). A value of 1 disables decimation. |
| `FFT low` | FFT low (Hz) | 0 Hz | Lower limit for FFT display and peak search. Must be at least 0 Hz and at least 1 Hz below the upper limit. |
| `FFT high` | FFT high (Hz) | 500 Hz | Upper limit for FFT display and peak search, from 1 Hz to Fs/(2×D). |
| `Reset count` | Reset count | — | Briefly press SW3 on this item to reset the count. |
| `Defaults` | Load defaults | — | Briefly press SW3 on this item to restore the defaults. Save separately to retain them after a restart. |

The OLED menu offers the following presets.

- **Sample rate** — 2000, 5000, 10000, 20000, 40000, 80000 Hz.
- **OLED span** — 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 30000, 60000 ms.
- **Stream dec** — 1, 2, 4, 5, 8, 10, 20, 50, 100.
- **Score HP** — OFF, 1, 2, 5, 10, 20, 30, 50, 80, 100, 150, 200, 300, 500, 1000, 2000 Hz. The Fs/5 limit also applies.

Use short presses to change `Polarity`, `Sample rate`, and `Stream`. Holding the button does not cycle through these options. For both FFT frequency limits, the OLED adjustment step depends on the current value. It is 1 Hz below 100 Hz, 10 Hz from 100 Hz up to 1000 Hz, and 100 Hz at or above 1000 Hz.

These limits describe the software settings. Hardware throughput has yet to be verified for every combination of sampling rate and filter settings. Monitor `ADC ovf` and `MCU stream drop` during operation.

### 13.3.1. How Filtering Affects Counting

The signal passes through the following stages.

```text
ADC voltage → Median filter → Level difference between adjacent windows → High-pass filter on the score
            → Positive and negative threshold detection → Merge candidate events → Signed count → Displacement
```

- `jump_score_mV` measures a level difference in mV. A true time derivative would have units of mV/s.
- The high-pass filter acts on the jump score only. The raw and median-filtered voltage traces remain unchanged.
- If a group contains both positive and negative candidates, the firmware flags it as mixed and skips the count for that group.
- An overly long median window can obscure narrow transitions. A high threshold can miss events, while a low threshold can produce false counts. An excessive merge gap can combine adjacent fringes into one group.
- The default high-pass cutoff of 20 Hz is a starting point. Adjust it based on the observed score, noise, and count stability.
- Changing the sampling rate changes the duration of every parameter specified in samples. For example, 40 samples span 4 ms at 10 kHz.
- Adjusting parameters may reset the filter state or discard pending events. Finish tuning before recording, then reset the count.

## 13.4. Desktop Interface

The left pane shows the signal, jump score, displacement, and FFT plots. The right pane contains the controls. Drag the divider to resize the panes.

The GUI uses Courier New throughout. If the font is unavailable, Qt selects another monospaced font. The displacement readout remains in large type. The FFT status area has a fixed height of about seven lines. Scroll within it to read longer messages. The input fields below stay in place as the message length changes. The displacement window description and smoothed readout also have fixed heights. All plots share the same left and right boundaries.

### 13.4.1. Connection and Scope

| Control | How to use it |
| --------------------------- | ---------------------------------------------------- |
| Refresh / Port | Refresh the serial port list and select the device port. |
| Baud | In UART mode, match the firmware baud rate. In native USB mode, this setting has no effect on the sampling rate. |
| Connect / Disconnect | Open or close the serial connection. The GUI automatically requests the MCU settings when it connects. |
| Time span (s) | Set the time window for the desktop time-domain plots independently of OLED span. |
| Pause / Run | Pause or resume live scrolling of the time-domain plots. Serial reception, recording, and MCU acquisition continue. |
| Show raw | Show or hide the raw ADC voltage trace. |
| Signal Y / Score Y / Disp Y | Select Auto for automatic scaling. Clear Auto to use the lower and upper limits you enter. |
| FFT log Y | Use a logarithmic FFT amplitude axis. Exported values remain in their original units without conversion to dB. |
| Host displacement FFT | Enable or disable the displacement FFT computed on the computer. |

Use Pause to inspect historical data. You can pan and zoom the traces while paused. Status indicators and MCU FFT results can still update.

### 13.4.2. Current Displacement and PP

The `Displacement (count waveform)` panel shows three readings.

- **Large readout** — The latest signed displacement in nm calculated from the count in the displayed data.
- `P-P` — The maximum displacement minus the minimum displacement in the most recent continuous segment of the visible time range.
- **Window description** — The actual duration covered by the PP calculation.

These readings use the unsmoothed displacement calculated from the count. When paused, the large readout reflects the cached display data and may be out of date.

The OLED and desktop application may show different PP values because their history windows can differ. The OLED tracks the extrema in each column at the full processing rate. The desktop waveform is decimated for transmission and may miss brief extrema.

### 13.4.3. Displacement Smoothing Window

Configure smoothing under `Displacement smoothing (host only)`.

| Control | Meaning |
| ----------------------- | -------------------------------------------------- |
| Window (ms, 0=OFF) | Smoothing window duration, 0–1000 ms. The default is 2 ms. Set to 0 to disable smoothing. |
| Trailing mean (live) | Average over the preceding window for live viewing. The signal delay is about half the window duration. |
| Centered mean (delayed) | Use a symmetric window around each point. This requires waiting for about half a window of future data. |
| Show count displacement | Show or hide the original staircase displacement trace. |

Smoothing computes a time-weighted average of the staircase displacement. Incomplete windows and data gaps can produce blanks or NaN values. Smoothing affects only the smoothed trace on the computer and the corresponding CSV column. The MCU count, large displacement readout, PP, and FFT input remain unchanged.

**Smoothing makes the trace easier to read and provides interpolated estimates. The underlying λ/2 counting method still cannot directly resolve motion within a fringe.** A longer window can also attenuate rapid motion and increase the delay.

### 13.4.4. Sending and Saving Settings

When you finish editing a setting under `Reconstruction / filter (live)`, the GUI waits about 300 ms to group nearby changes, then sends them automatically. You do not need to click Apply. The MCU limits out-of-range values. The values read back from the MCU show the settings actually in use.

| Control | Function |
| ---------------- | --------------------------------------------- |
| Read from MCU | Read the current settings from the MCU again. |
| Save to flash | Save the current MCU settings to flash memory. |
| Load defaults | Apply the default settings immediately without saving them to flash. |
| Reset count | Zero the MCU count and reference displacement while retaining the history on the computer. |
| MCU FFT (single) | Request one new displacement FFT from the MCU. |
| MCU FFT auto | Enable or disable automatic FFT acquisition on the MCU. |

After editing, wait for the GUI to send the changes and read back the settings. Click Save to flash and check the log for `OK saved`. The desktop time span, smoothing settings, and Host FFT samples are local options and are excluded from the MCU flash settings.

This version of the protocol does not report the state of MCU FFT auto. If you change it with the OLED buttons, the desktop checkbox may fall out of sync. Toggle the checkbox in the GUI to explicitly set the desired state.

## 13.5. Configuring and Using the Displacement FFT

### 13.5.1. Settings for 80 kHz Sampling and Motion Near 10 Hz

Connect the desktop application and wait for it to read the MCU settings. Then enter the following values.

| Parameter | Value |
| --------------------------- | -------------------------------------------------- |
| Sample rate (Hz) | 80000 to retain the original ADC and counting rate |
| FFT decimation (MCU / host) | **80** |
| FFT low (Hz) | 0 |
| FFT high (Hz) | 100 |
| Host FFT samples | **1024** for a bin spacing comparable to the MCU FFT |
| Stream decimation | Leave at 2, or set to 1 to preserve more waveform detail if the connection has enough bandwidth. |
| MCU FFT auto | Check for continuous updates, or click MCU FFT (single) for one acquisition. |

Wait for the GUI to send the changes and read back the settings, then click Save to flash.

These settings give the following sampling rate, acquisition time, and bin spacing.

```text
Effective FFT sampling rate = 80000 / 80 = 1000 S/s
MCU FFT acquisition time = 1024 / 1000 = 1.024 s
MCU FFT bin spacing = 1000 / 1024 = 0.9765625 Hz
```

Each new MCU acquisition takes at least about 1.024 seconds, plus processing, transmission, and display time. Increasing Host FFT samples gives a finer frequency grid on the computer and requires more history. The 65536 samples shown in older screenshots are optional.

### 13.5.2. Decimation Factor and Frequency Range

The new `fft_dec` parameter controls FFT decimation independently.

- The default is **10**. At the default ADC rate of 10 kHz, the FFT input rate is 1 kHz.
- The allowed range is **1 to min(1000, floor(Fs/2))**, keeping the effective FFT sampling rate at or above 2 S/s.
- **1 disables decimation.**
- `Stream decimation` controls how often samples are transmitted. The separate `fft_dec` setting controls displacement FFT analysis.
- Changing `fft_dec` leaves the raw ADC sampling, fringe counting, high-pass detection, OLED displacement trace, large displacement readout, and PP unchanged.
- The firmware caps `FFT high` at `Fs/(2×fft_dec)`. Set `FFT low` at least 1 Hz below the upper limit.
- If the firmware lowers the upper frequency limit automatically, reducing the decimation factor later leaves that limit in place. Restore it manually as needed.

On the OLED, hold SW1 to enter the menu. Briefly press SW1 repeatedly to reach **FFT dec**, between Stream and FFT low. Use SW2 to decrease the factor or SW3 to increase it. Hold either button for continuous adjustment. Hold SW1 to save and exit.

On the FFT page, briefly press SW3 for one acquisition or SW2 to toggle automatic mode. `D` shows the decimation factor used for the last completed result, and `df` shows its actual bin spacing. The previous result stays on screen until a new one is ready.

You can also send the following commands.

```text
SET fft_dec 80
SET fft_min 0
SET fft_max 100
SAVE
FFTAUTO 1
```

When the new settings take effect, any acquisition using the old decimation factor restarts. If a single acquisition has already finished, request a new one by clicking MCU FFT (single) or enabling automatic mode.

### 13.5.3. FFT Processing

The MCU continues to compute displacement from the count at the full sampling rate. The FFT processing path averages each block of D consecutive displacement samples into one FFT input sample and collects 1024 of these samples.

```text
ADC → Filtering and fringe counting → Unsmoothed displacement from counts → Average every D samples → 1024-point FFT
```

The MCU subtracts the initial count for the current acquisition before converting to nm. It uses integer count differences and a 64-bit integer accumulator to preserve small changes at large absolute displacements. FFT processing removes the mean, applies a Hann window, and normalizes the single-sided amplitude spectrum. Spectral amplitudes are in nm.

Block averaging is equivalent to a rectangular-window FIR low-pass filter followed by decimation. It provides **only limited alias rejection**. Displacement components well above the new Nyquist frequency can still alias into the spectrum. The filter also attenuates amplitudes near Nyquist. This version applies no compensation for the filter’s frequency response.

For accurate low-frequency amplitude measurements, keep the frequency of interest well below the effective FFT sampling rate. For example, at 1000 S/s, ideal block averaging attenuates a 10 Hz signal by about 0.016%, so its effect on the dominant peak amplitude is small. This estimate covers block averaging alone. It excludes counting errors, the effects of the window when a peak falls between FFT bins, and other sources of error.

### 13.5.4. Comparing the MCU and GUI FFTs

The new `FFT decimation (MCU / host)` control sends the decimation factor to the MCU and sets the target FFT sampling rate on the computer.

- The desktop application averages the displacement samples it receives. For integer ratios, it uses ordinary block averaging. For noninteger ratios, it integrates the zero-order-held signal over each interval to calculate the average.
- For example, with an ADC rate of 80 kHz, Stream decimation = 2, and FFT decimation = 80, the computer averages every 40 received samples to obtain the same rate of 1000 S/s.
- If FFT decimation is smaller than Stream decimation, the computer cannot recover samples that were never transmitted. The host FFT uses the incoming sample rate and displays `Host limited by stream rate`.
- Host FFT samples specifies the **number of FFT samples after averaging**. When fewer samples are available, the application uses a shorter power-of-two length. It needs at least 64 averaged samples.
- The existing 2,000,000-sample history buffer also limits the available FFT length. A large decimation factor combined with a long FFT may exceed the buffer capacity. The GUI reports the actual `T` and `df`.
- The desktop smoothing window affects only the displayed smoothed trace and its CSV column. It has no effect on FFT decimation.

The MCU and computer select their acquisition windows independently. Stream decimation and packet loss can also affect the desktop data, so **the two spectra may differ from bin to bin**. To compare them on the same frequency grid, use the same effective sampling rate and set Host FFT samples to 1024. For stable periodic motion, the dominant peaks should be close. This version cannot verify bin-by-bin agreement for an identical acquisition window.

The interface includes the following fixes.

- All four plots reserve the same width for the vertical axis. The first three time-domain plots share a time axis, and the plot boundaries stay aligned when zooming.
- The MCU spectrum shows only actual frequency bins within the selected band. Sparse bins appear as dots. The trace ends at the last in-band bin without drawing a long line to the next bin outside the band.
- The dominant peak readout shows `-- Hz` if the band contains fewer than 3 non-DC bins, the strongest peak falls in the first non-DC bin, or there is no valid AC amplitude. This prevents the GUI from reporting 78.125 Hz as a valid result for motion near 10 Hz.
- The OLED reports `Too few FFT bins` or `Peak unresolved` as appropriate. Increase D to extend the observation time. If the selected band is too narrow, widen it as well.
- The GUI shows the target sampling rate and the actual T and df for the result. If the existing MCU spectrum used an earlier effective sampling rate, the GUI prompts you to acquire a new one.

These basic checks assess bin coverage and observation time. They neither identify the fundamental frequency nor estimate confidence from the signal-to-noise ratio.

### 13.5.5. Frequency Resolution and Interpreting the Dominant Peak

The MCU always uses 1024 samples after decimation. Host FFT samples ranges from 1024 to 65536 and defaults to 4096. The frequency range controls only the display and the dominant peak search. Acquisition time and bin spacing remain unchanged.

```text
Effective MCU FFT sampling rate = Fs / D
Effective host FFT sampling rate = Fs / max(D, Stream decimation)
Bin spacing df = Effective FFT sampling rate / Actual FFT length
Acquisition time T = Actual FFT length / Effective FFT sampling rate
```

| ADC Fs   | FFT D        | Effective MCU sampling rate | MCU T    | MCU df       |
| -------- | ---------- | -------------- | -------- | ------------ |
| 10000 Hz | 10 (default) | 1000 S/s       | 1.024 s  | 0.9765625 Hz |
| 80000 Hz | 80         | 1000 S/s       | 1.024 s  | 0.9765625 Hz |
| 80000 Hz | 200        | 400 S/s        | 2.560 s  | 0.390625 Hz  |
| 80000 Hz | 1          | 80000 S/s      | 0.0128 s | 78.125 Hz    |

Increasing D lets the same 1024 samples cover a longer interval, giving finer bin spacing. It also reduces the highest frequency you can analyze and increases the wait for each acquisition. Avoid lowering the ADC sampling rate solely to improve low-frequency FFT resolution, as this can impair the detection of fast fringes.

The dominant peak is the strongest non-DC spectral peak in the selected band. It may differ from the fundamental frequency of the motion. Peak interpolation contributes to the displayed decimal places, which do not establish measurement accuracy. Significant drift can also affect the low-frequency spectrum.

The desktop Time span setting is independent of Host FFT samples. Display smoothing is independent of FFT block averaging. The FFT trace shows spectral amplitude in nm, a different quantity from the time-domain peak-to-peak displacement (PP).

## 13.6. Recording Data and Exporting CSV Files

### 13.6.1. Recording Procedure

1. Connect the device and verify that the waveform is continuous and the count responds correctly.
2. Finish adjusting the settings and establish the zero reference.
3. Click **Start recording** to begin a new recording.
4. Click **Stop recording** when finished.
5. Use the appropriate Export buttons to save each CSV file you need.

**Start recording collects data in computer memory without continuously writing it to disk.** Export the data before closing the application. Longer recordings consume more memory.

- Clicking Start recording again clears the previous recording buffer and starts a new recording. Export the previous recording first.
- When no recording is available, waveform export uses the circular history buffer. It holds up to 2,000,000 samples, or about 400 seconds at the default rate of 5000 S/s.
- When a recording is available, waveform export uses the recorded data, including samples outside the visible time window.
- Clear history clears the time-domain history, event buffer, and recording buffer. The MCU count remains unchanged.
- Recording continues while the display is paused. Use Stop recording to end the recording.
- The FFT CSV contains the currently retained spectra. It does not include a time-frequency analysis of the entire recording.

### 13.6.2. Export waveform CSV

| Column | Meaning |
| -------------------------- | ------------------------------------------------------------ |
| `time_s` | Relative time in seconds, calculated by the desktop application from the sample index and sampling rate. This is independent of the calendar date and time. |
| `mcu_index` | MCU sample index |
| `raw_mV` | Raw ADC voltage in mV |
| `filtered_mV` | Median-filtered voltage in mV |
| `jump_score_mV` | Jump score used for counting, in mV. When high-pass filtering is enabled, this is the filtered score. |
| `count` | Signed cumulative count |
| `displacement_nm` | Unsmoothed displacement calculated from the count, in nm |
| `displacement_smoothed_nm` | Estimated displacement in nm, calculated using the smoothing settings in effect at export |
| `smooth_window_ms` | Smoothing window duration at export, in ms |
| `smooth_centered` | 0 = Trailing, 1 = Centered |

The smoothing columns use the settings in effect **at export time**. They do not preserve a time history of changes made during the experiment. Values may be NaN at boundaries and near data gaps. Keep a separate experiment log if you need to track all parameter changes.

### 13.6.3. Export events CSV

The columns are `time_s`, `mcu_index`, `jump_sign`, `status`, `jump_mV`, `count_after`, and `displacement_nm`.

- `accepted` indicates a valid event that contributed to the count.
- `review_mixed_polarities` indicates that the group contained both positive and negative candidates. The firmware skipped the group.
- `jump_sign` gives the sign of the jump score. The Polarity setting also determines whether the count increases or decreases.

### 13.6.4. Export FFT CSV

The columns are `mcu_freq_Hz`, `mcu_amp_nm`, `host_freq_Hz`, and `host_amp_nm`. The export includes only non-DC bins in the currently selected frequency band.

The MCU and host frequency grids may differ, so amplitudes in the same row may correspond to different frequencies. Analyze each frequency–amplitude column pair separately. Do not subtract the two amplitude columns row by row.

## 13.7. Status Indicators and Troubleshooting

| Symptom or status | What to check |
| ---------------------- | ------------------------------------------------------------ |
| Serial port missing or connection fails | Click Refresh. Check the USB data cable and native USB connector. Close any other application using the port. |
| Connected but no continuous waveform | Verify that Streaming on is checked and that the frames counter is increasing. Test communication with Read from MCU. |
| Displacement direction is reversed | Calibrate Polarity by moving the target in a known direction. |
| Count stays fixed | Check the ADC waveform, whether the score crosses either threshold, and whether the filter window is too long. |
| Count keeps changing with the target stationary | Check noise, low-frequency drift in the score baseline, Threshold, Score HP, and the event merging settings. |
| Many mixed events | Check whether groups contain events of both polarities. A large Merge gap can combine adjacent transitions. |
| MCU dominant peak does not update | Click MCU FFT (single) or enable MCU FFT auto. The previous result remains on screen until a new one is ready. |
| Dominant peak reads -- Hz | Data may be unavailable, AC displacement may be absent, the band may contain fewer than 3 non-DC bins, or the strongest peak may fall in the first non-DC bin. Check D, the observation time, and the frequency range. |
| `lost` increases | The desktop application detected gaps in frame sequence numbers. Check the connection and transmission load. |
| `crc err` increases | Received frames failed the checksum test. Check the connection, data transmission, and firmware and software versions. |
| `MCU stream drop` increases | The MCU waveform transmit buffer dropped data. Increase Stream dec or reduce the transmission load. |
| `ADC ovf` increases | The ADC acquisition buffer overflowed. Check the processing load and reduce the sampling rate or filter workload. |

An ADC overflow leaves an interval of samples unprocessed. Even if acquisition resumes, some fringes may have gone uncounted during that interval. Reestablish the zero reference after fixing the problem. Increasing Stream dec mainly reduces transmission load. The MCU still performs displacement reconstruction at the full sampling rate.

## 13.8. Saving Settings and Running Experiments

- On startup, the MCU loads the saved settings. It uses the defaults if no valid configuration is available.
- The count and displacement zero reference are lost on restart. Establish a new reference after powering on.
- Load defaults applies the defaults immediately. To retain them after a restart, click Save to flash or save and exit from the OLED menu.
- Changing the wavelength changes the count-to-displacement scale. Set it before starting the experiment.
- Before collecting experimental data, check the waveform, direction, thresholds, mixed events, and ADC ovf. Then zero the count and start recording.
- Export the data before clearing the history, starting another recording, or closing the application.


## 13.9. Operating Checklist (Appendix)

1. Connect the device and use Read from MCU to check the active settings.
2. Verify the wavelength, sampling rate, polarity, score high-pass cutoff, threshold, and Merge gap.
3. Check whether ADC ovf, stream drop, or lost continues to increase.
4. Click Reset count with the target at the reference position.
5. Set FFT dec, the FFT frequency range, and Host FFT samples. Enable MCU FFT auto for continuous MCU updates.
6. Once the settings have been sent, click Save to flash, then Start recording.
7. When finished, click Stop recording and export the waveform, events, and FFT CSV files.
8. Confirm that the files have been saved before clicking Clear history, starting another recording, or closing the application.
