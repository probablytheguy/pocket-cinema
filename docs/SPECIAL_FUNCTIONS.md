# Special Functions and logical switch setup

pocket-cinema **never edits your models or radio settings**. It only copies WAV
files into `SOUNDS/<lang>/`. Everything on this page is something you set up
yourself, on the radio or in EdgeTX Companion, so you stay in control of how
your model behaves.

Print a short version any time with:

    ./install.sh sf-guide

## Which sounds need setup?

| Slot | File on card | Setup needed |
|---|---|---|
| Startup | `SOUNDS/en/SYSTEM/hello.wav` | none, EdgeTX plays it at power-on |
| Shutdown | `SOUNDS/en/SYSTEM/bye.wav` | none |
| Throttle warning | `SOUNDS/en/SYSTEM/thralert.wav` | none (the warning itself stays enabled) |
| Switch warning | `SOUNDS/en/SYSTEM/swalert.wav` | none (the warning itself stays enabled) |
| Telemetry lost | `SOUNDS/en/SYSTEM/telemko.wav` | none |
| Telemetry recovered | `SOUNDS/en/SYSTEM/telemok.wav` | none |
| Armed | `SOUNDS/en/pcarm.wav` | logical switch + Special Function |
| Disarmed | `SOUNDS/en/pcdisa.wav` | Special Function |
| Turtle mode | `SOUNDS/en/pcturt.wav` | Special Function |

The custom tracks use a `pc` prefix and 6-character names so they never clash
with stock EdgeTX voice files such as `armed.wav`, `disarm.wav` or `turton.wav`.

## 1. Logical switch for "armed"

Use the same channel/switch your flight controller arms on. Example for arming
on CH5 (AUX1), as most Betaflight/INAV setups do:

`MODEL → LOGICAL SWITCHES → L1`

| Field | Value | Why |
|---|---|---|
| Function | `a>x` | true when the arm channel is above the threshold |
| V1 | `CH5` | your arm channel |
| V2 | `40` | between disarmed (-100) and armed (+100) |
| AND switch | `---` | |
| Duration | `---` | |
| Delay | `0.2` | ignores switch bounce / brief passes through the threshold |

If arming is a plain switch position (for example `SA↓`), you can skip the
logical switch and use that switch position directly in the Special Functions
below.

## 2. Special Functions

`MODEL → SPECIAL FUNCTIONS`

| SF | Switch | Function | Value | Repeat |
|---|---|---|---|---|
| SF1 | `L1` | Play Track | `pcarm` | `!1x` |
| SF2 | `!L1` | Play Track | `pcdisa` | `!1x` |
| SF3 | your turtle switch position, e.g. `SC2` | Play Track | `pcturt` | `!1x` |

Make sure the **enable checkbox** of each Special Function is ticked.

Use **Model** Special Functions (not Global Functions) so the sounds only apply
to the models you want.

### Equivalent YAML (reference only)

This is what EdgeTX stores in `MODELS/modelNN.yml` after you do the above. The
indices in your model will differ. Don't paste this into a model file by hand
unless you have a backup and know the file layout. Using the radio menus or
Companion is safer.

```yaml
logicalSw:
   0:
      func: FUNC_VPOS
      def: "ch(4),40"      # CH5 (zero-based) > 40
      andsw: "NONE"
      delay: 2             # tenths of a second
      duration: 0
customFn:
   0:
      swtch: "L1"
      func: PLAY_TRACK
      def: "pcarm,!1x"
   1:
      swtch: "!L1"
      func: PLAY_TRACK
      def: "pcdisa,!1x"
   2:
      swtch: "SC2"
      func: PLAY_TRACK
      def: "pcturt,!1x"
```

## Stopping sounds from playing at startup

A Special Function whose switch is already true when the radio powers on (or
when you load the model) fires straight away. "Disarmed" (`!L1`) is true at
every power-on, so without precautions it plays on top of the startup sound.

Here are the options, most useful first:

1. **Repeat `!1x`** (shown as `!1x` in the repeat field). It plays once each time
   the switch becomes true, **but not at radio startup or model load**. This is
   the main fix, and the table above already uses it.
2. **Logical-switch delay.** The `0.2` s delay on L1 also filters glitches
   while the receiver/channel values settle.
3. **Startup sound on/off.** To silence `hello.wav` itself, turn off the
   startup sound in `SYS → RADIO SETUP` (stored as `dontPlayHello` in
   `RADIO/radio.yml`). This only affects the hello sound.
4. **Untick the Special Function** to disable a single sound without deleting
   its setup.

Do **not** use the radio's global *Quiet* beep mode, or a silent clip, to
silence a sound. Both also mute safety alerts.

## Safety notes

* Replacing `thralert.wav` / `swalert.wav` only changes the *sound*. The
  throttle and switch warning screens still block until you fix the condition.
  Never tick *Disable throttle warning* or turn off switch warnings to avoid
  hearing a clip.
* The installer refuses silent or very quiet clips, and requires warning slots
  (throttle, switch, telemetry lost) to peak above -12 dBFS so they stay audible.
* Keep warning clips short (the manifest caps them at 4-5 s) so they don't hide
  the next alert.
* Test every sound with props off before flying.
