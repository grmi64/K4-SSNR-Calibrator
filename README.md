# K4 SSNR Calibrator

A standalone macOS utility for the Elecraft K4. Version 0.1.0 sends the radio’s built-in SSNR noise-floor reset for the Main receiver at the current frequency. It displays the median of three high-resolution K4 S-meter readings in dBm before calibration.

## Install and use

1. Open the DMG and drag **K4 SSNR Calibrator** into Applications. Requires macOS 13 or newer on Apple silicon or Intel.
2. Use Elecraft K4 firmware R40 or newer. On Main, choose USB or LSB, turn on SSNR, and tune to a spot with only band noise in the receive passband.
3. Select **TCP/IP** and enter the radio’s local IPv4 address. If macOS asks for local network access, allow it. For a cable connection, select **USB CAT**, choose the K4 serial port and match its CAT baud rate. Close any other app using the same USB serial port. Configure the USB port for CAT with hardware PTT/keying disabled on the K4.
4. Click **Check radio**, verify the frequency, and click **Calibrate here**. Listen to the receiver to judge the result.

The first beta targets Main and supports local TCP/IP (port 9200) and USB CAT. A nearby-frequency scan, Sub calibration and encrypted K4 Remote are outside this beta.

The app opens CAT only for the requested operation. It checks the frequency, mode, SSNR, and receive state before sending the reset. It leaves the operating frequency and SSNR level as configured on the radio.

## Development

The calibration logic accepts a CAT transport independently of the macOS interface so DX Caliber can reuse it. From the repository root, run `PYTHONPATH=. python3 -B -m unittest discover -s k4_ssnr_standalone`. Build with `./k4_ssnr_standalone/build.command /path/to/new/output` using Xcode Command Line Tools and a Python version that supports filtered tar extraction.

References: [Elecraft K4 firmware](https://elecraft.com/pages/k4-high-performance-direct-sampling-sdr-firmware-and-utility) and [NK7Z’s K4 SSNR AutoCalibrate](https://www.nk7z.net/k4-ssnr-autocalibrate/).
