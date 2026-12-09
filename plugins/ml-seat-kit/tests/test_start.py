"""An ordinary start without a batch file (0.1.8). A shortcut that opens Assistant.cmd was blocked on a PC with Smart
App Control (the copy keeps the downloaded file's internet mark, and the kit never takes that mark away). So every
shortcut the kit makes now opens python.exe with <kit home>\\start.py, a small file the kit writes itself, which runs
scripts/start.py of the kit in use: the same steps as the launcher's ordinary start, and it never installs anything.

StartFlow runs start.py's real functions with a stand-in for subprocess only. Parity runs the .cmd launcher and
start.py on identical kit homes and compares their lines. Shortcuts makes REAL Windows shortcuts in a made-up profile
(the desktop and the Startup folder are temp folders) and reads them back the way remove reads them.
"""
import argparse
import builtins
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import _helpers
from tests.test_kit_place import LAUNCHER, NEED, ROOT, make_tree, make_zip
from tests.test_remove import Base, make_lnk
import seat_common
import seat_remove as r
import seat_setup as s
import start
import tick

WIN = sys.platform == "win32"
ADDRESS = "https://kits.example.com/seat-kit.zip"
PLACEHOLDER = b'set "KIT_SOURCE=PUT-KIT-ZIP-ADDRESS-HERE"'


def kit_folder(folder, version):
    """A kit folder as kit_place leaves it: plugin.json and a seat_setup.py (never run here)."""
    p = pathlib.Path(folder) / "plugins" / "ml-seat-kit"
    (p / ".claude-plugin").mkdir(parents=True)
    (p / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "ml-seat-kit", "version": version}),
                                                      encoding="utf-8")
    (p / "scripts").mkdir()
    (p / "scripts" / "seat_setup.py").write_text("raise SystemExit('never run in this test')\n", encoding="utf-8")


class FakeSubprocess:
    """Stands in for the subprocess module inside start.py: records each call and does what the real program would
    leave behind (curl a file, the zip a new kit folder and kit.txt, setup last-seat.txt and the seat folder)."""
    DEVNULL = subprocess.DEVNULL

    def __init__(self, kh, seats, rc=None):
        self.kh, self.seats, self.rc, self.calls = kh, seats, dict(rc or {}), []

    def call(self, argv, **kw):
        argv = [str(a) for a in argv]
        self.calls.append((argv, kw))
        exe = os.path.basename(argv[0]).lower()
        if exe == "curl.exe":
            if self.rc.get("curl") == "missing":       # no curl.exe at System32: what subprocess.call raises
                raise FileNotFoundError(2, "The system cannot find the file specified")
            if self.rc.get("curl", 0) == 0:
                pathlib.Path(argv[argv.index("-o") + 1]).write_bytes(b"PK a kit zip")
            return self.rc.get("curl", 0)
        if exe.startswith("python") and argv[2].lower().endswith(".zip"):
            if self.rc.get("zip", 0) == 0:
                kit_folder(self.kh / "kits" / "0.1.8", "0.1.8")
                (self.kh / "kit.txt").write_bytes(b"0.1.8\r\n")
                print("done")
            return self.rc.get("zip", 0)
        if exe.startswith("python") and argv[2].endswith("seat_setup.py"):
            if self.rc.get("setup", 0) == 0:
                (self.seats / "Juniper").mkdir(parents=True, exist_ok=True)
                (self.kh / "last-seat.txt").write_text("Juniper|Juniper\n", encoding="ascii")
            return self.rc.get("setup", 0)
        return self.rc.get("claude", 0)


class StartFlow(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.home = self.base / "home"
        self.kh = self.home / "AppData" / "Local" / "seat-kit"
        self.seats = self.home / "Assistant"
        self.claude = self.home / ".local" / "bin" / "claude.exe"
        for d in (self.kh, self.claude.parent, self.home / "AppData" / "Roaming"):
            d.mkdir(parents=True)
        self.claude.write_bytes(b"")
        kit_folder(self.kh / "kits" / "0.1.7", "0.1.7")
        (self.kh / "kit.txt").write_bytes(b"0.1.7\r\n")
        self.keep_launcher(ADDRESS)
        self.env = {"USERPROFILE": str(self.home), "APPDATA": str(self.home / "AppData" / "Roaming"),
                    "LOCALAPPDATA": str(self.home / "AppData" / "Local"), "SystemRoot": ROOT,
                    "PATH": os.path.join(ROOT, "System32")}
        self.fake = FakeSubprocess(self.kh, self.seats)
        self.saved = (start.subprocess, builtins.input)
        start.subprocess = self.fake
        self.paused = []
        builtins.input = lambda prompt="": (self.paused.append(prompt), "")[1]

    def tearDown(self):
        start.subprocess, builtins.input = self.saved
        self.td.cleanup()

    def keep_launcher(self, address):
        """The launcher's own copy in the kit home, as a launcher with this download address leaves it."""
        data = (LAUNCHER / "Assistant.cmd").read_bytes()
        if address:
            data = data.replace(PLACEHOLDER, ('set "KIT_SOURCE=%s"' % address).encode("ascii"))
        (self.kh / "Assistant.cmd").write_bytes(data)

    def run_start(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = start.main(["--kit-home", str(self.kh)] + list(extra), env=self.env)
        return rc, buf.getvalue().splitlines()

    def argvs(self):
        return [a for a, _ in self.fake.calls]

    def setup_argv(self, version):
        return [sys.executable, "-I", str(self.kh / "kits" / version / "plugins" / "ml-seat-kit" / "scripts" /
                                          "seat_setup.py"),
                "--claude", str(self.claude), "--kit-home", str(self.kh), "--seat-home", str(self.seats),
                "--desktop", ""]

    def test_a_start_gets_the_newest_kit_sets_up_and_opens_claude_like_the_launcher(self):
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        (curl, _), (unzip, unzip_kw), (setup, _), (claude, claude_kw) = self.fake.calls
        dl = pathlib.Path(curl[curl.index("-o") + 1])
        err = pathlib.Path(curl[curl.index("--stderr") + 1])
        self.assertEqual((dl.parent, err.parent), (self.kh, self.kh))
        self.assertRegex(dl.name, r"^dl-\d+\.zip$")
        self.assertEqual(err.name, dl.stem + ".txt")
        self.assertEqual(curl, [os.path.join(ROOT, "System32", "curl.exe"), "-fsSL", "--retry", "2", "--retry-delay",
                                "1", "--stderr", str(err), ADDRESS, "-o", str(dl)])
        self.assertEqual(unzip, [sys.executable, "-I", str(dl), "--kit-home", str(self.kh)])
        self.assertEqual(unzip_kw.get("stderr"), subprocess.DEVNULL)               # as the launcher's 2>nul
        self.assertEqual(setup, self.setup_argv("0.1.8"))                           # the kit just put in place
        self.assertEqual(claude, [str(self.claude), "-n", "Juniper", start.FIRST_PROMPT])
        self.assertEqual(claude_kw["cwd"], str(self.seats / "Juniper"))
        env = claude_kw["env"]
        self.assertEqual(env["MCP_TIMEOUT"], "90000")
        self.assertEqual(env["PATH"].split(os.pathsep)[:3],
                         [os.path.dirname(sys.executable), str(self.claude.parent), os.path.join(ROOT, "System32")])
        self.assertFalse(dl.exists() or err.exists())                               # the download is not kept
        for want in ("Step 1 of 6: checking for Claude Code ... found (native install: %s)" % self.claude,
                     "Step 2 of 6: checking for Python ... found",
                     "Step 3 of 6: getting the assistant kit ... done",
                     "Kit in use: 0.1.8 (%s)" % (self.kh / "kits" / "0.1.8"),
                     "Step 6 of 6: opening your assistant, Juniper ..."):
            self.assertIn(want, lines)
        self.assertEqual(self.paused, [])

    def test_the_first_word_setup_asks_the_questions_again(self):
        rc, _ = self.run_start("setup")
        self.assertEqual(rc, 0)
        self.assertEqual(self.argvs()[2], self.setup_argv("0.1.8") + ["--ask"])

    def test_without_a_known_address_it_uses_the_kit_in_place_and_says_so(self):
        for address in (None, "gone"):
            with self.subTest(address=address):
                self.fake.calls = []
                if address is None:
                    self.keep_launcher(None)                                        # the placeholder: no address
                else:
                    os.remove(str(self.kh / "Assistant.cmd"))                       # no copy kept at all
                rc, lines = self.run_start()
                self.assertEqual(rc, 0, lines)
                self.assertEqual(self.argvs()[0], self.setup_argv("0.1.7"))         # no curl, no download
                i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
                self.assertEqual(lines[i + 1:i + 5], [
                    "   No download address for the kit is known here, so no newer kit was looked for.",
                    "   The kit folder is %s" % self.kh,
                    "   Using the kit already on this laptop.",
                    "Kit in use: 0.1.7 (%s)" % (self.kh / "kits" / "0.1.7")])

    def test_the_launchers_test_switch_names_the_kit_source_here_too(self):
        missing = self.base / "not-there.zip"
        self.env["SEAT_KIT_SOURCE"] = str(missing)
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        self.assertIn("   The kit file %s is not there." % missing, lines)
        self.assertIn("   Using the kit already on this laptop.", lines)
        self.assertEqual(self.argvs()[0], self.setup_argv("0.1.7"))

    def test_a_failed_download_uses_the_kit_in_place(self):
        self.fake.rc["curl"] = 22
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        self.assertEqual(len(self.fake.calls), 3)                                   # curl, setup, claude
        self.assertIn("   The download did not work.", lines)
        self.assertEqual(self.argvs()[1], self.setup_argv("0.1.7"))

    def test_a_missing_curl_uses_the_kit_in_place(self):
        """Guardian G4: no curl.exe at all is the same as a download that did not work, never a stop."""
        self.fake.rc["curl"] = "missing"
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        self.assertEqual(len(self.fake.calls), 3)                                   # curl tried, setup, claude
        self.assertIn("   The download did not work.", lines)
        self.assertEqual(self.argvs()[1], self.setup_argv("0.1.7"))
        self.assertEqual(sorted(p.name for p in self.kh.iterdir() if p.name.startswith("dl-")), [])

    def test_claude_missing_stops_with_the_command_prompt_line_and_installs_nothing(self):
        self.claude.unlink()
        rc, lines = self.run_start()
        self.assertEqual(rc, 1, lines)
        self.assertEqual(self.fake.calls, [])                                       # nothing started at all
        self.assertIn("Step 1 of 6: checking for Claude Code ... not found", lines)
        self.assertIn("Stopped at step 1: Claude Code was not found where the kit looks, and a start from the "
                      "shortcut never installs anything.", lines)
        self.assertIn('What to do: open a Command Prompt, type this line and press Enter: "%s"'
                      % (self.kh / "Assistant.cmd"), lines)
        self.assertEqual(len(self.paused), 1)                                       # the window stays open
        os.remove(str(self.kh / "Assistant.cmd"))
        rc, lines = self.run_start()
        self.assertEqual(rc, 1, lines)
        self.assertIn("What to do: open a Command Prompt in the folder that holds the Assistant.cmd you downloaded, "
                      "type Assistant.cmd and press Enter.", lines)

    def test_claude_is_found_where_the_launcher_looks(self):
        self.claude.unlink()
        npm = self.home / "AppData" / "Roaming" / "npm"
        npm.mkdir()
        (npm / "claude.cmd").write_bytes(b"")
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "claude.exe").write_bytes(b"")
        self.env["PATH"] += os.pathsep + str(elsewhere)
        self.assertEqual(start.find_claude(self.env), (str(npm / "claude.cmd"), "npm install"))
        (npm / "claude.cmd").unlink()
        self.assertEqual(start.find_claude(self.env), (str(elsewhere / "claude.exe"), "on PATH"))
        (elsewhere / "claude.exe").unlink()
        self.assertEqual(start.find_claude(self.env), (None, None))

    def test_a_setup_that_stops_ends_the_start(self):
        self.fake.rc["setup"] = 1
        rc, lines = self.run_start()
        self.assertEqual(rc, 1, lines)
        self.assertEqual(len(self.fake.calls), 3)                                   # curl, the zip, setup; no claude
        self.assertEqual(len(self.paused), 1)

    def test_a_pointer_to_a_missing_folder_stops_like_the_launcher(self):
        self.keep_launcher(None)
        (self.kh / "kit.txt").write_bytes(b"0.1.9\r\n")
        rc, lines = self.run_start()
        self.assertEqual(rc, 1, lines)
        self.assertEqual(self.fake.calls, [])
        self.assertIn("Stopped at step 3: kit.txt names a kit folder that is not there.", lines)

    def test_a_dry_open_says_what_it_would_run(self):
        self.env["SEAT_KIT_DRY_OPEN"] = "1"
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        self.assertEqual(len(self.fake.calls), 3)                                   # claude is not started
        self.assertIn('[dry run] would run in "%s": "%s" -n "Juniper" "%s"' % (self.seats / "Juniper", self.claude,
                                                                               start.FIRST_PROMPT), lines)

    def no_fetch_or_place(self):
        """Round 5 (guardian N2): nothing fetched (curl), nothing put in place (the zip or kit_place.py), no download
        file left, and the only programs run are setup and Claude Code."""
        for argv in self.argvs():
            self.assertNotEqual(os.path.basename(argv[0]).lower(), "curl.exe", argv)
            self.assertFalse(any(a.lower().endswith((".zip", "kit_place.py")) for a in argv), argv)
        self.assertEqual(sorted(p.name for p in self.kh.iterdir() if p.name.startswith("dl-")), [])

    def test_a_start_at_sign_in_never_downloads_or_places_a_kit(self):
        """Round 5 (guardian N2): the Startup shortcut passes --no-update. That start uses the kit already in place: no
        download, and no placer runs, whatever the address names (the web, a zip file, a kit folder)."""
        zip_file = self.base / "seat-kit.zip"
        zip_file.write_bytes(b"PK a kit zip")
        folder = self.base / "kit folder"
        (folder / ".claude-plugin").mkdir(parents=True)
        (folder / ".claude-plugin" / "marketplace.json").write_text("{}", encoding="utf-8")
        for source in (None, str(zip_file), str(folder)):
            with self.subTest(source=source):
                self.fake.calls = []
                if source:
                    self.env["SEAT_KIT_SOURCE"] = source
                rc, lines = self.run_start("--no-update")
                self.assertEqual(rc, 0, lines)
                self.no_fetch_or_place()
                self.assertEqual(self.argvs()[0], self.setup_argv("0.1.7"))   # the kit already in place
                self.assertEqual(len(self.fake.calls), 2)                      # setup, then Claude Code
                i = lines.index("Step 3 of 6: getting the assistant kit ... not looked for")
                self.assertEqual(lines[i + 1:i + 3], [
                    "   A start at sign-in never downloads a kit. A start you make yourself looks for a newer one.",
                    "Kit in use: 0.1.7 (%s)" % (self.kh / "kits" / "0.1.7")])
                self.assertEqual((self.kh / "kit.txt").read_bytes(), b"0.1.7\r\n")
        self.assertFalse((self.kh / "kits" / "0.1.8").exists())

    def test_a_start_at_sign_in_with_no_kit_in_place_stops_and_never_downloads(self):
        shutil.rmtree(str(self.kh / "kits"))
        os.remove(str(self.kh / "kit.txt"))
        rc, lines = self.run_start("--no-update")
        self.assertEqual(rc, 1, lines)
        self.assertEqual(self.fake.calls, [])                                       # nothing run at all
        self.assertIn("Stopped at step 3: could not get the assistant kit.", lines)
        self.assertEqual(len(self.paused), 1)
        self.assertFalse((self.kh / "kit.txt").exists())

    def test_a_start_by_hand_still_looks_for_a_newer_kit(self):
        """The desktop shortcut and the Command Prompt line carry no flag: as in 0.1.7, they fetch and place."""
        rc, lines = self.run_start()
        self.assertEqual(rc, 0, lines)
        self.assertEqual(os.path.basename(self.argvs()[0][0]).lower(), "curl.exe")
        self.assertIn("Kit in use: 0.1.8 (%s)" % (self.kh / "kits" / "0.1.8"), lines)


class Stub(unittest.TestCase):
    """<kit home>\\start.py: the file every shortcut runs. It reads kit.txt and runs that kit's start.py."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.kh = _helpers.real(self.td) / "kit home"
        self.kh.mkdir()
        (self.kh / "start.py").write_bytes((_helpers.SCRIPTS / "start_stub.py").read_bytes())

    def tearDown(self):
        self.td.cleanup()

    def run_stub(self, *args):
        return subprocess.run([sys.executable, "-I", str(self.kh / "start.py")] + list(args), capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL, cwd=str(self.kh))

    @_helpers.allow_seconds(120)     # two starts x 60 = 120 s
    def test_it_runs_the_start_of_the_kit_in_kit_txt_with_its_own_folder(self):
        target = self.kh / "kits" / "0.1.8" / "plugins" / "ml-seat-kit" / "scripts" / "start.py"
        target.parent.mkdir(parents=True)
        target.write_text("import sys\nprint('ran', sys.argv[1:])\nraise SystemExit(7)\n", encoding="utf-8")
        (self.kh / "kit.txt").write_bytes(b"0.1.8\r\n")
        res = self.run_stub("setup")
        self.assertEqual(res.returncode, 7, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "ran %r" % (["--kit-home", str(self.kh), "setup"],))
        (self.kh / "kit.txt").write_bytes(b"..\\elsewhere\r\n")                     # never a folder outside kits
        (self.kh / "Assistant.cmd").write_bytes(b"@echo off\r\n")
        res = self.run_stub()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn('What to do: open a Command Prompt, type this line and press Enter: "%s"'
                      % (self.kh / "Assistant.cmd"), res.stdout)

    @_helpers.allow_seconds(120)     # two starts x 60 = 120 s
    def test_with_no_usable_kit_and_no_launcher_copy_it_names_no_missing_file(self):
        """Round 6 (guardian minor 5): with no usable kit in kit.txt, the stub names the kit home's Assistant.cmd only
        when that copy is there. Otherwise it says start.py's own words (command_prompt_todo), as setup does."""
        (self.kh / "kit.txt").write_bytes(b"0.9.9\r\n")                             # names a kit that is not there
        for copy in (True, False):
            with self.subTest(copy=copy):
                if copy:
                    (self.kh / "Assistant.cmd").write_bytes(b"@echo off\r\n")
                elif (self.kh / "Assistant.cmd").exists():
                    (self.kh / "Assistant.cmd").unlink()
                res = self.run_stub()
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn("What to do: %s" % start.command_prompt_todo(str(self.kh)), res.stdout)
                if not copy:
                    self.assertNotIn(str(self.kh / "Assistant.cmd"), res.stdout)
                    self.assertIn("in the folder that holds the Assistant.cmd you downloaded", res.stdout)


@unittest.skipUnless(WIN, "Windows launchers")
class Parity(unittest.TestCase):
    """The .cmd launcher's ordinary start and start.py print the same step lines on the same kit home."""

    def setUp(self):
        if os.environ.get("SEAT_KIT_SHORT_TEMP_RUN") == "1":
            self.skipTest("the launcher runs set their own TEMP; they run once, in the main run")
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.home = self.base / "home"
        self.kh = self.home / "AppData" / "Local" / "seat-kit"
        (self.home / "AppData" / "Roaming").mkdir(parents=True)
        (self.base / "temp").mkdir()
        claude = self.home / ".local" / "bin" / "claude.exe"
        claude.parent.mkdir(parents=True)
        claude.write_bytes(b"")
        self.zip = make_zip(self.base / "seat-kit.zip", NEED)

    def tearDown(self):
        self.td.cleanup()

    def env(self, source):
        return _helpers.profile_env(self.home, self.base / "temp", SEAT_HOME=str(self.base / "seats"),
                                    SEAT_KIT_SOURCE=str(source), SEAT_KIT_DRY_OPEN="1")

    def run_one(self, kind, source, prepare):
        if self.kh.exists():
            shutil.rmtree(str(self.kh))
        self.kh.mkdir(parents=True)
        if prepare:
            prepare()
        (self.kh / "python.txt").write_text(sys.executable + "\n", encoding="ascii")
        if kind == "cmd":
            argv = '"%s" /d /s /c ""%s""' % (os.path.join(ROOT, "System32", "cmd.exe"), LAUNCHER / "Assistant.cmd")
        else:
            argv = [sys.executable, "-I", str(_helpers.SCRIPTS / "start.py"), "--kit-home", str(self.kh)]
        res = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=180,
                             env=self.env(source), stdin=subprocess.DEVNULL, cwd=str(self.base))
        lines = [ln.rstrip() for ln in res.stdout.splitlines() if ln.strip() and not ln.startswith(
            ("Press any key", "Press Enter", "What to do:"))]
        return res.returncode, lines, res.stdout + res.stderr

    @_helpers.allow_seconds(1080)     # 3 cases x 2 starts x 180 = 1080 s
    def test_the_same_lines_as_the_launchers_ordinary_start(self):
        def old_kit():
            make_tree(self.kh / "kits" / "0.1.6", "0.1.6")
            (self.kh / "kit.txt").write_bytes(b"0.1.6\r\n")

        def bad_pointer():
            old_kit()
            (self.kh / "kit.txt").write_bytes(b"0.1.9\r\n")
        missing = self.base / "not-there.zip"
        for name, source, prepare, rc_want in (("a new kit", self.zip, None, 0),
                                               ("no download", missing, old_kit, 0),
                                               ("a bad pointer", missing, bad_pointer, 1)):
            with self.subTest(case=name):
                cmd = self.run_one("cmd", source, prepare)
                py = self.run_one("py", source, prepare)
                self.assertEqual((cmd[0], py[0]), (rc_want, rc_want), cmd[2] + py[2])
                self.assertEqual(cmd[1], py[1], "the launcher and start.py printed different lines:\n%s\n%s"
                                 % (cmd[2], py[2]))


@unittest.skipUnless(WIN, "Windows shortcuts and folders")
class Shortcuts(Base):
    """Real shortcuts in a made-up profile, read back the way remove reads them (seat_remove.read_shortcuts)."""

    def lnks(self, folder):
        found, err = r.read_shortcuts(folder)
        self.assertIsNone(err)
        return {lnk.name: (_helpers.norm(target), args, _helpers.norm(workdir) if workdir else "")
                for lnk, target, _, args, workdir in found}

    def setup_again(self, startup=None):
        a = argparse.Namespace(claude="claude", kit_home=str(self.kh), seat_home=str(self.seats),
                               desktop=str(self.desk), ask=False, no_plugin=True, no_tests=True, startup=startup)
        buf = io.StringIO()
        with redirect_stdout(buf):
            seat, cfg = s.setup_seat(a)
        return seat, cfg, buf.getvalue()

    def new_kind(self, seat):
        return (_helpers.norm(sys.executable), '-I "%s"' % (self.kh / "start.py"), _helpers.norm(seat))

    def signin_kind(self, seat):
        """Round 5 (guardian N2): the Startup shortcut also carries --no-update, so a start at sign-in never downloads
        or places a kit. The desktop shortcut does not (new_kind)."""
        return (_helpers.norm(sys.executable), '-I "%s" --no-update' % (self.kh / "start.py"), _helpers.norm(seat))

    def signin(self, *words, seat):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = s.main(["signin"] + list(words) + ["--seat", str(seat), "--startup", str(self.start)])
        return rc, buf.getvalue().splitlines()

    @_helpers.allow_seconds(180)     # the kit's shortcut 60 + one read x 120 = 180 s
    def test_the_desktop_shortcut_opens_python_with_the_kits_own_start_file(self):
        seat = self.first_install()
        self.assertEqual(self.lnks(self.desk), {"Juniper.lnk": self.new_kind(seat)})
        self.assertEqual((self.kh / "start.py").read_bytes(), (_helpers.SCRIPTS / "start_stub.py").read_bytes())
        cfg = seat_common.load_config(seat)
        self.assertEqual(cfg["shortcut"], str(self.desk / "Juniper.lnk"))
        self.assertEqual(cfg["start_line"], '"%s" -I "%s"' % (sys.executable, self.kh / "start.py"))
        self.assertEqual(cfg["kit_home"], str(self.kh))
        self.assertEqual(cfg["shortcut_fallback"], '"%s"' % (self.kh / "Assistant.cmd"))   # round 3

    def test_no_shortcut_without_a_real_python_exe_and_the_command_prompt_line_is_kept(self):
        self.kit_home()
        store = self.home / "AppData" / "Local" / "Microsoft" / "WindowsApps" / "python.exe"
        store.parent.mkdir(parents=True)
        store.write_bytes(b"")                                              # the Store's alias, as a file
        pythonw = pathlib.Path(sys.executable).with_name("pythonw.exe")
        line = '"%s"' % (self.kh / "Assistant.cmd")
        for saved, why in ((str(store), "a Microsoft Store one"), (str(self.base / "gone" / "python.exe"), "not there"),
                           (str(pythonw), "not python.exe"), ("python.exe", "not there"), (None, "no Python")):
            with self.subTest(saved=saved):
                if saved is None:
                    (self.kh / "python.txt").unlink()
                else:
                    (self.kh / "python.txt").write_text(saved + "\n", encoding="ascii")
                os.environ["SEAT_ANSWERS"] = "Pat|Juniper|Lee Park"
                seat, cfg, out = self.setup_again()
                self.assertEqual(list(self.desk.iterdir()), [])             # no shortcut at all
                self.assertIn("desktop shortcut not made (", out)
                self.assertIn(why, out)
                self.assertIn("   To open your assistant next time, open a Command Prompt, type this line and press "
                              "Enter:", out.splitlines())
                self.assertIn("      %s" % line, out.splitlines())
                self.assertEqual((cfg["shortcut"], cfg["start_line"]), (None, line))
                self.assertIsNone(cfg.get("shortcut_fallback"))    # round 3: no shortcut, so no line for one

    def test_with_no_usable_python_and_no_launcher_copy_no_line_names_a_missing_file(self):
        """Round 5 (guardian N5): start_line checks for <kit home>\\Assistant.cmd, as fallback_line does. Without it,
        setup and "signin on" say start.py's words (command_prompt_todo) and keep no line."""
        self.kit_home()
        (self.kh / "python.txt").unlink()
        self.assertEqual(s.start_line(self.kh, None), '"%s"' % (self.kh / "Assistant.cmd"))     # the copy is there
        os.remove(str(self.kh / "Assistant.cmd"))
        self.assertIsNone(s.start_line(self.kh, None))
        self.assertEqual(s.start_line(self.kh, sys.executable), '"%s" -I "%s"' % (sys.executable, self.kh / "start.py"))
        os.environ["SEAT_ANSWERS"] = "Pat|Juniper|Lee Park"
        seat, cfg, out = self.setup_again()
        lines = out.splitlines()
        self.assertIn("   To open your assistant next time, " + start.command_prompt_todo(str(self.kh)), lines)
        self.assertNotIn(str(self.kh / "Assistant.cmd"), out)
        self.assertEqual((cfg["shortcut"], cfg["start_line"]), (None, None))
        self.assertIsNone(seat_common.load_config(seat)["start_line"])
        rc, lines = self.signin("on", seat=seat)
        self.assertEqual(rc, 1, lines)
        flat = " ".join(lines)
        self.assertIn("so no sign-in shortcut was made. To start your assistant, " +
                      start.command_prompt_todo(str(self.kh)), flat)
        self.assertNotIn(str(self.kh / "Assistant.cmd"), flat)

    @_helpers.allow_seconds(420)     # write 60 + make_lnk 120 + read 120 = 300 s
    def test_with_no_usable_python_the_kits_old_shortcut_stays_and_the_line_is_printed(self):
        """Round 1 (LOW): no usable python.exe and the kit's old (0.1.7) shortcut on the desktop: it is left as it is
        (removing it would leave the person with nothing), and setup prints the Command Prompt line."""
        self.first_install()
        (self.desk / "Juniper.lnk").unlink()
        make_lnk(self.desk / "Juniper.lnk", self.kh / "Assistant.cmd", self.home)   # 0.1.7's shortcut
        old = (self.desk / "Juniper.lnk").read_bytes()
        (self.kh / "python.txt").unlink()
        _, cfg, out = self.setup_again()
        self.assertEqual((self.desk / "Juniper.lnk").read_bytes(), old)
        self.assertIn("any shortcut already on your desktop was left as it is", out)
        self.assertIn("      %s" % ('"%s"' % (self.kh / "Assistant.cmd")), out.splitlines())
        self.assertEqual(cfg["shortcut"], None)

    @_helpers.allow_seconds(420)     # write 60 + two reads x 120 = 300 s
    def test_an_017_seat_is_told_in_one_line_that_rules_were_added_and_keeps_its_own(self):
        """Round 1: the first 0.1.8 start of a 0.1.7 seat adds the kit's new deny rules, says so in ONE line, and
        leaves every rule the person added, allow and deny, as it was."""
        seat = self.first_install()
        p = seat / ".claude" / "settings.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        old = [d for d in s.DENY if d not in s.BOT_DENY and d not in s.SLACK_DENY]
        data["permissions"] = {"allow": ["Bash(git status)"], "deny": ["Bash(rm *)"] + old}
        p.write_text(json.dumps(data), encoding="utf-8")
        _, _, out = self.setup_again()
        said = [ln for ln in out.splitlines() if "safety rules" in ln]
        self.assertEqual(said, [s.RULES_ADDED % len(s.SLACK_DENY + s.BOT_DENY)])
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"]["allow"], ["Bash(git status)"])
        self.assertEqual(data["permissions"]["deny"], ["Bash(rm *)"] + old + s.SLACK_DENY + s.BOT_DENY)
        _, _, out = self.setup_again()
        self.assertNotIn("safety rules", out)

    @_helpers.allow_seconds(1080)    # writes 2 x 60 + make_lnk 3 x 120 + reads 4 x 120 = 960 s
    def test_the_kits_old_shortcut_moves_to_python_and_a_shortcut_of_her_own_is_left(self):
        seat = self.first_install()
        (self.desk / "Juniper.lnk").unlink()
        mine = self.base / "Elsewhere" / "assistant.cmd"
        make_lnk(self.desk / "Juniper.lnk", self.kh / "Assistant.cmd", self.home)   # 0.1.7's shortcut
        make_lnk(self.desk / "Mine.lnk", mine, self.home)
        hers = (self.desk / "Mine.lnk").read_bytes()
        _, cfg, out = self.setup_again()
        self.assertEqual(self.lnks(self.desk)["Juniper.lnk"], self.new_kind(seat))
        self.assertEqual((self.desk / "Mine.lnk").read_bytes(), hers)
        self.assertIn("desktop shortcut %s updated to start with Python" % (self.desk / "Juniper.lnk"), out)
        self.assertEqual(cfg["shortcut"], str(self.desk / "Juniper.lnk"))
        # round 3 (guardian minor 4): at the move, the line to use if the new shortcut ever stops working (Python
        # moved or removed), printed and kept in the seat's own record, where "how do I open you" reads it
        fallback = '"%s"' % (self.kh / "Assistant.cmd")
        lines = out.splitlines()
        self.assertIn(s.SHORTCUT_FALLBACK_SAID, lines)
        self.assertEqual(lines[lines.index(s.SHORTCUT_FALLBACK_SAID) + 1], "      %s" % fallback)
        self.assertIn("open a Command Prompt, type this line and press Enter", s.SHORTCUT_FALLBACK_SAID)
        self.assertEqual(cfg["shortcut_fallback"], fallback)
        self.assertEqual(seat_common.load_config(seat)["shortcut_fallback"], fallback)
        _, cfg, out = self.setup_again()                                     # a later start: not said again
        self.assertNotIn(s.SHORTCUT_FALLBACK_SAID, out.splitlines())
        self.assertEqual(cfg["shortcut_fallback"], fallback)
        (self.desk / "Juniper.lnk").unlink()
        make_lnk(self.desk / "Juniper.lnk", mine, self.home)                # her own, under the assistant's name
        own = (self.desk / "Juniper.lnk").read_bytes()
        _, cfg, out = self.setup_again()
        self.assertEqual((self.desk / "Juniper.lnk").read_bytes(), own)
        self.assertIn("desktop shortcut not made: %s is a shortcut of your own (it opens %s), so it was left as it is"
                      % (self.desk / "Juniper.lnk", mine), out)
        self.assertIsNone(cfg["shortcut"])

    @_helpers.allow_seconds(1560)    # make_kit measured 1500 s of subprocess time limits here (round 6)
    def test_start_at_sign_in_on_and_off_and_remove_takes_it(self):
        seat = self.first_install()
        rc, lines = self.signin("on", seat=seat)
        self.assertEqual(rc, 0, lines)
        self.assertIn("Done: your assistant now starts when you sign in to Windows (the shortcut %s). To stop that, "
                      "say: stop starting at sign-in." % (self.start / "Juniper.lnk"), lines)
        self.assertEqual(self.lnks(self.start), {"Juniper.lnk": self.signin_kind(seat)})  # round 5: --no-update
        self.assertEqual(self.lnks(self.desk), {"Juniper.lnk": self.new_kind(seat)})      # the desktop one: no flag
        self.assertIs(seat_common.load_config(seat)["start_at_signin"], True)
        self.setup_again(startup=str(self.start))                           # a start keeps it while it is on
        self.assertEqual(self.lnks(self.start), {"Juniper.lnk": self.signin_kind(seat)})
        self.assertEqual(self.lnks(self.desk), {"Juniper.lnk": self.new_kind(seat)})
        make_lnk(self.start / "Other.lnk", self.base / "Elsewhere" / "assistant.cmd", self.home)
        other = (self.start / "Other.lnk").read_bytes()
        rc, lines = self.signin("off", seat=seat)
        self.assertEqual(rc, 0, lines)
        self.assertIn("Done: your assistant no longer starts when you sign in to Windows (deleted: %s)."
                      % (self.start / "Juniper.lnk"), lines)
        self.assertEqual(sorted(p.name for p in self.start.iterdir()), ["Other.lnk"])
        self.assertEqual((self.start / "Other.lnk").read_bytes(), other)
        self.assertIs(seat_common.load_config(seat)["start_at_signin"], False)
        rc, lines = self.signin("on", seat=seat)
        self.assertEqual(rc, 0, lines)
        rc, out = self.run_remove()
        self.assertEqual(rc, 0, out)
        self.assertIn("  2. The sign-in shortcut %s: deleted" % (self.start / "Juniper.lnk"), out.splitlines())
        self.assertEqual(sorted(p.name for p in self.start.iterdir()), ["Other.lnk"])

    @_helpers.allow_seconds(840)     # writes 3 x 60 + make_lnk 120 + reads 4 x 120 = 780 s
    def test_a_sign_in_shortcut_deleted_by_hand_is_not_made_again(self):
        """Round 4 (guardian minor 2): a person who deletes the sign-in shortcut by hand means it. The next start does
        not make it again: it turns start at sign-in off and says so in one line. A shortcut of her own in the Startup
        folder is not the kit's, so it does not count. Saying "start at sign-in" again makes it again."""
        seat = self.first_install()
        rc, lines = self.signin("on", seat=seat)
        self.assertEqual(rc, 0, lines)
        (self.start / "Juniper.lnk").unlink()                               # deleted by hand
        make_lnk(self.start / "Other.lnk", self.base / "Elsewhere" / "assistant.cmd", self.home)
        other = (self.start / "Other.lnk").read_bytes()
        _, cfg, out = self.setup_again(startup=str(self.start))
        self.assertEqual(sorted(p.name for p in self.start.iterdir()), ["Other.lnk"])
        self.assertEqual((self.start / "Other.lnk").read_bytes(), other)
        self.assertIs(cfg["start_at_signin"], False)
        self.assertIs(seat_common.load_config(seat)["start_at_signin"], False)
        said = [ln for ln in out.splitlines() if "sign-in" in ln]
        self.assertEqual(said, ["   The sign-in shortcut %s was deleted, so your assistant no longer starts when you "
                                "sign in to Windows. To turn that back on, say: start at sign-in."
                                % (self.start / "Juniper.lnk")])
        rc, lines = self.signin("on", seat=seat)
        self.assertEqual(rc, 0, lines)
        self.assertEqual(self.lnks(self.start)["Juniper.lnk"], self.signin_kind(seat))
        self.assertIs(seat_common.load_config(seat)["start_at_signin"], True)

    @_helpers.allow_seconds(1380)    # make_kit measured 1320 s of subprocess time limits here (round 6)
    def test_an_earlier_sign_in_shortcut_gets_the_flag_at_the_next_start(self):
        """Round 5 (guardian N2): a Startup shortcut made by an earlier 0.1.8 build (python.exe with start.py, no flag)
        is the kit's, so the next start rewrites it with --no-update. 0.1.7 made no Startup shortcut; one opening the
        launcher copy that sits there anyway is the kit's old kind and is rewritten the same way."""
        seat = self.first_install()
        cfg = seat_common.load_config(seat)
        cfg["start_at_signin"] = True
        seat_common.save_config(seat, cfg)
        self.assertIsNone(s._write_lnk(self.start / "Juniper.lnk", sys.executable, '-I "%s"' % (self.kh / "start.py"),
                                       seat))
        self.assertEqual(self.lnks(self.start), {"Juniper.lnk": self.new_kind(seat)})   # no flag yet
        _, _, out = self.setup_again(startup=str(self.start))
        self.assertEqual(self.lnks(self.start), {"Juniper.lnk": self.signin_kind(seat)})
        self.assertEqual(self.lnks(self.desk), {"Juniper.lnk": self.new_kind(seat)})
        self.assertIn("sign-in shortcut %s updated" % (self.start / "Juniper.lnk"), out)
        (self.start / "Juniper.lnk").unlink()
        make_lnk(self.start / "Juniper.lnk", self.kh / "Assistant.cmd", self.home)    # the launcher copy
        self.setup_again(startup=str(self.start))
        self.assertEqual(self.lnks(self.start), {"Juniper.lnk": self.signin_kind(seat)})

    def test_the_flag_is_the_only_extra_a_kit_shortcut_may_carry(self):
        kh = pathlib.Path("C:/kit home")
        py = "C:/Python312/python.exe"
        for args, kind in (('-I "%s"' % (kh / "start.py"), "new"), ('-I "%s" --no-update' % (kh / "start.py"), "new"),
                           ('-I "%s" --other' % (kh / "start.py"), None), ("--no-update", None)):
            with self.subTest(args=args):
                self.assertEqual(s.kit_shortcut_kind(py, args, kh), kind)

    @_helpers.allow_seconds(120)     # the kit's shortcut 60 s; the reads are stand-ins
    def test_a_desktop_that_cannot_be_read_keeps_the_saved_shortcut(self):
        """Round 4 (guardian minor 3): when the read of the desktop's shortcuts fails or times out and <seat name>.lnk
        is still there, setup keeps the saved shortcut values and says only that the shortcut could not be checked:
        no Command Prompt line, since the shortcut is still there."""
        seat = self.first_install()
        saved = seat_common.load_config(seat)
        lnk = (self.desk / "Juniper.lnk").read_bytes()
        real_run = subprocess.run

        def stand_in(how):
            def run(argv, *a, **k):
                if r.SHORTCUT_PS not in argv:
                    return real_run(argv, *a, **k)
                if how == "timeout":
                    raise subprocess.TimeoutExpired(argv, 120)
                return subprocess.CompletedProcess(argv, 1, b"", b"Access is denied.\r\n")
            return run
        for how, why in (("failure", "Access is denied."), ("timeout", "TimeoutExpired")):
            with self.subTest(how=how):
                with mock.patch.object(r.subprocess, "run", stand_in(how)):
                    _, cfg, out = self.setup_again()
                self.assertIn("desktop shortcut could not be checked (the desktop could not be read (%s))" % why, out)
                self.assertNotIn("Command Prompt", out)
                self.assertEqual((cfg["shortcut"], cfg["shortcut_fallback"]),
                                 (saved["shortcut"], saved["shortcut_fallback"]))
                kept = seat_common.load_config(seat)
                self.assertEqual((kept["shortcut"], kept["shortcut_fallback"]),
                                 (str(self.desk / "Juniper.lnk"), '"%s"' % (self.kh / "Assistant.cmd")))
                self.assertEqual((self.desk / "Juniper.lnk").read_bytes(), lnk)

    @_helpers.allow_seconds(420)     # writes 2 x 60 + make_lnk 120 + read 120 = 360 s
    def test_with_no_launcher_copy_in_the_kit_folder_no_fallback_line_is_kept(self):
        """Round 4 (guardian minor 5): the fallback line names <kit home>\\Assistant.cmd only when that copy is there
        (test_the_kits_old_shortcut_moves_to_python... is the case with it). Without it, setup says start.py's words
        (command_prompt_todo: the Assistant.cmd the person downloaded) and keeps no line."""
        seat = self.first_install()
        (self.desk / "Juniper.lnk").unlink()
        make_lnk(self.desk / "Juniper.lnk", self.kh / "Assistant.cmd", self.home)   # 0.1.7's shortcut
        os.remove(str(self.kh / "Assistant.cmd"))                           # no launcher copy in the kit folder
        _, cfg, out = self.setup_again()
        self.assertIn("desktop shortcut %s updated to start with Python" % (self.desk / "Juniper.lnk"), out)
        lines = out.splitlines()
        self.assertIn("   If this shortcut ever stops working (for example, Python was moved or removed), open a "
                      "Command Prompt in the folder that holds the Assistant.cmd you downloaded, type Assistant.cmd "
                      "and press Enter.", lines)
        self.assertNotIn(str(self.kh / "Assistant.cmd"), out)
        self.assertNotIn(s.SHORTCUT_FALLBACK_SAID, lines)
        self.assertEqual(cfg["shortcut"], str(self.desk / "Juniper.lnk"))
        self.assertIsNone(cfg["shortcut_fallback"])
        self.assertIsNone(seat_common.load_config(seat)["shortcut_fallback"])
        self.assertIn("open a Command Prompt in the folder that holds the Assistant.cmd you downloaded",
                      start.command_prompt_todo(str(self.kh)))              # the words are start.py's own

    @_helpers.allow_seconds(660)     # 60 + make_lnk 120 + remove reads 4 x 120 = 660 s
    def test_remove_knows_the_old_and_the_new_shortcut_by_target(self):
        self.first_install()
        make_lnk(self.desk / "Old.lnk", self.kh / "Assistant.cmd", self.home)
        rc, out = self.run_remove("--check")
        self.assertEqual(rc, 0, out)
        lines = out.splitlines()
        self.assertIn("  2. The desktop shortcut %s (it opens %s)" % (self.desk / "Old.lnk", self.kh / "Assistant.cmd"),
                      lines)
        want = ('  2. The desktop shortcut %s (it opens %s -I "%s")' % (self.desk / "Juniper.lnk", sys.executable,
                                                                       self.kh / "start.py")).lower()
        self.assertIn(want, [ln.lower() for ln in lines])                   # Windows may give python.exe's case
        rc, out = self.run_remove()
        self.assertEqual(rc, 0, out)
        self.assertEqual(list(self.desk.iterdir()), [])


class Words(unittest.TestCase):
    """Round 3: what the person reads about the shortcut says what the kit does, and where the fallback line is."""

    def test_no_claim_that_the_kit_never_routes_around_a_windows_control(self):
        """Guardian minor 6: the shortcut exists so a start Smart App Control blocked goes through python.exe, so no
        word may say the kit never routes around the mark. It says what the kit does instead."""
        readme = " ".join((_helpers.KIT / "README.md").read_text(encoding="utf-8").split())
        for f in (_helpers.KIT / "README.md", _helpers.KIT / "docs" / "SLACK_BOT.md",
                  _helpers.SCRIPTS / "seat_setup.py", _helpers.KIT / "skills" / "seat-start" / "SKILL.md"):
            flat = " ".join(f.read_text(encoding="utf-8").split())
            self.assertNotRegex(flat, r"(?i)routes? around (that|the) mark", f.name)
        for said in ("starts the installed, signed Python", "removes no internet mark",
                     "changes no Windows security setting", "asks the person to change none",
                     "Smart App Control's verdict on the downloaded launcher itself is unchanged"):
            self.assertIn(said, readme)

    def test_how_to_open_me_names_the_shortcut_fallback(self):
        skill = (_helpers.KIT / "skills" / "seat-start" / "SKILL.md").read_text(encoding="utf-8")
        sec = skill.split("## How to open me next time", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`shortcut_fallback`", sec)
        self.assertIn("`shortcut_fallback`", (_helpers.KIT / "README.md").read_text(encoding="utf-8"))

    def test_how_to_open_me_covers_no_line_at_all(self):
        """Round 5 (guardian N5): with no shortcut and no launcher copy, start_line is empty too; the skill says start.py's
        words then, never an empty line."""
        skill = (_helpers.KIT / "skills" / "seat-start" / "SKILL.md").read_text(encoding="utf-8")
        flat = " ".join(skill.split("## How to open me next time", 1)[1].split("\n## ", 1)[0].split())
        self.assertIn("If `shortcut` and `start_line` are both empty", flat)
        self.assertIn("open a Command Prompt in the folder that holds the Assistant.cmd you downloaded, type "
                      "Assistant.cmd and press Enter.", flat)


class SecondLoop(unittest.TestCase):
    """A start at sign-in and a start by hand open two windows on the same seat folder (the two shortcuts are the
    same but for the sign-in one's --no-update). The loop check still refuses the second loop: tick.py check says HELD in the later window."""

    def test_the_window_opened_by_hand_is_told_the_loop_is_held(self):
        td, seat = _helpers.make_seat(name="Juniper")
        self.addCleanup(td.cleanup)
        me, t0 = os.getpid(), time.time() - 600
        procs = {1000: (1, "claude.exe", 'claude -n Juniper "Start my assistant"', t0),           # at sign-in
                 1001: (1000, "python.exe", 'python -I "C:\\kit\\tick.py" sleep', t0 + 30),        # its loop
                 2000: (1, "claude.exe", 'claude -n Juniper "Start my assistant"', t0 + 300),      # by hand
                 me: (2000, "python.exe", 'python -I "C:\\kit\\tick.py" check', t0 + 330)}
        saved = (tick._processes, tick._seats)
        tick._processes = lambda: procs
        tick._seats = lambda: {1000: "Juniper", 2000: "Juniper"}
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                tick.check()
        finally:
            tick._processes, tick._seats = saved
        self.assertTrue(buf.getvalue().startswith("HELD: the check loop is already running in session 'Juniper' "
                                                  "(pid 1000)"), buf.getvalue())


if __name__ == "__main__":
    unittest.main()
