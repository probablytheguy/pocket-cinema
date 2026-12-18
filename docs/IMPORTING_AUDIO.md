# Importing your own audio

This repository does not ship movie audio. Movie quotes are copyrighted, so you
supply your own clips (from media you own, recordings you made, or sounds whose
licence allows it) and the tool converts them.

## Requirements EdgeTX needs

| Property | Value |
|---|---|
| Container | RIFF / WAVE |
| Encoding | PCM, `WAVE_FORMAT_PCM` (tag 1), not float, not "extensible" |
| Sample rate | 16000 Hz |
| Bit depth | 16-bit signed little-endian |
| Channels | 1 (mono) |

## Import into a slot

```bash
./install.sh import startup  ~/clips/hello.mp3
./install.sh import shutdown ~/clips/bye.m4a --fit      # speed up (max 2x) instead of cutting
./install.sh import turtle   ~/clips/terrain.wav --no-trim
```

`import` writes `my-sounds/<slot>.wav`. It:

1. decodes anything ffmpeg can read (mp3, m4a, ogg, flac, wav, video files...),
2. takes the first audio stream, trims leading/trailing silence,
3. loudness-normalizes (`loudnorm`, true peak ≤ -1.5 dBFS),
4. resamples to 16 kHz mono 16-bit PCM and strips metadata chunks,
5. shortens to the slot's maximum length (fade-out cut, or `--fit` speed-up),
6. validates the result and verifies the bytes it wrote.

It will not overwrite an existing file unless you pass `--force`.

## Convert without a slot

```bash
./install.sh convert input.mp3 output.wav [--max-seconds 5] [--fit] [--no-normalize]
```

## Validate any WAV

```bash
./install.sh validate my-sounds/*.wav
./install.sh validate --slot throttle_warning my-sounds/throttle_warning.wav
```

Validation checks: RIFF/WAVE structure, no truncated chunks, PCM tag 1,
16000 Hz, 16-bit, mono, consistent header, length between 0.15 s and the slot's
maximum, not silent, peak above -30 dBFS (above -12 dBFS for safety warnings).
Extra chunks such as `LIST` produce a warning; `convert`/`import` strip them.

## Getting clips

Where you get audio is up to you and your local law. Good options:

* rip a short clip from a film you own (e.g. `ffmpeg -ss 01:02:03 -t 3 -i movie.mkv clip.wav`),
* record yourself or a friend doing the line,
* use a text-to-speech engine you're licensed to use,
* use CC0 / CC-BY sound libraries (keep the attribution).

The `reference` field in [`manifest.json`](../manifest.json) names the film,
character and line for each slot, so you know which clip to look for.

## ffmpeg

The converter needs `ffmpeg`. Validation and installation don't.

```bash
sudo pacman -S ffmpeg        # Arch / Omarchy
sudo apt install ffmpeg      # Debian / Ubuntu
sudo dnf install ffmpeg      # Fedora (RPM Fusion)
```
