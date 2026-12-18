# pocket-cinema

A movie-quote sound pack and safe installer for **EdgeTX** radios, built on a
RadioMaster Pocket. It should work on any EdgeTX radio with an SD card.

Swap your radio's startup, shutdown, warning and telemetry callouts for film
lines, and add armed, disarmed and turtle-mode sounds. Then roll it all back with
one command.

> **No movie audio is distributed here.** The repo ships a [sound manifest](manifest.json)
> that lists which line goes where, tools to import **your own** clips, and a set
> of original synthesized example sounds (CC0) so everything works out of the box.

## Sound inventory

| # | Slot | EdgeTX file | Line | Source |
|---|---|---|---|---|
| 1 | Startup | `SYSTEM/hello.wav` | "Hello, cutie pie." | Arnold Schwarzenegger |
| 2 | Shutdown | `SYSTEM/bye.wav` | "Hasta la vista, baby." | *Terminator 2: Judgment Day* (1991) |
| 3 | Throttle warning | `SYSTEM/thralert.wav` | A Doc Brown exclamation | *Back to the Future* (1985) |
| 4 | Switch warning | `SYSTEM/swalert.wav` | "Boo, you whore." | *Mean Girls* (2004) |
| 5 | Armed | `pcarm.wav` (track) | "Get in, loser." | *Mean Girls* (2004) |
| 6 | Disarmed | `pcdisa.wav` (track) | "No disassemble!" | *Short Circuit* (1986), Johnny 5 |
| 7 | Telemetry lost | `SYSTEM/telemko.wav` | "Need input!" | *Short Circuit* (1986), Johnny 5 |
| 8 | Telemetry recovered | `SYSTEM/telemok.wav` | "Johnny Five is alive!" | *Short Circuit* films, Johnny 5 |
| 9 | Turtle mode | `pcturt.wav` (track) | "Terrain, terrain. Pull up." | Helicopter GPWS-style terrain warning |

All paths are relative to `SOUNDS/<lang>/` on the SD card (`en` by default).
*System* sounds play automatically. *Tracks* need a Special Function in your
model (see [docs/SPECIAL_FUNCTIONS.md](docs/SPECIAL_FUNCTIONS.md)).

Every slot has an original example sound in [`examples/`](examples/), and
`examples/LICENSE.md` explains how they were made.

## Requirements

* Linux (macOS works too), Python 3.9+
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
  files inside `SOUNDS/<lang>/`. Path containment, symlink and protected-folder
  checks enforce this (`MODELS/`, `RADIO/`, `FIRMWARE/`, `SCRIPTS/`, `BACKUP/`).
  Model setup is printed for you to apply yourself.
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

## Development

```bash
python3 -m unittest discover -s tests -v   # runs against a temporary mock SD card
python3 tools/make_examples.py             # regenerate examples (deterministic)
```

Run the tests before submitting changes.

## Licence

* Code: [MIT](LICENSE)
* Example sounds in `examples/`: [CC0 1.0](examples/LICENSE.md) (original, synthesized)
* Film titles and quotes in the manifest are references only. All rights to the
  films and their audio belong to their owners. Only install audio you have the
  right to use.

EdgeTX is a separate open-source project and is not affiliated with this one.
