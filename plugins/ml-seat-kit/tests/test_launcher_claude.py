"""Step 1 of both launchers: which claude they pick. Runs only the lookup (cut out of each launcher) against empty fake
files in a temp profile, under a PATH of System32 plus one fake folder. Nothing is installed, downloaded or started.

StepSix (0.1.9 push 2): the .cmd's step 6 and its stop, cut out of the launcher, with a stand-in claude.cmd that only
exits with a code. Before, the window closed after Claude Code ended whatever its code; now an error code stops with a
plain line and waits for a key, so the launcher never closes on an error with nothing said.
0.1.9 push 3: the codes Claude Code gives for a normal close (measured on Windows with Claude Code 2.1.348: 0 for /exit,
Ctrl+C twice and Ctrl+D twice, 129 for closing its window) end quietly, as before push 2; any other code still stops."""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

from tests import _helpers

LAUNCHER = _helpers.KIT / "launcher"
ROOT = os.environ.get("SystemRoot", r"C:\Windows")
# 0.1.9 push 3: Claude Code 2.1.348's exit codes for a normal close, measured on Windows 11: 0 (/exit, Ctrl+C twice,
# Ctrl+D twice) and 129 (its window closed with the X button).
NORMAL_END = ("0", "129")


def cmd_lookup():
    text = (LAUNCHER / "Assistant.cmd").read_text(encoding="utf-8")
    return re.search(r"^:findclaude\r?\n.*?(?=^:findpy)", text, re.S | re.M).group(0)


def ps1_lookup():
    text = (LAUNCHER / "Assistant.ps1").read_text(encoding="utf-8")
    return re.search(r"^function Find-Claude \{\r?\n.*?^\}\r?\n", text, re.S | re.M).group(0)


@unittest.skipUnless(sys.platform == "win32", "Windows launchers")
class ClaudeLookup(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.home = self.base / "home"
        self.appdata = self.home / "AppData" / "Roaming"
        self.onpath = self.base / "elsewhere"
        for d in (self.home, self.appdata, self.onpath):
            d.mkdir(parents=True)

    def tearDown(self):
        self.td.cleanup()

    def touch(self, p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
        return str(p)

    def env(self):
        keep = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
                                                                       "TEMP", "TMP", "PSMODULEPATH")}
        keep.update(USERPROFILE=str(self.home), APPDATA=str(self.appdata), HOME=str(self.home),
                    LOCALAPPDATA=str(self.home / "AppData" / "Local"),   # never the person's own (0.1.6)
                    PATH=os.pathsep.join([os.path.join(ROOT, "System32"), ROOT,
                                          os.path.join(ROOT, r"System32\WindowsPowerShell\v1.0"), str(self.onpath)]))
        return keep

    def run_cmd(self):
        bat = self.base / "probe.cmd"
        bat.write_text("@echo off\r\nsetlocal\r\nset \"NATIVE=%USERPROFILE%\\.local\\bin\\claude.exe\"\r\n"
                       "set \"CLAUDE=%NATIVE%\"\r\ncall :findclaude\r\necho(%CFROM%^|%CLAUDE%\r\nexit /b 0\r\n"
                       + cmd_lookup().replace("\r\n", "\n").replace("\n", "\r\n"), encoding="utf-8")
        r = subprocess.run([os.path.join(ROOT, "System32", "cmd.exe"), "/d", "/c", str(bat)], capture_output=True,
                           text=True, timeout=60, env=self.env(), stdin=subprocess.DEVNULL)
        return r.stdout.strip()

    def run_ps1(self):
        ps = self.base / "probe.ps1"
        ps.write_text("$Native = Join-Path $env:USERPROFILE '.local\\bin\\claude.exe'\n" + ps1_lookup()
                      + "$r = Find-Claude\nif ($r) { Write-Output \"$($r[1])|$($r[0])\" } else { Write-Output '|' }\n",
                      encoding="utf-8")
        r = subprocess.run([os.path.join(ROOT, r"System32\WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile",
                            "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps)], capture_output=True,
                           text=True, timeout=120, env=self.env(), stdin=subprocess.DEVNULL)
        return r.stdout.strip()

    def run_start(self):
        """start.py's lookup (0.1.8, the start from the shortcut), in this process, on the same environment."""
        import start
        found, where = start.find_claude(self.env())
        return "%s|%s" % (where or "", found or "")

    def both(self):
        return self.run_cmd(), self.run_ps1(), self.run_start()

    def assertFound(self, out, label, path):
        """'label|path', the path compared after normalizing both sides: `where` and Get-Command give the long
        spelling, an existence check gives the spelling it was handed."""
        got_label, _, got_path = out.partition("|")
        self.assertEqual(got_label, label, out)
        self.assertEqual(_helpers.norm(got_path), _helpers.norm(path), out)

    def test_native_spot_wins(self):
        native = self.touch(self.home / ".local" / "bin" / "claude.exe")
        self.touch(self.appdata / "npm" / "claude.cmd")
        self.touch(self.onpath / "claude.exe")
        for out in self.both():
            self.assertFound(out, "native install", native)

    def test_npm_shim_before_path(self):
        shim = self.touch(self.appdata / "npm" / "claude.cmd")
        self.touch(self.onpath / "claude.exe")
        for out in self.both():
            self.assertFound(out, "npm install", shim)

    def test_path_lookup_last(self):
        exe = self.touch(self.onpath / "claude.exe")
        self.touch(self.onpath / "claude")              # npm's extensionless shell shim is never picked
        for out in self.both():
            self.assertFound(out, "on PATH", exe)

    def test_none_found(self):
        cmd_out, ps_out, start_out = self.both()
        self.assertEqual(start_out, "|")
        self.assertTrue(cmd_out.startswith("|") and cmd_out.endswith(r"\.local\bin\claude.exe"), cmd_out)
        self.assertEqual(ps_out, "|")


def cmd_step_six():
    """The launcher's own lines from step 6's echo to the exit after Claude Code, and its :stop block."""
    text = (LAUNCHER / "Assistant.cmd").read_text(encoding="utf-8").replace("\r\n", "\n")
    six = re.search(r"^echo Step 6 of 6:.*?^exit /b 0\n", text, re.S | re.M).group(0)
    stop = re.search(r"^:stop\n.*\Z", text, re.S | re.M).group(0)
    return six, stop


class StepSixText(unittest.TestCase):
    """Read, not run, so it holds on every PC."""

    def test_claude_codes_exit_code_is_read_right_after_it_ends(self):
        six, _ = cmd_step_six()
        lines = six.splitlines()
        i = [n for n, ln in enumerate(lines) if ln.startswith('call "%CLAUDE%"')]
        self.assertEqual(len(i), 1, six)
        self.assertEqual(lines[i[0] + 1], 'set "RC6=%errorlevel%"')
        self.assertEqual(lines[i[0] + 2],
                         'set "NORMAL=" & for %%c in (%NORMAL_END%) do if "%RC6%"=="%%c" set "NORMAL=1"')
        self.assertTrue(lines[i[0] + 3].startswith('if not defined NORMAL set "N=6" & '), lines[i[0] + 3])
        self.assertTrue(lines[i[0] + 3].endswith("& goto stop"), lines[i[0] + 3])
        self.assertEqual(lines[-1], "exit /b 0")

    def test_the_normal_close_codes_are_kept_in_one_place_with_what_each_was_measured_for(self):
        """0.1.9 push 3: one list, inside step 6, its comment naming the Claude Code version and each code's close."""
        text = (LAUNCHER / "Assistant.cmd").read_text(encoding="utf-8").replace("\r\n", "\n")
        sets = [ln for ln in text.split("\n") if "NORMAL_END=" in ln]
        self.assertEqual(sets, ['set "NORMAL_END=%s"' % " ".join(NORMAL_END)], sets)
        six, _ = cmd_step_six()
        self.assertIn(sets[0], six)
        lines = six.split("\n")
        k = lines.index(sets[0])
        comment = " ".join(ln for ln in lines[:k] if ln.startswith("rem "))
        for word in ("2.1.348", "/exit", "Ctrl+C", "window", " 0 ", " 129 "):
            self.assertIn(word, comment)


@unittest.skipUnless(sys.platform == "win32", "Windows launchers")
class StepSix(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.seat = self.base / "seat"
        self.seat.mkdir(parents=True)

    def tearDown(self):
        self.td.cleanup()

    def run_six(self, code):
        claude = self.base / "claude.cmd"
        ran = self.base / ("ran-%d.txt" % code)                    # one per code: subtests share the folder
        claude.write_bytes(("@echo off\r\necho claude ran> \"%s\"\r\nexit /b %d\r\n" % (ran, code)).encode("utf-8"))
        six, stop = cmd_step_six()
        bat = self.base / "probe.cmd"
        bat.write_bytes(("@echo off\nsetlocal EnableExtensions\nset \"CLAUDE=%s\"\nset \"SEAT_NAME=Juniper\"\n"
                         "set \"SEAT_DIR=%s\"\n" % (claude, self.seat) + six + stop)
                        .replace("\n", "\r\n").encode("utf-8"))
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
                                                                     "TEMP", "TMP", "PATH")}
        r = subprocess.run([os.path.join(ROOT, "System32", "cmd.exe"), "/d", "/c", str(bat)], capture_output=True,
                           text=True, timeout=60, env=env, stdin=subprocess.DEVNULL)
        self.assertTrue(ran.exists(), r.stdout + r.stderr)                         # the stand-in really ran
        return r.returncode, [ln.rstrip() for ln in r.stdout.splitlines()]

    def test_a_normal_end_closes_as_before(self):
        """0 and every code measured for a normal close: no stop line, no wait for a key."""
        for code in NORMAL_END:
            with self.subTest(code=code):
                rc, lines = self.run_six(int(code))
                self.assertEqual(rc, 0, lines)
                self.assertEqual(lines, ["Step 6 of 6: opening your assistant, Juniper ..."])

    def test_an_error_code_stops_with_a_plain_line_and_waits(self):
        for code in (7, 1):     # 1: also what declining the folder-trust question gives (measured, 2.1.348)
            with self.subTest(code=code):
                rc, lines = self.run_six(code)
                self.assertEqual(rc, 1, lines)
                self.assertIn("Stopped at step 6: Claude Code ended with code %d, so your assistant is not open."
                              % code, lines)
                what = [ln for ln in lines if ln.startswith("What to do: ")]
                self.assertEqual(len(what), 1, lines)
                self.assertIn("If you closed it yourself, this is expected", what[0])
                self.assertIn("send this window to whoever set up your assistant", what[0])
                after = [ln for ln in lines[lines.index(what[0]) + 1:] if ln.strip()]
                self.assertEqual(len(after), 1, lines)   # pause's own prompt, in the PC's language: the window stays


if __name__ == "__main__":
    unittest.main()
