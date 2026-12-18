# Pocket Cinema Flight Deck

A retro pixel-art Lua **telemetry screen** for 128×64 monochrome EdgeTX radios,
built and tested for the **RadioMaster Pocket on EdgeTX 2.12.6**. It matches the
sound pack: the screen shows what the radio is saying.

![Flight Deck states](previews/overview.png)

Each preview below is the real LCD buffer, captured from EdgeTX 2.12.6 running
the script (see [Testing](#testing)).

| Greeting | Disarmed | Armed |
|---|---|---|
| ![greeting](previews/greeting.gif) | ![disarmed](previews/disarmed.gif) | ![armed](previews/armed.gif) |
| **Turtle mode** | **Telemetry lost** | **Telemetry recovered** |
| ![turtle](previews/turtle.gif) | ![lost](previews/telemetry-lost.gif) | ![recovered](previews/telemetry-recovered.gif) |

## Screen states

Highest priority first:

| State | Shown when | Animation | Caption |
|---|---|---|---|
| Telemetry recovered | telemetry comes back after being lost (3 s) | signal bars filling | NUMBER FIVE IS ALIVE! |
| Telemetry lost | telemetry was received, then stopped | collapsing, cracked signal bars and an X-ed antenna | NEED INPUT! (flashing) |
| Turtle mode | CH7 **or** SC above +50 % (SC down) | inverted quad with spinning props | PULL UP! (flashing) |
| Armed | logical switch **L1** is on | radar sweep with blips and scrolling ladders | FLIGHT ACTIVE |
| Greeting | first 3 s the screen is shown after power-on / model load, only in place of *Disarmed* | waving pixel hand and floating hearts | HELLO, CUTIE PIE. |
| Disarmed | otherwise | robot eyes that look around and blink | NO DISASSEMBLE! |

The greeting never hides a warning state: if you're armed, in turtle mode or have
lost telemetry, that screen shows instead. It's an intro card inside this script,
**not** the radio's power-on splash. The Pocket's splash and power-off screens are
built into the firmware, and changing them would mean flashing a custom firmware.
The startup and shutdown *sounds* come from the sound pack.

"Telemetry lost" only appears after telemetry has been seen at least once. Before
the first packet (for example, radio on and quad unplugged) you get the disarmed
screen with `--` values.

## Data shown

| Field | Where it comes from | When there's no real value |
|---|---|---|
| Model name (header) | `model.getInfo().name` | `MODEL` |
| `TX` voltage (header) | `getValue("tx-voltage")` | `TX --` |
| `BAT` aircraft battery | first sensor found of `RxBt` (CRSF/ELRS), `VFAS`, `A1`, `Batt` | `BAT --` |
| `LQ` link quality | `RQly` (CRSF/ELRS uplink LQ) | `LQ --` |
| Timer | `model.getTimer(0)` (Timer 1) | `T1 --` if Timer 1 is OFF |

### No invented numbers

* Telemetry counts as available only while `getRSSI()` is non-zero. In EdgeTX
  2.12.6 `getRSSI()` returns 0 whenever telemetry isn't streaming
  (`radio/src/lua/api_general.cpp`). On CRSF/ELRS it returns the link quality.
* EdgeTX's `getValue()` returns 0 for every telemetry sensor while telemetry
  isn't streaming, so stale values can't leak through. The script also checks
  the streaming state itself before printing any sensor.
* Sensors are looked up with `getFieldInfo()`. A missing sensor shows `--`. The
  script looks again every 3 s, so sensors discovered later appear on their own.
* Nothing is estimated, averaged or remembered.

## Requirements

* EdgeTX **2.12.x** (tested on 2.12.6) on a **128×64** monochrome radio
  (RadioMaster Pocket; it should also suit other 128×64 radios such as the Zorro,
  Boxer and TX12)
* Logical switch **L1** = "armed" (for example `a>x CH5 40`, see
  [SPECIAL_FUNCTIONS.md](SPECIAL_FUNCTIONS.md))
* Turtle mode on **SC down**, passed through to **CH7** (either one is enough)
* For aircraft data: telemetry sensors discovered in the model
  (`MODEL → TELEMETRY → Discover new`)

## Install

### 1. Copy the script (with automatic backup)

Mount the radio's SD card (USB *Storage* mode), then:

```bash
./install.sh install-script --dry-run   # preview
./install.sh install-script             # back up, install, verify
```

This:

* writes only `SCRIPTS/TELEMETRY/cinema.lua`. Every other path on the card is
  refused by the code,
* backs up any existing `cinema.lua` first (verified), so `rollback` can restore it,
* checks the script contains no write-capable API before it's copied,
* saves a **read-only copy of `MODELS/*.yml` and `RADIO/radio.yml`** to your
  computer (`~/.local/state/pocket-cinema/backups/<id>/config-snapshot/`). That's
  your restore point before you change the model in step 2.

To copy it by hand instead, put `lua/SCRIPTS/TELEMETRY/cinema.lua` at
`/SCRIPTS/TELEMETRY/cinema.lua` on the card. Back up the card's `MODELS/` folder first.

### 2. Assign the screen

This is the only model change. `install-script` never makes it. Do it on the radio:

1. Press **MDL** and page to **DISPLAY**.
2. Set **Screen 1** to **Script** and choose **cinema**.
3. Exit, then press **TELE** from the main screen to view it.

You can also make the change in EdgeTX Companion. To undo it, set the screen back
to *None*, or restore the model file from the config snapshot (copy
`config-snapshot/MODELS/modelNN.yml` back to the card yourself).

### Uninstall

```bash
./install.sh rollback      # removes cinema.lua (or restores the previous one)
```

Then set the DISPLAY screen back to *None*.

## Safety

* **Read-only.** The script calls no setters at all: no `model.set*`, outputs,
  trims, global variables, telemetry writes, serial, files, or `loadScript`. It
  only reads values and draws on the LCD. The installer enforces this with a
  static check, and the test suite runs the script in a sandbox where any other
  API call fails.
* **Flight controls are untouched.** A telemetry script can't change mixes or
  channels, and this one doesn't try.
* **Audio is unchanged.** The script plays no sounds. Your Special Function sounds
  and EdgeTX system sounds (including telemetry lost/recovered) keep working as before.
* **Safety checks are unchanged.** Throttle and switch warnings, RSSI/LQ alarms
  and failsafe are all still handled by EdgeTX. No firmware is modified.
* The `background()` function only tracks telemetry state (so "recovered" works
  even if the screen isn't showing). It never draws.

## Performance

Measured on EdgeTX 2.12.6's own Lua engine (Pocket target) in the simulator test:

| Scene | Max Lua VM instructions per frame |
|---|---|
| Disarmed | 377 |
| Armed (radar) | 1,488 |
| Turtle | 393 |
| Telemetry lost | 507 |

* The Lua heap is stable: about 44 KB after start-up, with no growth over 500 frames.
* Animations run at 10 frames/s from precomputed tables (sine/cosine, ring
  points), using only native `lcd.draw*` calls. No bitmaps are loaded.
* The test fails if any frame exceeds 20,000 instructions.

## Customize

Edit the constants at the top of `cinema.lua`:

```lua
local ARM_SOURCE     = "ls1"   -- logical switch L1
local TURTLE_CHANNEL = "ch7"
local TURTLE_SWITCH  = "sc"
local TURTLE_ON      = 512     -- +50 %
local RECOVERED_TIME = 300     -- 3 s banner
local BATT_SENSORS   = { "RxBt", "VFAS", "A1", "Batt" }
local LQ_SENSORS     = { "RQly" }
```

Run the tests again after editing (below).

## Testing

Two layers, both in this repo:

1. **Logic tests** (fast, run in CI): `lua tests/lua/test_cinema.lua`. These run
   the script against a strict mock of the EdgeTX 2.12 API that behaves like the
   firmware (telemetry reads 0 when not streaming, the LCD is only available in
   `run()`, and any non-read-only API call raises an error). They cover every
   state, missing sensors, late sensor discovery, timer on/off, and a
   2,000-frame soak test.
2. **EdgeTX simulator tests** (real firmware): `tools/edgetx-sim/run.sh`. This
   builds EdgeTX **v2.12.6** from the official source for the **Pocket target**
   (`PCB=X7 PCBREV=POCKET`) as a headless native simulator, then runs the script
   through EdgeTX's `loadScript`, Lua engine, LCD driver and fonts. The test
   drives real firmware state: channel outputs, logical switch L1, CRSF sensors
   (`RxBt`, `RQly`), telemetry streaming, and Timer 1. It saves every LCD frame
   and checks the header across states, memory stability and per-frame cost.
   `tools/make_previews.py FRAMES_DIR` turns those frames into the images above.

```bash
tools/edgetx-sim/run.sh .sim-out              # clones + builds EdgeTX once (~10 min), then runs
python3 tools/make_previews.py .sim-out       # needs Pillow
```

Build needs: `git`, `cmake`, `gcc/g++`, and Python with `jinja2`. Qt isn't needed:
the build sets `DISABLE_COMPANION=ON`.

Before flying, check the screen on the radio itself with **props off**: arm,
flip SC, and power the receiver off and on to see each state.
