# my-sounds/

Put your own clips here, named after the slot they replace. The installer uses a
file here in preference to the bundled example of the same slot.

The easiest way is to let the tool convert them for you:

    ./install.sh import startup  ~/clips/whatever.mp3
    ./install.sh import shutdown ~/clips/another.m4a --fit

Expected names: `startup.wav`, `shutdown.wav`, `throttle_warning.wav`,
`switch_warning.wav`, `armed.wav`, `disarmed.wav`, `telemetry_lost.wav`,
`telemetry_recovered.wav`, `turtle.wav`.

Audio files in this folder are ignored by git so personal or copyrighted clips
are never committed. Only use audio you have the right to use.
