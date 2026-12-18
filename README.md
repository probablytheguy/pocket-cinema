# pocket-cinema

A movie-quote sound pack and safe installer for **EdgeTX** radios, built on a
RadioMaster Pocket. It should work on any EdgeTX radio with an SD card.

Swap your radio's startup, shutdown, warning and telemetry callouts for film
lines, and add armed, disarmed and turtle-mode sounds. Then roll it all back with
one command.

> **No movie audio is distributed here.** The repo ships a [sound manifest](manifest.json)
> that lists which line goes where, tools to import **your own** clips, and a set
> of original synthesized example sounds (CC0) so everything works out of the box.

It also includes the **Flight Deck**, a retro pixel-art Lua telemetry screen for the
Pocket's 128×64 display that animates the same moments: a "HELLO, CUTIE PIE."
greeting when it first opens, robot eyes when disarmed,
a radar sweep when armed, an upside-down quad in turtle mode, and a broken signal
when telemetry drops.

![Flight Deck](docs/previews/overview.png)

## Sound inventory

The `installed` entries in [manifest.json](manifest.json) record the reference model's files, durations, SHA-256 checksums and triggers. The installer keeps separate default track names to avoid overwriting existing tracks.

| Slot | Installed file | Trigger | Line | Installer file |
|---|---|---|---|---|
| Startup | `SYSTEM/hello.wav` | EdgeTX system | Hello, cutie pie. | `SYSTEM/hello.wav` |
| Shutdown | `SYSTEM/bye.wav` | EdgeTX system | Hasta la vista, baby. | `SYSTEM/bye.wav` |
| Throttle warning | `SYSTEM/thralert.wav` | EdgeTX system | Marty, you're not thinking fourth-dimensionally! | `SYSTEM/thralert.wav` |
| Switch warning | `SYSTEM/swalert.wav` | EdgeTX system | Boo, you whore. | `SYSTEM/swalert.wav` |
| Armed | `shop.wav` | SF2 · `L1` · `!1x` | Get in, loser. We're going shopping. | `pcarm.wav` |
| Disarmed | `nodis.wav` | SF3 · `!L1` · `!1x` | No disassemble! | `pcdisa.wav` |
| Telemetry lost | `SYSTEM/telemko.wav` | EdgeTX system | Need input! | `SYSTEM/telemko.wav` |
| Telemetry recovered | `SYSTEM/telemok.wav` | EdgeTX system | Number Five is alive! | `SYSTEM/telemok.wav` |
| Turtle mode | `terrain.wav` | SF1 · `SC2` · `!1x` | TERRAIN! TERRAIN! PULL UP! | `pcturt.wav` |

SA drives CH5. L1 activates after CH5 stays above +40% for 0.2 seconds. `!L1` is the inverse. All three tracks play once per activation and stay silent at startup. SC2 is SC down.

All paths are relative to `SOUNDS/<lang>/` on the SD card (`en` by default).
*System* sounds play automatically. *Tracks* need a Special Function in your
model (see [docs/SPECIAL_FUNCTIONS.md](docs/SPECIAL_FUNCTIONS.md)).

Every slot has an original example sound in [`examples/`](examples/), and
`examples/LICENSE.md` explains how they were made.

## Flight Deck telemetry screen

| Disarmed | Armed | Turtle | Telemetry lost |
|---|---|---|---|
| ![](docs/previews/disarmed.gif) | ![](docs/previews/armed.gif) | ![](docs/previews/turtle.gif) | ![](docs/previews/telemetry-lost.gif) |

`lua/SCRIPTS/TELEMETRY/cinema.lua` is a read-only telemetry screen for EdgeTX 2.12
(tested on 2.12.6, RadioMaster Pocket). It shows the model name, TX voltage,
aircraft battery, link quality and Timer 1. Every value comes from live data; if
there's no real value it shows `--`. Arm state comes from logical switch **L1**,
and turtle mode from **CH7 / SC**.

```bash
./install.sh install-script      # back up, copy to /SCRIPTS/TELEMETRY/cinema.lua, verify
```

Then on the radio: **MDL → DISPLAY → Screen 1 → Script → cinema**, and press **TELE**.
Full guide, safety notes and simulator test results:
**[docs/FLIGHT_DECK.md](docs/FLIGHT_DECK.md)**.

## Requirements

* Linux (macOS works too), Python 3.10+
* `ffmpeg`, only for converting/importing clips
* An EdgeTX SD card mounted on your computer (radio in USB *Storage* mode, or
  the card in a reader)

No pip packages needed. The tool is a single stdlib-only Python file.

## Installation

```bash
git clone https://github.com/probablytheguy/pocket-cinema.git
cd pocket-cinema
```

### 1. Import your clips (optional)

Skip this to install the bundled example sounds.

```bash
./install.sh import startup             ~/clips/hello-cutie-pie.mp3
./install.sh import shutdown            ~/clips/hasta-la-vista.mp3 --fit
./install.sh import throttle_warning    ~/clips/great-scott.mp3
./install.sh import switch_warning      ~/clips/boo.mp3
./install.sh import armed               ~/clips/get-in-loser.mp3
./install.sh import disarmed            ~/clips/no-disassemble.mp3
./install.sh import telemetry_lost      ~/clips/need-input.mp3
./install.sh import telemetry_recovered ~/clips/johnny-five-is-alive.mp3
./install.sh import turtle              ~/clips/terrain-pull-up.mp3
./install.sh list                       # see what will be used for each slot
```

Clips go into `my-sounds/`, which git ignores. See
[docs/IMPORTING_AUDIO.md](docs/IMPORTING_AUDIO.md) for details.

### 2. Install onto the SD card

Connect the radio, choose **USB Storage** (or insert the card in a reader), then:

```bash
./install.sh                      # auto-detects the card, interactive
./install.sh --sd /path/to/card   # pick the card explicitly
./install.sh --dry-run            # show the plan only
```

The installer:

1. finds the EdgeTX card and checks it has `SOUNDS/<lang>/`,
2. lists every slot with the clip it will use (yours or the example) and its validation result,
3. lets you pick sounds (`all`, `1,3,5-7`, `turtle`, …),
4. shows the plan (`ADD` / `REPLACE` / `same`) and asks for confirmation,
5. backs up every file it will replace, and verifies the backup,
6. writes each file atomically and verifies it by SHA-256,
7. rolls back automatically if anything fails partway.

Non-interactive: `./install.sh install --slots startup,shutdown --yes`.

Eject the card cleanly before you unplug the radio.

### 3. Set up Special Functions for armed, disarmed and turtle

```bash
./install.sh sf-guide
```

Full walkthrough: **[docs/SPECIAL_FUNCTIONS.md](docs/SPECIAL_FUNCTIONS.md)**. It
covers the logical switch, the Special Functions, and how to stop sounds playing
at startup (`!1x`).

### 4. Roll back

```bash
./install.sh backups                 # list backups
./install.sh rollback                # undo the most recent install
./install.sh rollback 20261218-0815  # undo a specific one
```

Backups live in `~/.local/state/pocket-cinema/backups/` (or `$XDG_STATE_HOME`),
on your computer, not the card. Rollback restores the original files, deletes
files the install added, and skips any file you changed since then (`--force`
overrides).

## Safety guarantees

* **Models and radio settings are never written.** The tool only writes `.wav`
  files inside `SOUNDS/<lang>/`, plus exactly `SCRIPTS/TELEMETRY/cinema.lua` for
  `install-script`. Path containment, symlink, allowlist and protected-folder
  checks enforce this (`MODELS/`, `RADIO/`, `FIRMWARE/`, `SCRIPTS/`, `BACKUP/`).
  Model setup is printed for you to apply yourself. `install-script` also saves a
  read-only copy of your model and radio settings before you change the model.
* **The Flight Deck script is read-only.** It calls no setters and plays no
  audio. The installer refuses any script that uses a write-capable API.
* **Flight controls are never changed.** No mixes, outputs, logical switches or
  Special Functions are created for you.
* **EdgeTX safety checks are preserved.** Throttle and switch warnings stay
  enabled; only their sounds change. Silent or quiet clips are rejected, and
  warning slots must peak above -12 dBFS.
* **Everything is reversible.** Verified backups come before every write, and a
  failed install rolls itself back.
* The test suite asserts that `MODELS/` and `RADIO/` are byte-identical after
  every operation.

## Commands

| Command | What it does |
|---|---|
| `./install.sh` / `install` | interactive install (`--sd`, `--lang`, `--slots`, `--dry-run`, `--examples-only`, `--yes`) |
| `import SLOT SRC` | convert your clip into `my-sounds/SLOT.wav` (`--fit`, `--no-trim`, `--no-normalize`, `--force`) |
| `convert SRC OUT` | convert any audio to a 16 kHz / 16-bit / mono PCM WAV |
| `validate FILE…` | check WAVs (`--slot` applies that slot's length/loudness rules) |
| `list` | show slots, targets and which clip will be used |
| `backups` | list install backups |
| `rollback [ID]` | undo an install (`--force` to override changed-file protection) |
| `sf-guide` | print logical switch / Special Function setup |
| `install-script` | install the Flight Deck telemetry screen (`--dry-run`, `--sd`, `--yes`) |

## Development

```bash
python3 -m unittest discover -s tests -v   # runs against a temporary mock SD card
lua tests/lua/test_cinema.lua              # Flight Deck logic tests (Lua 5.3+)
python3 tools/make_examples.py             # regenerate examples (deterministic)
tools/edgetx-sim/run.sh .sim-out           # Flight Deck in the real EdgeTX 2.12.6 simulator core
python3 tools/make_previews.py .sim-out    # rebuild docs/previews (needs Pillow)
```

CI runs the tests on every push.

## Licence

* Code: [MIT](LICENSE)
* Example sounds in `examples/`: [CC0 1.0](examples/LICENSE.md) (original, synthesized)
* Film titles and quotes in the manifest are references only. All rights to the
  films and their audio belong to their owners. Only install audio you have the
  right to use.

EdgeTX is a separate open-source project and is not affiliated with this one.
