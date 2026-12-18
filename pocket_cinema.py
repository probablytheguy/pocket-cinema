#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""pocket-cinema: cinematic sound pack installer for EdgeTX radios.

Subcommands
  validate  FILE...           check WAVs are 16 kHz / 16-bit / mono PCM
  convert   SRC OUT           convert any audio file to an EdgeTX WAV (needs ffmpeg)
  import    SLOT SRC          convert your own clip into my-sounds/<slot>.wav
  list                        show the sound slots and which clip each will use
  install                     interactive install onto an EdgeTX SD card
  install-script              install the Flight Deck telemetry screen (cinema.lua)
  backups                     list install backups
  rollback  [ID|latest]       undo an install from its backup
  sf-guide                    print Special Function / logical switch setup

Safety rules enforced in code:
  * Only files under SOUNDS/<lang>/ ending in .wav, plus exactly
    SCRIPTS/TELEMETRY/cinema.lua, are ever written.
  * MODELS/ and RADIO/ are never opened for writing. Model setup is documented
    and printed, never applied.
  * Every file that is replaced is backed up (and verified) before writing.
  * Writes are atomic (temp file + fsync + rename) and verified by SHA-256.
  * Any failure during install automatically rolls back that install.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

__version__ = "1.0.0"

REPO_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = REPO_DIR / "manifest.json"
EXAMPLES_DIR = REPO_DIR / "examples"
MY_SOUNDS_DIR = REPO_DIR / "my-sounds"
SCRIPT_SOURCE = REPO_DIR / "lua" / "SCRIPTS" / "TELEMETRY" / "cinema.lua"
SCRIPT_TARGET = "SCRIPTS/TELEMETRY/cinema.lua"
ALLOWED_SCRIPT_TARGETS = (SCRIPT_TARGET,)
MAX_SCRIPT_BYTES = 48 * 1024

# Lua APIs that can change model/radio state, outputs, audio, telemetry or files.
# The Flight Deck must be strictly read-only, so any of these is refused.
FORBIDDEN_LUA = (
    "model.set", "model.insert", "model.delete", "model.reset", "model.swap",
    "setTelemetryValue", "crossfireTelemetryPush", "sportTelemetryPush",
    "ghostTelemetryPush", "accessTelemetryPush", "serialWrite", "setSerialBaudrate",
    "setShmVar", "setStickySwitch", "setRTC", "setOutput", "setGlobalVar",
    "playFile", "playTone", "playNumber", "playDuration", "playHaptic", "flushAudio",
    "io.open", "io.write", "os.remove", "os.rename", "dofile", "loadScript",
)

SAMPLE_RATE = 16000
BITS = 16
CHANNELS = 1
WAVE_FORMAT_PCM = 1

MIN_SECONDS = 0.15
HARD_MAX_SECONDS = 30.0
# Peak level (dBFS) below which a clip is considered too quiet to be useful.
MIN_PEAK_DBFS = -30.0
# Warning sounds must stay clearly audible so EdgeTX safety alerts are not muted.
MIN_WARNING_PEAK_DBFS = -12.0
MAX_TRACK_NAME = 6  # keep custom track names short for all EdgeTX radios

PROTECTED_DIRS = ("MODELS", "RADIO", "FIRMWARE", "SCRIPTS", "BACKUP")


class PCError(Exception):
    """User-facing error."""


# --------------------------------------------------------------------------- #
# Manifest
# --------------------------------------------------------------------------- #
def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    seen = set()
    for slot in data["slots"]:
        if slot["id"] in seen:
            raise PCError(f"duplicate slot id {slot['id']!r} in manifest")
        seen.add(slot["id"])
        target = slot["target"]
        if not target.endswith(".wav") or ".." in Path(target).parts or target.startswith("/"):
            raise PCError(f"bad target {target!r} in manifest")
        if slot["kind"] == "track":
            name = slot["track"]
            if not (1 <= len(name) <= MAX_TRACK_NAME) or not name.isalnum() or name != name.lower():
                raise PCError(f"track name {name!r} must be 1-{MAX_TRACK_NAME} lowercase letters/digits")
            if target != f"{name}.wav":
                raise PCError(f"track target for {name!r} must be {name}.wav")
    return data


def slot_by_id(manifest: dict, slot_id: str) -> dict:
    for slot in manifest["slots"]:
        if slot["id"] == slot_id:
            return slot
    ids = ", ".join(s["id"] for s in manifest["slots"])
    raise PCError(f"unknown slot {slot_id!r}; choose one of: {ids}")


# --------------------------------------------------------------------------- #
# WAV validation (pure stdlib, strict RIFF parser)
# --------------------------------------------------------------------------- #
@dataclass
class WavReport:
    path: Path
    ok: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    seconds: float = 0.0
    peak_dbfs: float = float("-inf")

    def summary(self) -> str:
        if not self.ok:
            return "INVALID: " + "; ".join(self.errors)
        s = f"OK {self.seconds:.2f}s peak {self.peak_dbfs:.1f} dBFS"
        if self.warnings:
            s += " (warning: " + "; ".join(self.warnings) + ")"
        return s


def _peak_dbfs(pcm: bytes) -> float:
    import array
    import math

    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return float("-inf")
    peak = max(max(samples), -min(samples))
    if peak == 0:
        return float("-inf")
    return 20 * math.log10(min(peak, 32767) / 32767)


def validate_wav(path: Path, max_seconds: float | None = None, warning_slot: bool = False) -> WavReport:
    rep = WavReport(path=Path(path))
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        rep.errors.append(f"cannot read: {e.strerror}")
        return rep
    if len(data) < 44 or data[0:4] != b"RIFF" or data[8:12] != b"WAVE":
        rep.errors.append("not a RIFF/WAVE file")
        return rep
    riff_size = struct.unpack_from("<I", data, 4)[0]
    if riff_size + 8 > len(data):
        rep.errors.append("truncated file (RIFF size larger than file)")
        return rep

    fmt = None
    pcm = None
    pos = 12
    extra_chunks = []
    while pos + 8 <= len(data):
        cid = data[pos : pos + 4]
        size = struct.unpack_from("<I", data, pos + 4)[0]
        body = data[pos + 8 : pos + 8 + size]
        if len(body) != size:
            rep.errors.append(f"truncated {cid.decode('latin-1')!r} chunk")
            return rep
        if cid == b"fmt ":
            fmt = body
        elif cid == b"data":
            pcm = body
        else:
            extra_chunks.append(cid.decode("latin-1").strip())
        pos += 8 + size + (size & 1)

    if fmt is None or len(fmt) < 16:
        rep.errors.append("missing or short fmt chunk")
        return rep
    if pcm is None:
        rep.errors.append("missing data chunk")
        return rep
    tag, ch, rate, byte_rate, align, bits = struct.unpack_from("<HHIIHH", fmt, 0)
    if tag != WAVE_FORMAT_PCM:
        rep.errors.append(f"encoding tag {tag:#x}, expected plain PCM (1)")
    if rate != SAMPLE_RATE:
        rep.errors.append(f"{rate} Hz, expected {SAMPLE_RATE} Hz")
    if bits != BITS:
        rep.errors.append(f"{bits}-bit, expected {BITS}-bit")
    if ch != CHANNELS:
        rep.errors.append(f"{ch} channels, expected mono")
    if not rep.errors and (align != 2 or byte_rate != SAMPLE_RATE * 2):
        rep.errors.append("inconsistent fmt header (block align / byte rate)")
    if rep.errors:
        return rep
    if len(pcm) % 2:
        rep.errors.append("odd-sized PCM data")
        return rep

    rep.seconds = len(pcm) / (SAMPLE_RATE * 2)
    rep.peak_dbfs = _peak_dbfs(pcm)
    limit = max_seconds if max_seconds is not None else HARD_MAX_SECONDS
    if rep.seconds < MIN_SECONDS:
        rep.errors.append(f"too short ({rep.seconds:.2f}s < {MIN_SECONDS}s)")
    if rep.seconds > limit:
        rep.errors.append(f"too long ({rep.seconds:.2f}s > {limit:g}s)")
    if rep.peak_dbfs == float("-inf"):
        rep.errors.append("silent (all samples zero)")
    elif rep.peak_dbfs < MIN_PEAK_DBFS:
        rep.errors.append(f"too quiet (peak {rep.peak_dbfs:.1f} dBFS < {MIN_PEAK_DBFS:g})")
    elif warning_slot and rep.peak_dbfs < MIN_WARNING_PEAK_DBFS:
        rep.errors.append(
            f"safety warning clip too quiet (peak {rep.peak_dbfs:.1f} dBFS < {MIN_WARNING_PEAK_DBFS:g}); "
            "warnings must stay clearly audible"
        )
    if extra_chunks:
        rep.warnings.append("extra chunks " + ",".join(extra_chunks) + " (re-run convert to strip)")
    rep.ok = not rep.errors
    return rep


# --------------------------------------------------------------------------- #
# Conversion (ffmpeg)
# --------------------------------------------------------------------------- #
def convert_audio(
    src: Path,
    out: Path,
    *,
    trim_silence: bool = True,
    normalize: bool = True,
    max_seconds: float | None = None,
    fit: bool = False,
    overwrite: bool = False,
) -> WavReport:
    if shutil.which("ffmpeg") is None:
        raise PCError("ffmpeg not found; install it (e.g. 'sudo pacman -S ffmpeg' or 'sudo apt install ffmpeg')")
    src = Path(src)
    out = Path(out)
    if not src.is_file():
        raise PCError(f"source not found: {src}")
    if out.suffix.lower() != ".wav":
        raise PCError("output must end in .wav")
    if out.exists() and not overwrite:
        raise PCError(f"{out} exists (use --force to replace it)")

    filters = []
    if trim_silence:
        filters += [
            "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.05",
            "areverse",
            "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.08",
            "areverse",
        ]
    if normalize:
        # Peak-normalize to about -1 dBFS without heavy compression.
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

    with tempfile.TemporaryDirectory() as tmp:
        stage1 = Path(tmp) / "stage1.wav"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(src), "-map", "0:a:0", "-vn"]
        if filters:
            cmd += ["-af", ",".join(filters)]
        cmd += ["-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", "-map_metadata", "-1",
                "-fflags", "+bitexact", "-flags:a", "+bitexact", str(stage1)]
        _run(cmd)
        final = stage1
        if max_seconds:
            rep = validate_wav(stage1, max_seconds=HARD_MAX_SECONDS * 10)
            if rep.seconds > max_seconds:
                final = Path(tmp) / "stage2.wav"
                if fit and rep.seconds / max_seconds <= 2.0:
                    af = f"atempo={rep.seconds / max_seconds * 1.01:.4f}"
                    _run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(stage1), "-af", af,
                          "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", "-map_metadata", "-1",
                          "-fflags", "+bitexact", "-flags:a", "+bitexact", str(final)])
                else:
                    fade = 0.15
                    _run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(stage1), "-t", f"{max_seconds:.3f}",
                          "-af", f"afade=t=out:st={max(0, max_seconds - fade):.3f}:d={fade}",
                          "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", "-map_metadata", "-1",
                          "-fflags", "+bitexact", "-flags:a", "+bitexact", str(final)])
        rep = validate_wav(final, max_seconds=max_seconds)
        if not rep.ok:
            raise PCError(f"converted audio failed validation: {rep.summary()}")
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = final.read_bytes()
        _atomic_write(out, payload)
        if _sha256(out) != hashlib.sha256(payload).hexdigest():
            raise PCError("output verification failed")
    return validate_wav(out, max_seconds=max_seconds)


def _run(cmd: list[str]) -> None:
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise PCError("ffmpeg failed: " + (res.stderr.strip().splitlines() or ["unknown error"])[-1])


# --------------------------------------------------------------------------- #
# SD card handling
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _atomic_write(dest: Path, payload: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".pc-", suffix=".tmp", dir=dest.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise
    try:
        dfd = os.open(dest.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass  # some filesystems (vfat) do not support directory fsync


def is_edgetx_card(root: Path) -> bool:
    return (root / "SOUNDS").is_dir() and (
        (root / "edgetx.sdcard.version").is_file() or (root / "RADIO").is_dir()
    )


def find_cards() -> list[Path]:
    user = os.environ.get("USER") or ""
    bases = [Path("/run/media") / user, Path("/media") / user, Path("/media"), Path("/mnt"), Path("/Volumes")]
    found: list[Path] = []
    for base in bases:
        try:
            for p in sorted(base.iterdir()):
                if p.is_dir() and is_edgetx_card(p) and p not in found:
                    found.append(p)
        except OSError:
            continue
    return found


class Card:
    def __init__(self, root: Path, lang: str = "en"):
        self.root = Path(root).resolve()
        if not is_edgetx_card(self.root):
            raise PCError(f"{self.root} does not look like an EdgeTX SD card (no SOUNDS/ folder)")
        if not lang.isalpha() or len(lang) > 3:
            raise PCError(f"bad language code {lang!r}")
        self.lang = lang
        self.sounds = self.root / "SOUNDS" / lang
        if not self.sounds.is_dir():
            raise PCError(f"{self.sounds} missing: install the EdgeTX '{lang}' voice pack first")

    @property
    def sdcard_version(self) -> str:
        p = self.root / "edgetx.sdcard.version"
        return p.read_text(errors="replace").strip() if p.is_file() else "unknown"

    def target_path(self, rel: str) -> Path:
        """Resolve a manifest target and prove it stays inside SOUNDS/<lang>/."""
        dest = (self.sounds / rel)
        if dest.is_symlink():
            raise PCError(f"refusing to write through symlink {dest}")
        resolved = dest.resolve()
        sounds = self.sounds.resolve()
        if sounds not in resolved.parents or resolved.suffix.lower() != ".wav":
            raise PCError(f"refusing to write outside {sounds}: {resolved}")
        rel_root = resolved.relative_to(self.root)
        if rel_root.parts[0].upper() in PROTECTED_DIRS:
            raise PCError(f"refusing to write protected path {rel_root}")
        return resolved

    def script_path(self, rel: str) -> Path:
        """Resolve one of the explicitly allowed script targets (nothing else)."""
        if rel not in ALLOWED_SCRIPT_TARGETS:
            raise PCError(f"refusing to write {rel}: not an allowed script target")
        dest = self.root / rel
        if dest.is_symlink() or dest.parent.is_symlink():
            raise PCError(f"refusing to write through symlink {dest}")
        if not dest.parent.is_dir():
            raise PCError(f"{dest.parent} missing: is this a complete EdgeTX SD card?")
        resolved = dest.resolve()
        if resolved != self.root / rel:
            raise PCError(f"refusing to write outside the card: {resolved}")
        return resolved

    def resolve_entry(self, rel_root: str) -> Path:
        """Map a backup entry (path relative to the card root) to a checked path."""
        if rel_root in ALLOWED_SCRIPT_TARGETS:
            return self.script_path(rel_root)
        prefix = Path("SOUNDS") / self.lang
        return self.target_path(str(Path(rel_root).relative_to(prefix)))


# --------------------------------------------------------------------------- #
# Sources, backups, install, rollback
# --------------------------------------------------------------------------- #
def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "pocket-cinema"


def default_backup_dir() -> Path:
    return state_dir() / "backups"


def pick_source(slot: dict, sounds_dir: Path, examples_dir: Path, examples_only: bool = False) -> tuple[Path | None, str]:
    if not examples_only:
        mine = sounds_dir / f"{slot['id']}.wav"
        if mine.is_file():
            return mine, "your clip"
    ex = examples_dir / f"{slot['id']}.wav"
    if ex.is_file():
        return ex, "example"
    return None, "missing"


def validate_lua(path: Path) -> list[str]:
    """Static checks for the Flight Deck script. Returns a list of problems."""
    errors = []
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        return [f"cannot read {path}: {e.strerror}"]
    if len(data) > MAX_SCRIPT_BYTES:
        errors.append(f"script too large ({len(data)} bytes > {MAX_SCRIPT_BYTES})")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return errors + ["script is not UTF-8 text"]
    code = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    for name in FORBIDDEN_LUA:
        if name in code:
            errors.append(f"uses write-capable API '{name}' (the Flight Deck must be read-only)")
    if "run" not in code or not code.rstrip().endswith("}"):
        errors.append("does not look like an EdgeTX telemetry script (no 'return { ... run = ... }')")
    luac = shutil.which("luac")
    if luac:
        res = subprocess.run([luac, "-p", str(path)], capture_output=True, text=True)
        if res.returncode != 0:
            errors.append("Lua syntax error: " + res.stderr.strip())
    return errors


@dataclass
class PlanItem:
    slot: dict
    source: Path
    origin: str
    dest: Path
    rel: str
    action: str  # "add", "replace", "same"


def build_plan(card: Card, slots: list[dict], sounds_dir: Path, examples_dir: Path,
               examples_only: bool = False) -> tuple[list[PlanItem], list[str]]:
    plan, problems = [], []
    for slot in slots:
        src, origin = pick_source(slot, sounds_dir, examples_dir, examples_only)
        if src is None:
            problems.append(f"{slot['id']}: no clip found (import one or regenerate examples)")
            continue
        rep = validate_wav(src, slot.get("max_seconds"), slot.get("warning", False))
        if not rep.ok:
            problems.append(f"{slot['id']}: {src.name}: {rep.summary()}")
            continue
        dest = card.target_path(slot["target"])
        if dest.exists():
            action = "same" if _sha256(dest) == _sha256(src) else "replace"
        else:
            action = "add"
        rel = str(dest.relative_to(card.root))
        plan.append(PlanItem(slot, src, origin, dest, rel, action))
    return plan, problems


def build_script_plan(card: Card, source: Path = SCRIPT_SOURCE) -> list[PlanItem]:
    problems = validate_lua(source)
    if problems:
        raise PCError("cinema.lua failed checks: " + "; ".join(problems))
    dest = card.script_path(SCRIPT_TARGET)
    if dest.exists():
        action = "same" if _sha256(dest) == _sha256(source) else "replace"
    else:
        action = "add"
    slot = {"id": "flight_deck", "label": "Flight Deck telemetry screen", "kind": "script"}
    return [PlanItem(slot, Path(source), "repo", dest, SCRIPT_TARGET, action)]


def install(card: Card, plan: list[PlanItem], backup_root: Path, log=print) -> Path | None:
    work = [p for p in plan if p.action != "same"]
    if not work:
        log("Nothing to do: every selected sound is already installed.")
        return None
    for item in work:
        if not os.access(item.dest.parent, os.W_OK):
            raise PCError(f"{item.dest.parent} is not writable (card read-only or locked?)")

    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    bdir = backup_root / stamp
    (bdir / "files").mkdir(parents=True, exist_ok=False)
    record = {
        "tool": "pocket-cinema",
        "version": __version__,
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "lang": card.lang,
        "sdcard_version": card.sdcard_version,
        "status": "in-progress",
        "entries": [],
    }

    # 1. back up everything first, verify each copy
    for item in work:
        entry = {"slot": item.slot["id"], "path": item.rel, "existed": item.dest.exists(),
                 "original_sha256": None, "installed_sha256": _sha256(item.source)}
        if entry["existed"]:
            saved = bdir / "files" / item.rel
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item.dest, saved)
            entry["original_sha256"] = _sha256(item.dest)
            if _sha256(saved) != entry["original_sha256"]:
                raise PCError(f"backup verification failed for {item.rel}; nothing was changed")
        record["entries"].append(entry)
    _write_record(bdir, record)
    log(f"Backup saved and verified: {bdir}")

    # 2. write, verify; on any failure undo this session
    done: list[dict] = []
    try:
        for item, entry in zip(work, record["entries"]):
            payload = item.source.read_bytes()
            _atomic_write(item.dest, payload)
            if _sha256(item.dest) != entry["installed_sha256"]:
                raise PCError(f"read-back verification failed for {item.rel}")
            done.append(entry)
            log(f"  {'added   ' if not entry['existed'] else 'replaced'} {item.rel}  <- {item.origin}")
    except BaseException as exc:
        log(f"Install failed ({exc}); rolling back {len(done)} file(s)...")
        _restore_entries(card, bdir, done, force=True, log=log)
        record["status"] = "failed-rolled-back"
        _write_record(bdir, record)
        raise
    _sync()
    record["status"] = "installed"
    _write_record(bdir, record)
    return bdir


def _write_record(bdir: Path, record: dict) -> None:
    _atomic_write(bdir / "backup.json", (json.dumps(record, indent=2) + "\n").encode())


def _sync() -> None:
    try:
        os.sync()
    except AttributeError:
        pass


def list_backups(backup_root: Path) -> list[tuple[Path, dict]]:
    out = []
    if backup_root.is_dir():
        for d in sorted(backup_root.iterdir()):
            f = d / "backup.json"
            if f.is_file():
                try:
                    out.append((d, json.loads(f.read_text())))
                except (OSError, ValueError):
                    continue
    return out


def _restore_entries(card: Card, bdir: Path, entries: list[dict], force: bool, log=print) -> tuple[int, int]:
    restored = skipped = 0
    for entry in reversed(entries):
        dest = card.resolve_entry(entry["path"])
        current = _sha256(dest) if dest.exists() else None
        if current != entry["installed_sha256"] and not force:
            if entry["existed"] and current == entry["original_sha256"]:
                log(f"  already original  {entry['path']}")
            else:
                log(f"  SKIPPED {entry['path']}: changed since install (use --force to restore anyway)")
                skipped += 1
            continue
        if entry["existed"]:
            saved = bdir / "files" / entry["path"]
            if _sha256(saved) != entry["original_sha256"]:
                log(f"  SKIPPED {entry['path']}: backup copy is corrupt")
                skipped += 1
                continue
            _atomic_write(dest, saved.read_bytes())
            if _sha256(dest) != entry["original_sha256"]:
                raise PCError(f"restore verification failed for {entry['path']}")
            log(f"  restored {entry['path']}")
        else:
            if dest.exists():
                dest.unlink()
            log(f"  removed  {entry['path']} (was not present before)")
        restored += 1
    _sync()
    return restored, skipped


def rollback(card: Card, backup_root: Path, backup_id: str = "latest", force: bool = False, log=print) -> tuple[int, int]:
    backups = [(d, r) for d, r in list_backups(backup_root) if r.get("lang") == card.lang]
    if not backups:
        raise PCError(f"no backups found in {backup_root}")
    if backup_id == "latest":
        candidates = [(d, r) for d, r in backups if r.get("status") == "installed"]
        if not candidates:
            raise PCError("no installed (not yet rolled back) backup to restore")
        bdir, record = candidates[-1]
    else:
        match = [(d, r) for d, r in backups if d.name == backup_id]
        if not match:
            raise PCError(f"backup {backup_id!r} not found")
        bdir, record = match[0]
    log(f"Rolling back {bdir.name} ({len(record['entries'])} file(s))")
    restored, skipped = _restore_entries(card, bdir, record["entries"], force=force, log=log)
    record["status"] = "rolled-back" if not skipped else "partially-rolled-back"
    _write_record(bdir, record)
    return restored, skipped


# --------------------------------------------------------------------------- #
# Special Function guide (print-only)
# --------------------------------------------------------------------------- #
def sf_guide(manifest: dict) -> str:
    tracks = {s["id"]: s for s in manifest["slots"] if s["kind"] == "track"}
    arm = tracks.get("armed", {}).get("track", "pcarm")
    dis = tracks.get("disarmed", {}).get("track", "pcdisa")
    turt = tracks.get("turtle", {}).get("track", "pcturt")
    return f"""\
Model setup (do this on the radio or in EdgeTX Companion; this tool never edits models)

System sounds (startup, shutdown, warnings, telemetry) need NO setup: EdgeTX plays
them automatically from SOUNDS/<lang>/SYSTEM/.

Custom tracks need a logical switch + Special Functions in YOUR model:

  1. Logical switch for "armed" (adapt to your arm channel/switch):
       MODEL > LOGICAL SWITCHES > L1
         Func: a>x    V1: CH5    V2: 40    Delay: 0.2
       (or simply use the arm switch position, e.g. SF1 or SA2)

  2. Special Functions:
       SF1  L1    Play Track  {arm:<7}  !1x    (armed)
       SF2  !L1   Play Track  {dis:<7}  !1x    (disarmed)
       SF3  SC2   Play Track  {turt:<7}  !1x    (turtle mode; use YOUR turtle switch)

  '!1x' = play once, but NOT when the radio starts / the model is loaded.
  That is what stops "disarmed" from playing at every power-on.

Equivalent model YAML (reference only, indices will differ in your model):

  logicalSw:
     0:
        func: FUNC_VPOS
        def: "ch(4),40"
        andsw: "NONE"
        delay: 2
        duration: 0
  customFn:
     0:
        swtch: "L1"
        func: PLAY_TRACK
        def: "{arm},!1x"
     1:
        swtch: "!L1"
        func: PLAY_TRACK
        def: "{dis},!1x"
     2:
        swtch: "SC2"
        func: PLAY_TRACK
        def: "{turt},!1x"

Do not disable Throttle or Switch warnings to silence a sound: replace the clip instead.
See docs/SPECIAL_FUNCTIONS.md for details.
"""


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _ask(prompt: str, default: str = "") -> str:
    try:
        ans = input(prompt)
    except EOFError:
        return default
    return ans.strip() or default


def _resolve_card(args) -> Card:
    if args.sd:
        return Card(Path(args.sd), args.lang)
    cards = find_cards()
    if not cards:
        raise PCError("no EdgeTX SD card found; mount it and/or pass --sd /path/to/card")
    if len(cards) == 1:
        return Card(cards[0], args.lang)
    if getattr(args, "yes", False):
        raise PCError("several EdgeTX cards found; pass --sd to choose one")
    print("Several EdgeTX cards found:")
    for i, c in enumerate(cards, 1):
        print(f"  {i}. {c}")
    choice = _ask("Choose card number: ")
    if not choice.isdigit() or not (1 <= int(choice) <= len(cards)):
        raise PCError("no card selected")
    return Card(cards[int(choice) - 1], args.lang)


def _parse_selection(text: str, slots: list[dict]) -> list[dict] | None:
    text = text.strip().lower()
    if text in ("q", "quit", "none", ""):
        return None
    if text in ("a", "all"):
        return list(slots)
    chosen = []
    for part in text.replace(" ", ",").split(","):
        if not part:
            continue
        if "-" in part and all(x.isdigit() for x in part.split("-", 1)):
            lo, hi = (int(x) for x in part.split("-", 1))
            idx = range(lo, hi + 1)
        elif part.isdigit():
            idx = [int(part)]
        else:
            idx = [i for i, s in enumerate(slots, 1) if s["id"] == part]
            if not idx:
                raise PCError(f"unknown selection {part!r}")
        for i in idx:
            if not (1 <= i <= len(slots)):
                raise PCError(f"selection {i} out of range")
            if slots[i - 1] not in chosen:
                chosen.append(slots[i - 1])
    return chosen


def cmd_install(args) -> int:
    manifest = load_manifest()
    card = _resolve_card(args)
    sounds_dir = Path(args.sounds_dir)
    examples_dir = Path(args.examples_dir)
    backup_root = Path(args.backup_dir)
    print(f"EdgeTX card: {card.root}  (sdcard version {card.sdcard_version}, voice '{card.lang}')")
    print("Only files in SOUNDS/{}/ will be written. Models and radio settings are not touched.\n".format(card.lang))

    slots = manifest["slots"]
    if args.slots:
        selected = _parse_selection(args.slots, slots) or []
    else:
        print(" #  Slot                 Target                      Source")
        for i, s in enumerate(slots, 1):
            src, origin = pick_source(s, sounds_dir, examples_dir, args.examples_only)
            if src is not None:
                rep = validate_wav(src, s.get("max_seconds"), s.get("warning", False))
                status = f"{origin}: {rep.summary()}"
            else:
                status = "no clip"
            print(f"{i:>2}  {s['label']:<20} {s['target']:<27} {status}")
        if args.yes:
            selected = list(slots)
        else:
            sel = _ask("\nSelect sounds to install (e.g. 1,3,5-7 | all | q to quit) [all]: ", "all")
            selected = _parse_selection(sel, slots)
            if selected is None:
                print("Nothing selected. No changes made.")
                return 0

    plan, problems = build_plan(card, selected, sounds_dir, examples_dir, args.examples_only)
    for p in problems:
        print(f"  skip: {p}")
    if not plan:
        print("No valid sounds selected. No changes made.")
        return 1 if problems else 0

    print("\nPlan:")
    for item in plan:
        verb = {"add": "ADD    ", "replace": "REPLACE", "same": "same   "}[item.action]
        print(f"  {verb} {item.rel:<34} <- {item.origin} ({item.source.name})")
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0
    if not args.yes:
        if _ask("\nBack up and install these files? [y/N]: ", "n").lower() not in ("y", "yes"):
            print("Cancelled. No changes made.")
            return 0
    bdir = install(card, plan, backup_root)
    if bdir:
        print(f"\nDone. Undo with:  ./install.sh rollback --sd '{card.root}'   (backup id {bdir.name})")
    if any(i.slot["kind"] == "track" for i in plan):
        print("\nCustom tracks need Special Functions in your model. Run:  ./install.sh sf-guide")
    return 0


def snapshot_config(card: Card, dest: Path) -> list[str]:
    """Copy MODELS/*.yml and RADIO/radio.yml off the card (read-only on the card).

    This is a restore point for changes the user makes on the radio afterwards
    (such as assigning the telemetry screen). It is never written back
    automatically.
    """
    files = sorted((card.root / "MODELS").glob("*.yml")) + [card.root / "RADIO" / "radio.yml"]
    saved, index = [], {}
    for f in files:
        if not f.is_file():
            continue
        rel = f.relative_to(card.root)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        data = f.read_bytes()
        out.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        if _sha256(out) != digest:
            raise PCError(f"config snapshot verification failed for {rel}")
        index[str(rel)] = digest
        saved.append(str(rel))
    (dest / "SHA256SUMS.json").write_text(json.dumps(index, indent=2) + "\n")
    return saved


def cmd_install_script(args) -> int:
    card = _resolve_card(args)
    plan = build_script_plan(card, Path(args.source))
    item = plan[0]
    print(f"EdgeTX card: {card.root}")
    print("Only SCRIPTS/TELEMETRY/cinema.lua will be written. Models, radio settings,")
    print("Special Functions and sounds are not touched.\n")
    verb = {"add": "ADD", "replace": "REPLACE", "same": "same"}[item.action]
    print(f"  {verb:<7} {item.rel}")
    if item.action == "same":
        print("\nAlready installed and identical. No changes made.")
        return 0
    if args.dry_run:
        print("\nDry run: no changes made.")
        return 0
    if not args.yes and _ask("\nBack up and install? [y/N]: ", "n").lower() not in ("y", "yes"):
        print("Cancelled. No changes made.")
        return 0
    bdir = install(card, plan, Path(args.backup_dir))
    saved = snapshot_config(card, bdir / "config-snapshot")
    print(f"Model/radio settings snapshot ({len(saved)} files, read-only copy): {bdir / 'config-snapshot'}")
    print(f"\nDone. Undo with:  ./install.sh rollback --sd '{card.root}'   (backup id {bdir.name})")
    print("\nNext, on the radio: MODEL > DISPLAY > Screen 1 > Script > cinema")
    print("See docs/FLIGHT_DECK.md.")
    return 0


def cmd_rollback(args) -> int:
    card = _resolve_card(args)
    if not args.yes and _ask(f"Restore backup '{args.backup_id}' onto {card.root}? [y/N]: ", "n").lower() not in ("y", "yes"):
        print("Cancelled.")
        return 0
    restored, skipped = rollback(card, Path(args.backup_dir), args.backup_id, args.force)
    print(f"Rollback finished: {restored} restored, {skipped} skipped.")
    return 1 if skipped else 0


def cmd_backups(args) -> int:
    items = list_backups(Path(args.backup_dir))
    if not items:
        print(f"No backups in {args.backup_dir}")
        return 0
    for d, r in items:
        slots = ",".join(e["slot"] for e in r.get("entries", []))
        print(f"{d.name}  {r.get('status', '?'):<22} lang={r.get('lang')}  {slots}")
    return 0


def cmd_validate(args) -> int:
    manifest = load_manifest()
    bad = 0
    for f in args.files:
        slot = None
        if args.slot:
            slot = slot_by_id(manifest, args.slot)
        rep = validate_wav(Path(f), slot.get("max_seconds") if slot else None, slot.get("warning", False) if slot else False)
        print(f"{f}: {rep.summary()}")
        bad += not rep.ok
    return 1 if bad else 0


def cmd_convert(args) -> int:
    rep = convert_audio(Path(args.src), Path(args.out), trim_silence=not args.no_trim,
                        normalize=not args.no_normalize, max_seconds=args.max_seconds,
                        fit=args.fit, overwrite=args.force)
    print(f"{args.out}: {rep.summary()}")
    return 0


def cmd_import(args) -> int:
    slot = slot_by_id(load_manifest(), args.slot)
    out = Path(args.sounds_dir) / f"{slot['id']}.wav"
    rep = convert_audio(Path(args.src), out, trim_silence=not args.no_trim, normalize=not args.no_normalize,
                        max_seconds=slot["max_seconds"], fit=args.fit, overwrite=args.force)
    print(f"Imported {slot['label']} -> {out}: {rep.summary()}")
    return 0


def cmd_list(args) -> int:
    for s in load_manifest()["slots"]:
        src, origin = pick_source(s, Path(args.sounds_dir), Path(args.examples_dir))
        ref = s["reference"]
        print(f"{s['id']:<20} {s['target']:<20} [{origin}]  {ref['speaker']}: {ref['quote']}")
    return 0


def cmd_sf_guide(args) -> int:
    print(sf_guide(load_manifest()))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pocket-cinema", description="Cinematic sound pack installer for EdgeTX radios.")
    p.add_argument("--version", action="version", version=f"pocket-cinema {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def card_opts(sp):
        sp.add_argument("--sd", help="path to the mounted EdgeTX SD card (auto-detected if omitted)")
        sp.add_argument("--lang", default="en", help="voice language folder under SOUNDS/ (default: en)")
        sp.add_argument("--backup-dir", default=str(default_backup_dir()), help="where backups are kept")
        sp.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")

    def src_opts(sp):
        sp.add_argument("--sounds-dir", default=str(MY_SOUNDS_DIR), help="your clips (default: my-sounds/)")
        sp.add_argument("--examples-dir", default=str(EXAMPLES_DIR), help=argparse.SUPPRESS)

    sp = sub.add_parser("install", help="interactively install sounds onto the card")
    card_opts(sp)
    src_opts(sp)
    sp.add_argument("--slots", help="non-interactive selection, e.g. 'all' or 'startup,shutdown' or '1,3'")
    sp.add_argument("--examples-only", action="store_true", help="ignore my-sounds/ and use the bundled examples")
    sp.add_argument("--dry-run", action="store_true", help="show the plan without writing anything")
    sp.set_defaults(func=cmd_install)

    sp = sub.add_parser("install-script", help="install the Flight Deck telemetry screen (cinema.lua)")
    card_opts(sp)
    sp.add_argument("--source", default=str(SCRIPT_SOURCE), help=argparse.SUPPRESS)
    sp.add_argument("--dry-run", action="store_true", help="show the plan without writing anything")
    sp.set_defaults(func=cmd_install_script)

    sp = sub.add_parser("rollback", help="restore files from an install backup")
    card_opts(sp)
    sp.add_argument("backup_id", nargs="?", default="latest")
    sp.add_argument("--force", action="store_true", help="restore even if files changed since install")
    sp.set_defaults(func=cmd_rollback)

    sp = sub.add_parser("backups", help="list backups")
    sp.add_argument("--backup-dir", default=str(default_backup_dir()))
    sp.set_defaults(func=cmd_backups)

    sp = sub.add_parser("validate", help="validate WAV files")
    sp.add_argument("files", nargs="+")
    sp.add_argument("--slot", help="also apply the slot's duration/loudness rules")
    sp.set_defaults(func=cmd_validate)

    def conv_opts(sp):
        sp.add_argument("--no-trim", action="store_true", help="keep leading/trailing silence")
        sp.add_argument("--no-normalize", action="store_true", help="keep original loudness")
        sp.add_argument("--fit", action="store_true", help="speed up (max 2x) instead of cutting when too long")
        sp.add_argument("-f", "--force", action="store_true", help="overwrite the output file")

    sp = sub.add_parser("convert", help="convert any audio file to 16 kHz 16-bit mono PCM WAV")
    sp.add_argument("src")
    sp.add_argument("out")
    sp.add_argument("--max-seconds", type=float, default=None)
    conv_opts(sp)
    sp.set_defaults(func=cmd_convert)

    sp = sub.add_parser("import", help="convert your own clip into a slot (my-sounds/<slot>.wav)")
    sp.add_argument("slot")
    sp.add_argument("src")
    src_opts(sp)
    conv_opts(sp)
    sp.set_defaults(func=cmd_import)

    sp = sub.add_parser("list", help="show sound slots and selected sources")
    src_opts(sp)
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("sf-guide", help="print Special Function / logical switch setup")
    sp.set_defaults(func=cmd_sf_guide)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except PCError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
