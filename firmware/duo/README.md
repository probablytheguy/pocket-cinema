# Pocket Duo

Hold power to lift the goggles. Hold again to say goodbye.

| Hello · power on | Peace · power off |
| --- | --- |
| ![Goggle lift and wink](Pocket-Hello.gif) | ![Peace sign and wink](Pocket-Peace.gif) |

Each animation uses 12 monochrome frames at 128 × 64. The radio follows the power button hold time. The GIFs loop for preview. A shutdown warning takes priority. The final wink also replaces the shared sleep image.

## Compatibility

This optional firmware patch targets the RadioMaster Pocket ELRS running [EdgeTX v2.12.6](https://github.com/EdgeTX/edgetx/tree/v2.12.6). The SD installer and sound files are independent. No firmware binaries or personal radio settings are included.

The Pocket shows magenta when ready and after a warning clears. Startup stays blue, warnings stay red and the green charging indication is unchanged. The patch leaves audio triggers, power timing and internal CRSF settings alone.

## Test and prepare the source

Use Git, Node.js, Bash and g++ on Linux. Run these commands from this directory with a fresh checkout. The test patches a temporary copy and compares all decoded frames to the original bitmap data.

```sh
git clone --recursive --branch v2.12.6 https://github.com/EdgeTX/edgetx.git /tmp/edgetx-duo
ET=/tmp/edgetx-duo
bash test.sh "$ET"
node pack.cjs
git -C "$ET" apply --check "$PWD/edgetx.patch" &&
git -C "$ET" apply "$PWD/edgetx.patch" &&
cp pocket_duo.inc "$ET/radio/src/gui/128x64/"
```

## Build and verification

Use Arm GNU Toolchain 14.2.rel1 and the EdgeTX build dependencies. Continue in the same shell with a fresh build directory.

```sh
export EDGETX_VERSION_TAG=v2.12.6
BUILD=$(mktemp -d)
cmake -S "$ET" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release -DPCB=X7 -DPCBREV=POCKET -DUSE_FW_LTO=y
cmake --build "$BUILD" --target arm-none-eabi-configure
cmake --build "$BUILD/arm-none-eabi" --target firmware-size
```

The test build used 520,412 bytes of flash with 3,876 bytes free. The animations share one decoder and 12,070 bytes of compressed data and offsets. The build matched the reference DUO image except for the build timestamp, including an identical 32 KiB bootloader. The host test checked all 24 frames, the final wink and warning text. Hardware timing and runtime stack headroom still need checking.

Back up the SD card and keep matching official Pocket firmware for rollback. Check warnings, calibration, controls, link and failsafe with props removed before flight. To revert, restore the matching firmware through the EdgeTX bootloader.

## Credits

[EdgeTX](https://github.com/EdgeTX/edgetx) supplies the display and GPIO drivers. The [Pocket LED guide](https://www.reddit.com/r/fpv/comments/1sk55an/custom_power_led_color_on_radiomaster_pocket_with/) inspired the color change. EdgeTX-derived changes follow [GPLv2](COPYING).
