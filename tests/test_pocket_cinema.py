# SPDX-License-Identifier: MIT
"""Tests for pocket-cinema, run against a temporary mock EdgeTX SD card.

    python3 -m unittest discover -s tests -v
"""
import hashlib
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
import pocket_cinema as pc  # noqa: E402

HAVE_FFMPEG = shutil.which("ffmpeg") is not None


def make_wav(path, seconds=0.5, rate=16000, channels=1, width=2, amp=0.5, freq=440):
    n = int(rate * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            v = amp * math.sin(2 * math.pi * freq * i / rate)
            for _ in range(channels):
                if width == 2:
                    frames += struct.pack("<h", int(v * 32767))
                else:
                    frames += struct.pack("<B", int(128 + v * 127))
        w.writeframes(bytes(frames))
    return Path(path)


def tree_hashes(root: Path, sub: str):
    out = {}
    base = root / sub
    for p in sorted(base.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def make_mock_card(root: Path) -> Path:
    """Build a minimal but realistic EdgeTX SD card layout."""
    (root / "RADIO").mkdir(parents=True)
    (root / "MODELS").mkdir()
    (root / "SOUNDS" / "en" / "SYSTEM").mkdir(parents=True)
    (root / "edgetx.sdcard.version").write_text("2.8\n")
    (root / "RADIO" / "radio.yml").write_text("semver: 2.12.6\nboard: pocket\ncurrModel: 0\ndontPlayHello: 0\n")
    (root / "MODELS" / "model00.yml").write_text(
        'semver: 2.12.6\nheader:\n   name: "MOCK"\ndisableThrottleWarning: 0\n'
        'switchWarning:\n   SA:\n      pos: up\n'
    )
    for name, freq in [("hello", 300), ("bye", 350), ("thralert", 400), ("swalert", 450),
                       ("telemko", 500), ("telemok", 550), ("lowbatt", 600)]:
        make_wav(root / "SOUNDS" / "en" / "SYSTEM" / f"{name}.wav", freq=freq)
    make_wav(root / "SOUNDS" / "en" / "armed.wav", freq=700)
    (root / "SCRIPTS" / "TELEMETRY").mkdir(parents=True)
    (root / "SCRIPTS" / "TELEMETRY" / "other.lua").write_text("return { run = function() end }\n")
    return root


class ValidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_good(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav"))
        self.assertTrue(r.ok, r.errors)
        self.assertAlmostEqual(r.seconds, 0.5, places=2)

    def test_wrong_rate(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav", rate=44100))
        self.assertFalse(r.ok)
        self.assertIn("44100 Hz", r.summary())

    def test_stereo(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav", channels=2))
        self.assertFalse(r.ok)
        self.assertIn("mono", r.summary())

    def test_8bit(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav", width=1))
        self.assertFalse(r.ok)
        self.assertIn("16-bit", r.summary())

    def test_silent(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav", amp=0))
        self.assertFalse(r.ok)
        self.assertIn("silent", r.summary())

    def test_too_quiet(self):
        r = pc.validate_wav(make_wav(self.d / "a.wav", amp=0.001))
        self.assertFalse(r.ok)

    def test_quiet_warning_slot_rejected(self):
        f = make_wav(self.d / "a.wav", amp=0.1)  # about -20 dBFS
        self.assertTrue(pc.validate_wav(f).ok)
        self.assertFalse(pc.validate_wav(f, warning_slot=True).ok)

    def test_too_long_and_too_short(self):
        self.assertFalse(pc.validate_wav(make_wav(self.d / "a.wav", seconds=3), max_seconds=2).ok)
        self.assertFalse(pc.validate_wav(make_wav(self.d / "b.wav", seconds=0.05)).ok)

    def test_truncated(self):
        f = make_wav(self.d / "a.wav")
        data = f.read_bytes()
        f.write_bytes(data[: len(data) // 2])
        self.assertFalse(pc.validate_wav(f).ok)

    def test_not_wav(self):
        f = self.d / "a.wav"
        f.write_bytes(b"ID3" + b"\0" * 100)
        self.assertFalse(pc.validate_wav(f).ok)

    def test_float_encoding_rejected(self):
        f = make_wav(self.d / "a.wav")
        data = bytearray(f.read_bytes())
        struct.pack_into("<H", data, 20, 3)  # WAVE_FORMAT_IEEE_FLOAT
        f.write_bytes(bytes(data))
        self.assertFalse(pc.validate_wav(f).ok)

    def test_examples_all_valid_for_their_slots(self):
        for slot in pc.load_manifest()["slots"]:
            r = pc.validate_wav(REPO / "examples" / f"{slot['id']}.wav", slot["max_seconds"], slot["warning"])
            self.assertTrue(r.ok, f"{slot['id']}: {r.summary()}")


class ManifestTests(unittest.TestCase):
    def test_manifest_loads(self):
        m = pc.load_manifest()
        ids = [s["id"] for s in m["slots"]]
        self.assertEqual(len(ids), 9)
        for s in m["slots"]:
            if s["kind"] == "system":
                self.assertTrue(s["target"].startswith("SYSTEM/"))

    def test_track_names_do_not_collide_with_stock_sounds(self):
        stock = {"armed", "disarm", "turton", "turtof", "terrain", "warnng"}
        for s in pc.load_manifest()["slots"]:
            if s["kind"] == "track":
                self.assertNotIn(s["track"], stock)

    def test_bad_target_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            m = json.loads(pc.MANIFEST_PATH.read_text())
            m["slots"][0]["target"] = "../../MODELS/model00.wav"
            p = Path(t) / "m.json"
            p.write_text(json.dumps(m))
            with self.assertRaises(pc.PCError):
                pc.load_manifest(p)


class CardFixture(unittest.TestCase):
    """A temporary mock EdgeTX SD card; MODELS/ and RADIO/ must never change."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.card_root = make_mock_card(base / "SDCARD")
        self.backups = base / "backups"
        self.mine = base / "my-sounds"
        self.mine.mkdir()
        self.card = pc.Card(self.card_root)
        self.manifest = pc.load_manifest()
        self.protected_before = {sub: tree_hashes(self.card_root, sub) for sub in ("MODELS", "RADIO")}
        self.scripts_before = tree_hashes(self.card_root, "SCRIPTS")
        self.sounds_before = tree_hashes(self.card_root, "SOUNDS")

    def tearDown(self):
        # Invariant for every test: model and radio configuration never change.
        for sub, before in self.protected_before.items():
            self.assertEqual(tree_hashes(self.card_root, sub), before, f"{sub}/ was modified!")
        self.tmp.cleanup()

    def plan(self, ids=None):
        slots = [s for s in self.manifest["slots"] if ids is None or s["id"] in ids]
        return pc.build_plan(self.card, slots, self.mine, pc.EXAMPLES_DIR)

    def quiet(self, fn, *a, **k):
        with redirect_stdout(io.StringIO()):
            return fn(*a, **k)

    def run_cli(self, args, stdin=""):
        env = dict(os.environ, XDG_STATE_HOME=str(Path(self.tmp.name) / "state"))
        return subprocess.run(
            [str(REPO / "install.sh"), *args],
            input=stdin, capture_output=True, text=True, env=env, timeout=60,
        )


class CardInstallTests(CardFixture):
    def test_install_all_and_rollback(self):
        plan, problems = self.plan()
        self.assertEqual(problems, [])
        actions = {p.slot["id"]: p.action for p in plan}
        self.assertEqual(actions["startup"], "replace")
        self.assertEqual(actions["armed"], "add")
        bdir = self.quiet(pc.install, self.card, plan, self.backups)
        for item in plan:
            self.assertEqual(item.dest.read_bytes(), item.source.read_bytes())
        rec = json.loads((bdir / "backup.json").read_text())
        self.assertEqual(rec["status"], "installed")
        # original stock armed.wav untouched (we use pcarm.wav)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS")["SOUNDS/en/armed.wav"],
                         self.sounds_before["SOUNDS/en/armed.wav"])
        restored, skipped = self.quiet(pc.rollback, self.card, self.backups)
        self.assertEqual((restored, skipped), (len(plan), 0))
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)
        # second rollback of "latest" finds nothing left to undo
        with self.assertRaises(pc.PCError):
            pc.rollback(self.card, self.backups)

    def test_user_clip_preferred_over_example(self):
        make_wav(self.mine / "startup.wav", freq=999)
        plan, _ = self.plan(["startup"])
        self.assertEqual(plan[0].origin, "your clip")

    def test_invalid_user_clip_is_skipped_not_installed(self):
        make_wav(self.mine / "shutdown.wav", rate=44100)
        plan, problems = self.plan(["shutdown"])
        self.assertEqual(plan, [])
        self.assertTrue(problems)

    def test_reinstall_same_is_noop(self):
        plan, _ = self.plan(["startup"])
        self.quiet(pc.install, self.card, plan, self.backups)
        plan2, _ = self.plan(["startup"])
        self.assertEqual(plan2[0].action, "same")
        self.assertIsNone(self.quiet(pc.install, self.card, plan2, self.backups))

    def test_failure_mid_install_rolls_back_automatically(self):
        plan, _ = self.plan()
        real = pc._atomic_write
        calls = {"n": 0}

        def flaky(dest, payload):
            if dest.parent.resolve() != (self.backups.resolve()) and dest.suffix == ".wav":
                calls["n"] += 1
                if calls["n"] == 4:
                    raise OSError("simulated card error")
            return real(dest, payload)

        with mock.patch.object(pc, "_atomic_write", side_effect=flaky):
            with self.assertRaises(OSError):
                self.quiet(pc.install, self.card, plan, self.backups)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)
        recs = pc.list_backups(self.backups)
        self.assertEqual(recs[-1][1]["status"], "failed-rolled-back")

    def test_rollback_skips_files_changed_after_install(self):
        plan, _ = self.plan(["startup", "shutdown"])
        self.quiet(pc.install, self.card, plan, self.backups)
        hello = self.card_root / "SOUNDS/en/SYSTEM/hello.wav"
        make_wav(hello, freq=1234)  # user changed it afterwards
        user_version = hello.read_bytes()
        restored, skipped = self.quiet(pc.rollback, self.card, self.backups)
        self.assertEqual((restored, skipped), (1, 1))
        self.assertEqual(hello.read_bytes(), user_version)
        # --force restores the original
        bid = pc.list_backups(self.backups)[-1][0].name
        self.quiet(pc.rollback, self.card, self.backups, bid, True)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)

    def test_symlink_escape_refused(self):
        sysdir = self.card_root / "SOUNDS/en/SYSTEM/hello.wav"
        sysdir.unlink()
        sysdir.symlink_to(self.card_root / "MODELS/model00.yml")
        with self.assertRaises(pc.PCError):
            self.card.target_path("SYSTEM/hello.wav")

    def test_traversal_refused(self):
        for bad in ("../../MODELS/model00.wav", "../../RADIO/x.wav", "SYSTEM/../../../x.wav"):
            with self.assertRaises(pc.PCError):
                self.card.target_path(bad)

    def test_not_a_card(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(pc.PCError):
                pc.Card(Path(t))

    def test_missing_language(self):
        with self.assertRaises(pc.PCError):
            pc.Card(self.card_root, "de")

    @unittest.skipIf(os.geteuid() == 0, "root ignores permissions")
    def test_read_only_card(self):
        sysdir = self.card_root / "SOUNDS/en/SYSTEM"
        os.chmod(sysdir, 0o555)
        try:
            plan, _ = self.plan(["startup"])
            with self.assertRaises(pc.PCError):
                self.quiet(pc.install, self.card, plan, self.backups)
        finally:
            os.chmod(sysdir, 0o755)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)

    def test_selection_parser(self):
        slots = self.manifest["slots"]
        self.assertEqual(len(pc._parse_selection("all", slots)), 9)
        self.assertIsNone(pc._parse_selection("q", slots))
        sel = pc._parse_selection("1,3-4,turtle", slots)
        self.assertEqual([s["id"] for s in sel], ["startup", "throttle_warning", "switch_warning", "turtle"])
        with self.assertRaises(pc.PCError):
            pc._parse_selection("42", slots)

    # ---- end-to-end through the real CLI / interactive script ---------------
    def test_interactive_install_and_rollback_cli(self):
        sd = str(self.card_root)
        r = self.run_cli(["install", "--sd", sd, "--sounds-dir", str(self.mine)], stdin="1,5\ny\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Backup saved and verified", r.stdout)
        self.assertIn("SOUNDS/en/pcarm.wav", r.stdout)
        self.assertTrue((self.card_root / "SOUNDS/en/pcarm.wav").exists())
        self.assertNotEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)
        r = self.run_cli(["backups"])
        self.assertIn("installed", r.stdout)
        r = self.run_cli(["rollback", "--sd", sd], stdin="y\n")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)

    def test_interactive_cancel_changes_nothing(self):
        r = self.run_cli(["install", "--sd", str(self.card_root), "--sounds-dir", str(self.mine)], stdin="all\nn\n")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Cancelled", r.stdout)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)

    def test_dry_run_changes_nothing(self):
        r = self.run_cli(["install", "--sd", str(self.card_root), "--slots", "all", "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Dry run", r.stdout)
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)
        self.assertFalse((Path(self.tmp.name) / "state").exists())

    def test_noninteractive_install(self):
        r = self.run_cli(["install", "--sd", str(self.card_root), "--examples-only", "--slots", "all", "--yes"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sf-guide", r.stdout)

    def test_sf_guide_prints_without_touching_card(self):
        r = self.run_cli(["sf-guide"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("!1x", r.stdout)
        self.assertIn("pcdisa", r.stdout)


class FlightDeckInstallTests(CardFixture):
    """install-script: only SCRIPTS/TELEMETRY/cinema.lua may be written."""

    def test_install_and_rollback_script(self):
        plan = pc.build_script_plan(self.card)
        self.assertEqual(plan[0].action, "add")
        self.quiet(pc.install, self.card, plan, self.backups)
        dest = self.card_root / "SCRIPTS/TELEMETRY/cinema.lua"
        self.assertEqual(dest.read_bytes(), pc.SCRIPT_SOURCE.read_bytes())
        self.assertEqual(tree_hashes(self.card_root, "SOUNDS"), self.sounds_before)
        self.assertEqual(pc.build_script_plan(self.card)[0].action, "same")
        self.quiet(pc.rollback, self.card, self.backups)
        self.assertFalse(dest.exists())
        self.assertEqual(tree_hashes(self.card_root, "SCRIPTS"), self.scripts_before)

    def test_replace_existing_script_is_backed_up(self):
        dest = self.card_root / "SCRIPTS/TELEMETRY/cinema.lua"
        dest.write_text("-- an older version\nreturn { run = function() end }\n")
        before = tree_hashes(self.card_root, "SCRIPTS")
        plan = pc.build_script_plan(self.card)
        self.assertEqual(plan[0].action, "replace")
        bdir = self.quiet(pc.install, self.card, plan, self.backups)
        self.assertTrue((bdir / "files/SCRIPTS/TELEMETRY/cinema.lua").exists())
        self.quiet(pc.rollback, self.card, self.backups)
        self.assertEqual(tree_hashes(self.card_root, "SCRIPTS"), before)

    def test_write_capable_script_refused(self):
        bad = Path(self.tmp.name) / "bad.lua"
        bad.write_text(pc.SCRIPT_SOURCE.read_text().replace(
            "local function background()", "local function background()\n  model.setTimer(0, {value=0})"))
        with self.assertRaises(pc.PCError):
            pc.build_script_plan(self.card, bad)
        for api in ("playFile('x')", "setTelemetryValue(1)", "io.open('/x','w')"):
            bad.write_text(f"local x = {api}\nreturn {{ run = function() end }}\n")
            self.assertTrue(pc.validate_lua(bad), api)

    def test_comments_do_not_trigger_forbidden_api(self):
        self.assertEqual(pc.validate_lua(pc.SCRIPT_SOURCE), [])

    def test_only_cinema_lua_allowed(self):
        for rel in ("SCRIPTS/TELEMETRY/other.lua", "MODELS/model00.yml", "RADIO/radio.yml",
                    "SCRIPTS/FUNCTIONS/cinema.lua", "SCRIPTS/TELEMETRY/../../MODELS/x.lua"):
            with self.assertRaises(pc.PCError, msg=rel):
                self.card.script_path(rel)

    def test_cli_install_script_dry_run_and_install(self):
        sd = str(self.card_root)
        r = self.run_cli(["install-script", "--sd", sd, "--dry-run"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tree_hashes(self.card_root, "SCRIPTS"), self.scripts_before)
        r = self.run_cli(["install-script", "--sd", sd], stdin="y\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("MODEL > DISPLAY", r.stdout)
        snaps = list((Path(self.tmp.name) / "state").rglob("config-snapshot/MODELS/model00.yml"))
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0].read_bytes(), (self.card_root / "MODELS/model00.yml").read_bytes())
        self.assertTrue((self.card_root / "SCRIPTS/TELEMETRY/cinema.lua").exists())
        self.assertEqual((self.card_root / "SCRIPTS/TELEMETRY/other.lua").read_text(),
                         "return { run = function() end }\n")
        r = self.run_cli(["rollback", "--sd", sd, "--yes"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(tree_hashes(self.card_root, "SCRIPTS"), self.scripts_before)


@unittest.skipUnless(shutil.which("lua") or shutil.which("lua5.3") or shutil.which("lua5.4"), "lua not installed")
class FlightDeckLuaTests(unittest.TestCase):
    def test_lua_logic_suite(self):
        lua = shutil.which("lua5.3") or shutil.which("lua") or shutil.which("lua5.4")
        r = subprocess.run([lua, "tests/lua/test_cinema.lua"], cwd=REPO, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class ConvertTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.src = self.d / "src.mp3"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=3:sample_rate=44100", "-ac", "2", str(self.src)], check=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_convert(self):
        out = self.d / "out.wav"
        rep = pc.convert_audio(self.src, out)
        self.assertTrue(rep.ok, rep.errors)
        self.assertEqual(rep.warnings, [])

    def test_convert_trims_to_max(self):
        rep = pc.convert_audio(self.src, self.d / "o.wav", max_seconds=1.5)
        self.assertTrue(rep.ok)
        self.assertLessEqual(rep.seconds, 1.5)

    def test_convert_fit_speeds_up(self):
        rep = pc.convert_audio(self.src, self.d / "o.wav", max_seconds=2.0, fit=True)
        self.assertTrue(rep.ok, rep.errors)
        self.assertLessEqual(rep.seconds, 2.0)
        self.assertGreater(rep.seconds, 1.8)

    def test_refuses_overwrite(self):
        out = self.d / "o.wav"
        pc.convert_audio(self.src, out)
        with self.assertRaises(pc.PCError):
            pc.convert_audio(self.src, out)

    def test_import_into_slot(self):
        mine = self.d / "my"
        r = subprocess.run([sys.executable, str(REPO / "pocket_cinema.py"), "import", "turtle", str(self.src),
                            "--sounds-dir", str(mine)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(pc.validate_wav(mine / "turtle.wav").ok)


if __name__ == "__main__":
    unittest.main()
