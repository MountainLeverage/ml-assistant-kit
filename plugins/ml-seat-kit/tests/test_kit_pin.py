"""The kit zip is checked against a pinned sha256 before it runs (0.1.9).

Each launcher carries the sha256 of the kit zip it was released with (KIT_SHA256 in the .cmd, $KitSha256 in the
.ps1, stamped by tools/make_kit.py on the two launchers handed out beside the zip). A launcher that downloads a kit
over https hashes the download and runs it only when it matches. A mismatch deletes the download and runs nothing;
a launcher with no pin downloads nothing; a plain http address is refused. A normal start then goes on with the kit
already on the PC, exactly as it does after a download that did not work.

The launchers run here, end to end, in a made-up profile. Nothing is downloaded: each test writes a copy of the
launcher in its own temp folder whose two kit-zip curl lines start a small Python stand-in (curl_stub.py) instead of
Windows' curl.exe. The stand-in records its arguments and copies a zip the test made to where curl would have
written the download. The hash itself is taken by the launcher's real tool (certutil in the .cmd, Get-FileHash in the
.ps1).
"""
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest import mock

from tests import _helpers
from tests.test_kit_place import LAUNCHER, NEED, ROOT, kit_files, make_tree, newer_than

sys.path.insert(0, str(_helpers.KIT / "tools"))
import make_kit  # noqa: E402

WIN = sys.platform == "win32"
ADDRESS = "https://kits.example.com/seat-kit.zip"
PLAIN = "http://kits.example.com/seat-kit.zip"
NO_PIN = ("   This launcher carries no kit hash, so no newer kit was looked for. Run a newer Assistant.cmd to "
          "update.")
NO_HTTP = ("   This launcher downloads a kit only over https, and its address starts with http://, so nothing was "
           "downloaded.")
MISMATCH = ("   The kit at the download address is not the one this launcher was made for (expected %s, found %s). It "
            "may be a newer kit, or it may have been changed. It was not used, and the download was removed. Ask "
            "whoever gave you the kit.")   # 0.1.9 push 2: a routine release at the old address must not read as tampering
NOT_MADE_FOR = "is not the one this launcher was made for"
NO_PIN_STEP = "Step 3 of 6: getting the assistant kit ... using the kit already on this laptop"   # 0.1.9 push 3
NO_PIN_NOTE = ("   This launcher carries no kit hash, so it does not look for a newer kit; a newer Assistant.cmd from "
               "whoever set up your assistant does.")
SHA_LINE = 'set "KIT_SHA256=%s"'
SHA_MARK = "PUT-KIT-" + "SHA256-HERE"
CURL_STUB = r'''import json, os, shutil, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "curl-calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
a = sys.argv[1:]
serve = os.path.join(here, "serve.zip")
if not os.path.isfile(serve):
    sys.exit(22)
shutil.copyfile(serve, a[a.index("-o") + 1])
'''
REMOVE_MAIN = b'''import os, sys
with open(os.path.join(os.environ["TEMP"], "remove-ran.txt"), "a", encoding="utf-8") as f:
    f.write(" ".join(sys.argv[1:2]) + "\\n")
'''


def sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def with_stub_curl(data, kind, stub):
    """The launcher's text with its kit-zip curl lines (and only those) starting the stand-in instead of curl.exe."""
    text = data.decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines, n = text.split(nl), 0
    for i, ln in enumerate(lines):
        if kind == "cmd" and '"%KIT_SOURCE%"' in ln and '"%SYS%\\curl.exe"' in ln:
            lines[i] = ln.replace('"%SYS%\\curl.exe"', '"%%PY%%" -I "%s"' % stub)
            n += 1
        elif kind == "ps1" and "$KitSource -o" in ln and "& $Curl " in ln:
            lines[i] = ln.replace("& $Curl ", "& $Py -I '%s' " % stub)
            n += 1
    if n != 2:
        raise AssertionError("expected two kit-zip curl lines in Assistant.%s, found %d" % (kind, n))
    return nl.join(lines).encode("utf-8")


def stamped(kind, source, pin):
    """The launcher as make_kit hands it out: the address, and the pin when there is one (the copies inside the zip
    get the address only)."""
    data = (LAUNCHER / ("Assistant." + kind)).read_bytes()
    return make_kit.stamp_release(data, source, pin) if pin else make_kit.stamp(data, source)


@unittest.skipUnless(WIN, "Windows launchers")
class PinnedLaunchers(unittest.TestCase):
    """Both launchers, end to end, against a stand-in curl. Every printed line of the two must be the same."""

    def setUp(self):
        if os.environ.get("SEAT_KIT_SHORT_TEMP_RUN") == "1":
            self.skipTest("the launcher runs set their own TEMP; they run once, in the main run")
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.home = self.base / "home"
        self.kh = self.home / "AppData" / "Local" / "seat-kit"
        self.stub = self.base / "stub"
        self.dl = self.base / "Downloads"
        self.temp = self.base / "temp"
        for d in (self.kh, self.home / "AppData" / "Roaming", self.stub, self.dl, self.temp):
            d.mkdir(parents=True)
        claude = self.home / ".local" / "bin" / "claude.exe"   # an empty stand-in: found, never run
        claude.parent.mkdir(parents=True)
        claude.write_bytes(b"")
        (self.stub / "curl_stub.py").write_text(CURL_STUB, encoding="utf-8")
        files = kit_files(NEED)
        files["Assistant.cmd"] = stamped("cmd", ADDRESS, None)    # the copy inside the zip: no pin
        self.serve(files)

    def tearDown(self):
        self.td.cleanup()

    def serve(self, files):
        """What the stand-in curl hands out; returns its sha256."""
        with zipfile.ZipFile(str(self.stub / "serve.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in sorted(files.items()):
                z.writestr(name, data)
        self.pin = sha256(self.stub / "serve.zip")
        return self.pin

    def env(self, extra=None):
        keep = {k: v for k, v in os.environ.items() if k.upper() in ("COMSPEC", "PATHEXT", "PSMODULEPATH")}
        keep.update(SystemRoot=ROOT, windir=ROOT, USERPROFILE=str(self.home),
                    LOCALAPPDATA=str(self.home / "AppData" / "Local"), APPDATA=str(self.home / "AppData" / "Roaming"),
                    TEMP=str(self.temp), TMP=str(self.temp), SEAT_HOME=str(self.base / "seats"),
                    SEAT_KIT_DRY_OPEN="1",
                    PATH=os.pathsep.join([os.path.join(ROOT, "System32"),
                                          os.path.join(ROOT, r"System32\WindowsPowerShell\v1.0")]))
        keep.update(extra or {})
        return keep

    def launch(self, kind, *args, source=ADDRESS, pin=None, extra=None):
        """Run a stamped copy of the launcher from the made-up Downloads folder. (exit code, lines, raw output)."""
        (self.kh / "python.txt").write_text(sys.executable + "\n", encoding="ascii")
        path = self.dl / ("Assistant." + kind)
        path.write_bytes(with_stub_curl(stamped(kind, source, pin), kind, self.stub / "curl_stub.py"))
        if kind == "cmd":
            argv = '"%s" /d /s /c ""%s" %s"' % (os.path.join(ROOT, "System32", "cmd.exe"), path,
                                                " ".join('"%s"' % a for a in args))
        else:
            argv = [os.path.join(ROOT, r"System32\WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile",
                    "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(path)] + list(args)
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=180, env=self.env(extra),
                           stdin=subprocess.DEVNULL, cwd=str(self.base))
        lines = [ln.rstrip() for ln in r.stdout.splitlines() if ln.strip() and not ln.startswith("Press any key")]
        return r.returncode, lines, r.stdout + r.stderr

    def both(self, *args, prepare=None, **kw):
        """The .cmd and the .ps1 on identical kit homes. {kind: (rc, lines, raw, stub runs, curl calls, kit-home copy
        or None, dl files left)} after checking that the two printed the same lines."""
        out = {}
        for kind in ("cmd", "ps1"):
            for d in (self.kh, self.temp):
                if d.exists():
                    shutil.rmtree(str(d))
                d.mkdir(parents=True)
            calls = self.stub / "curl-calls.jsonl"
            if calls.exists():
                calls.unlink()
            if prepare:
                prepare()
            rc, lines, raw = self.launch(kind, *args, **kw)
            ran = self.kh / "stub-ran.txt"
            copy = self.kh / "Assistant.cmd"
            out[kind] = (rc, lines, raw,
                         ran.read_text(encoding="utf-8").split("\n")[:-1] if ran.exists() else [],
                         [json.loads(x) for x in calls.read_text(encoding="utf-8").splitlines()] if calls.exists()
                         else [],
                         copy.read_bytes() if copy.exists() else None,
                         sorted(p.name for p in list(self.kh.iterdir()) + list(self.temp.iterdir())
                                if p.name.lower().endswith(".zip")))
        self.assertEqual(out["cmd"][1], out["ps1"][1], "the two launchers printed different lines:\n%s\n%s"
                         % (out["cmd"][2], out["ps1"][2]))
        return out

    def installed(self, version="0.1.3"):
        """A kit already on the PC, put in place by an earlier start, with its own unpinned launcher copy inside."""
        make_tree(self.kh / "kits" / version, version)
        (self.kh / "kits" / version / "Assistant.cmd").write_bytes(stamped("cmd", ADDRESS, None))
        (self.kh / "kits" / version / ".kit-ready").write_text("x\n", encoding="ascii")
        (self.kh / "kit.txt").write_bytes(version.encode("ascii") + b"\r\n")

    def assertProto(self, calls):
        for argv in calls:
            i = argv.index("--proto")
            self.assertEqual(argv[i:i + 4], ["--proto", "=https", "--proto-redir", "=https"], argv)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_a_kit_that_matches_the_pin_runs_and_the_kit_home_copy_keeps_the_pin(self):
        pin = self.pin.upper()                       # the hash is compared in any letter case
        out = self.both(prepare=self.installed, pin=pin)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertEqual((rc, ran), (0, ["%s start" % NEED]), raw)
            self.assertIn("Step 3 of 6: getting the assistant kit ... done", lines)
            self.assertIn("Kit in use: %s (%s)" % (NEED, self.kh / "kits" / NEED), lines)
            self.assertEqual(len(calls), 1, raw)
            self.assertEqual(calls[0][-3:], [ADDRESS, "-o", calls[0][-1]])
            self.assertProto(calls)
            self.assertEqual(left, [], raw)                                       # the download is not kept
            self.assertIsNotNone(copy, raw)
            self.assertIn((SHA_LINE % pin).encode("ascii"), copy, kind)          # point 4: the copy keeps the pin
            self.assertIn(('set "KIT_SOURCE=%s"' % ADDRESS).encode("ascii"), copy, kind)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_a_kit_that_does_not_match_is_deleted_and_the_installed_kit_starts(self):
        wrong = "0123456789ab" + "0" * 52
        out = self.both(prepare=self.installed, pin=wrong)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertEqual((rc, ran), (0, ["0.1.3 start"]), raw)               # the downloaded kit never ran
            self.assertEqual(len(calls), 1, raw)
            self.assertEqual(left, [], raw)                                       # the download is gone
            i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
            self.assertEqual(lines[i + 1], MISMATCH % ("0123456789ab", self.pin[:12]))
            self.assertEqual(len([ln for ln in lines if NOT_MADE_FOR in ln]), 1, lines)
            self.assertIn("   Using the kit already on this laptop.", lines)
            self.assertFalse((self.kh / "kits" / NEED).exists())
            if kind == "ps1":   # the copy from the installed kit stays unpinned: nothing was verified
                self.assertEqual(copy, (self.kh / "kits" / "0.1.3" / "Assistant.cmd").read_bytes())
                self.assertIn((SHA_LINE % SHA_MARK).encode("ascii"), copy)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_a_launcher_with_no_pin_downloads_nothing_and_the_installed_kit_starts(self):
        out = self.both(prepare=self.installed, pin=None)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertEqual((rc, ran), (0, ["0.1.3 start"]), raw)
            self.assertEqual(calls, [], raw)                                      # no download was attempted
            # 0.1.9 push 3: an ordinary start with no pin is routine, so step 3 ends neutrally, as start.py's does
            i = lines.index(NO_PIN_STEP)
            self.assertEqual(lines[i + 1:i + 3], [NO_PIN_NOTE, "Kit in use: 0.1.3 (%s)" % (self.kh / "kits" / "0.1.3")])
            self.assertNotIn(NO_PIN, lines)
            self.assertFalse([ln for ln in lines if "not done" in ln], lines)
            if kind == "ps1":
                self.assertIn((SHA_LINE % SHA_MARK).encode("ascii"), copy)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_self_test_with_no_pin_still_says_not_done_and_stops(self):
        """The neutral step 3 is only for an ordinary start: self test never uses the kit already on the PC, so with
        no pin it still says not done, why, and stops."""
        out = self.both("selftest", prepare=self.installed, pin=None)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertNotEqual(rc, 0, raw)
            self.assertEqual((ran, calls), ([], []), raw)
            i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
            self.assertEqual(lines[i + 1], NO_PIN)
            self.assertNotIn(NO_PIN_STEP, lines)
            self.assertIn("Stopped at step 3: could not get kit %s, and the kit already on this PC (0.1.3) is never "
                          "used for selftest, so nothing was run." % NEED, lines)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_a_plain_http_address_is_refused(self):
        out = self.both(prepare=self.installed, source=PLAIN, pin=self.pin)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertEqual((rc, ran, calls), (0, ["0.1.3 start"], []), raw)
            i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
            self.assertEqual(lines[i + 1], NO_HTTP)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_self_test_never_runs_a_kit_that_does_not_match(self):
        out = self.both("selftest", prepare=self.installed, pin="f" * 64)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertNotEqual(rc, 0, raw)
            self.assertEqual((ran, left), ([], []), raw)
            self.assertIn(MISMATCH % ("f" * 12, self.pin[:12]), lines)
            self.assertIn("Stopped at step 3: could not get kit %s, and the kit already on this PC (0.1.3) is never "
                          "used for selftest, so nothing was run." % NEED, lines)

    @_helpers.allow_seconds(1080)    # 3 cases x 2 launchers x 180 = 1080 s
    def test_remove_checks_the_pin_the_same_way(self):
        self.serve({"__main__.py": REMOVE_MAIN,
                    "plugins/ml-seat-kit/.claude-plugin/plugin.json": json.dumps({"version": NEED}).encode("utf-8")})
        stopped = ("Stopped at step 3: could not get kit %s, which remove needs, and there is no kit on this PC, so "
                   "nothing was changed." % NEED)
        for name, pin in (("matches", self.pin), ("does not match", "a" * 64), ("no pin", None)):
            with self.subTest(name):
                out = self.both("remove", "--check", pin=pin)
                for kind in ("cmd", "ps1"):
                    rc, lines, raw, ran, calls, copy, left = out[kind]
                    marker = self.temp / "remove-ran.txt"
                    self.assertEqual(left, [], raw)                               # no download is kept
                    if name == "matches":
                        self.assertEqual(rc, 0, raw)
                        self.assertIn("Kit in use: %s (fetched from %s, not put in place)" % (NEED, ADDRESS), lines)
                        self.assertEqual(marker.read_text(encoding="utf-8"), "remove\n")   # the checked zip ran
                        self.assertEqual(len(calls), 1, raw)
                        self.assertProto(calls)
                        continue
                    self.assertEqual(rc, 1, raw)
                    self.assertIn(stopped, lines)
                    self.assertFalse(marker.exists(), raw)                        # nothing from the download ran
                    if name == "no pin":
                        self.assertEqual(calls, [], raw)
                        self.assertIn(NO_PIN, lines)
                    else:
                        self.assertEqual(len(calls), 1, raw)
                        self.assertIn(MISMATCH % ("a" * 12, self.pin[:12]), lines)

    @_helpers.allow_seconds(360)     # 2 launches x 180 = 360 s
    def test_the_ps1_copy_is_never_pinned_from_a_kit_it_did_not_verify(self):
        """Point 4: the hash written into the kit-home copy is only the .ps1's own pin, after the kit it just got
        matched it. A kit named by a local file is never hashed, so its copy stays unpinned, pin or not."""
        local = self.base / "seat-kit.zip"
        shutil.copyfile(str(self.stub / "serve.zip"), str(local))
        for pin in (self.pin, None):
            with self.subTest(pin=bool(pin)):
                shutil.rmtree(str(self.kh))
                self.kh.mkdir()
                rc, lines, raw = self.launch("ps1", pin=pin, extra={"SEAT_KIT_SOURCE": str(local)})
                self.assertEqual(rc, 0, raw)
                self.assertIn("Kit in use: %s (%s)" % (NEED, self.kh / "kits" / NEED), lines)
                copy = (self.kh / "Assistant.cmd").read_bytes()
                self.assertIn((SHA_LINE % SHA_MARK).encode("ascii"), copy)
                self.assertNotIn(self.pin.encode("ascii"), copy)

    @_helpers.allow_seconds(180)     # 1 launch x 180 = 180 s
    def test_a_verified_ps1_run_rewrites_the_kit_home_copy_with_its_pin(self):
        """Fix round 1 (Guardian minor 1, part a): a kit-home copy already there (an older address and pin) is
        replaced after the .ps1 placed a kit whose download matched its own pin, so the next start from the shortcut
        never fetches the older kit again."""
        self.installed()
        stale = stamped("cmd", "https://kits.example.com/older.zip", "e" * 64)
        (self.kh / "Assistant.cmd").write_bytes(stale)
        rc, lines, raw = self.launch("ps1", pin=self.pin)
        self.assertEqual(rc, 0, raw)
        self.assertIn("Kit in use: %s (%s)" % (NEED, self.kh / "kits" / NEED), lines)
        inner = (self.kh / "kits" / NEED / "Assistant.cmd").read_bytes()
        self.assertEqual((self.kh / "Assistant.cmd").read_bytes(),
                         inner.replace((SHA_LINE % SHA_MARK).encode("ascii"), (SHA_LINE % self.pin).encode("ascii")))

    @_helpers.allow_seconds(360)     # 2 launches x 180 = 360 s
    def test_an_unverified_ps1_run_never_replaces_the_kit_home_copy(self):
        local = self.base / "seat-kit.zip"
        shutil.copyfile(str(self.stub / "serve.zip"), str(local))
        stale = stamped("cmd", ADDRESS, "e" * 64)
        for name, kw in (("a download that does not match", {"pin": "a" * 64}),
                         ("a local kit file", {"pin": self.pin, "extra": {"SEAT_KIT_SOURCE": str(local)}})):
            with self.subTest(name):
                shutil.rmtree(str(self.kh))
                self.kh.mkdir()
                self.installed()
                (self.kh / "Assistant.cmd").write_bytes(stale)
                rc, lines, raw = self.launch("ps1", **kw)
                self.assertEqual(rc, 0, raw)
                self.assertEqual((self.kh / "Assistant.cmd").read_bytes(), stale)

    @_helpers.allow_seconds(360)     # 2 launchers x 180 = 360 s
    def test_an_older_kit_offered_is_refused_and_the_newer_one_kept(self):
        """Fix round 1 (Guardian minor 1, part b): a launcher older than the kit in use downloads its own (older) kit,
        which matches its pin; the placer keeps the newer kit, says so in one line, and the start goes on with it.
        The .ps1 leaves the kit-home copy as it was: what it placed is not what is in use."""
        newer = newer_than(NEED)
        stale = stamped("cmd", "https://kits.example.com/newer.zip", "e" * 64)

        def prepare():
            self.installed(newer)
            (self.kh / "Assistant.cmd").write_bytes(stale)
        out = self.both(prepare=prepare, pin=self.pin)
        kept = "   The kit offered (%s) is older than the one in use (%s), so the kit in use was kept." % (NEED, newer)
        for kind in ("cmd", "ps1"):
            rc, lines, raw, ran, calls, copy, left = out[kind]
            self.assertEqual((rc, ran), (0, ["%s start" % newer]), raw)
            self.assertEqual((len(calls), left), (1, []), raw)
            i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
            self.assertEqual(lines[i + 1:i + 4], [kept, "   The kit folder is %s" % self.kh,
                                                  "   Using the kit already on this laptop."])
            self.assertNotIn("   The kit that was fetched could not put itself in place (a kit older than 0.1.4 "
                             "cannot).", lines)
            self.assertIn("Kit in use: %s (%s)" % (newer, self.kh / "kits" / newer), lines)
            if kind == "ps1":
                self.assertEqual(copy, stale)
                self.assertFalse((self.kh / "kits" / NEED).exists())


class LauncherText(unittest.TestCase):
    """Read, not run, so it holds on every PC."""

    def lines(self, kind):
        return (LAUNCHER / ("Assistant." + kind)).read_bytes().decode("utf-8").replace("\r\n", "\n").split("\n")

    def test_every_kit_zip_curl_line_is_https_only(self):
        for kind, mark in (("cmd", '"%KIT_SOURCE%"'), ("ps1", "$KitSource -o")):
            kit = [ln for ln in self.lines(kind) if "curl" in ln.lower() and mark in ln]
            self.assertEqual(len(kit), 2, kind)
            for ln in kit:
                self.assertIn(" --proto =https --proto-redir =https ", ln, kind)

    def test_each_launcher_carries_one_pin_line_beside_its_address(self):
        cmd, ps1 = self.lines("cmd"), self.lines("ps1")
        i = cmd.index('set "KIT_SOURCE=PUT-KIT-ZIP-ADDRESS-HERE"')
        self.assertEqual(cmd[i + 1], SHA_LINE % SHA_MARK)
        i = ps1.index("$KitSource = 'PUT-KIT-ZIP-ADDRESS-HERE'")
        self.assertEqual(ps1[i + 1], "$KitSha256 = '%s'" % SHA_MARK)
        for kind in ("cmd", "ps1"):
            data = (LAUNCHER / ("Assistant." + kind)).read_bytes()
            self.assertEqual(data.count(SHA_MARK.encode("ascii")), 1, kind)   # the stamp fills exactly one place

    def test_the_mismatch_line_reads_as_a_newer_or_changed_kit_in_all_three(self):
        """0.1.9 push 2 (Guardian minor 1): a new release put up at the SAME address makes every seat holding the old
        pin print this line at each start, so it must not read as tampering. The same words in the .cmd, the .ps1
        and start.py; it still says what the code does (not used, the download removed)."""
        said = ("It may be a newer kit, or it may have been changed. It was not used, and the download was removed. "
                "Ask whoever gave you the kit.")
        import ast
        tree = ast.parse((_helpers.SCRIPTS / "start.py").read_text(encoding="utf-8"))
        start_py = [ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and [getattr(t, "id", None) for t in n.targets] == ["MISMATCH"]][0]
        for name, text in (("cmd", "\n".join(self.lines("cmd"))), ("ps1", "\n".join(self.lines("ps1"))),
                           ("start.py", start_py)):
            with self.subTest(name):
                self.assertIn("The kit at the download address is not the one this launcher was made for (expected ",
                              text)
                self.assertIn(said, text)
                self.assertNotIn("deleted and not run", text)
                self.assertNotIn("does not match the kit hash", text)


class Docs(unittest.TestCase):
    def flat(self, name):
        return " ".join((_helpers.KIT / name).read_text(encoding="utf-8").split())

    def test_the_readme_says_there_is_no_silent_self_update(self):
        readme = self.flat("README.md")
        self.assertIn("There is no silent self-update: a new version arrives when you run a newer Assistant.cmd. "
                      "Seats first set up with 0.1.7 take one last update through the latest address, then stay on "
                      "the version they got.", readme)
        self.assertIn("KIT_SHA256", readme)

    def test_each_release_gets_its_own_address_and_the_old_zip_stays(self):
        """0.1.9 push 2 (Guardian minor 1): the release steps keep a routine release from tripping the pin of every
        seat that still holds the old one."""
        steps = self.flat("README.md").split("## Cutting a kit zip", 1)[1].split(" ## ", 1)[0]
        self.assertIn("Every release gets its own address", steps)
        self.assertIn("the old zip stays where it is", steps)
        self.assertNotRegex(steps, r"(?i)(replace|overwrite) the (old )?zip")

    def test_smart_app_control_is_no_longer_called_unverified(self):
        """Fix round 1 (Guardian minor 2): the record says whose test it was (a tester's, never a name) and what the
        tester reported, in the tester's own words. Fix round 2 (minor 6): it claims no setting nobody read."""
        for name in ("README.md", "HAND_TEST.md"):
            flat = self.flat(name)
            self.assertIn("checked in a tester's hand test on the PC where Smart App Control had blocked the 0.1.7 "
                          "start, 2026-12-09; the setting's state was not read that day", flat, name)
            self.assertNotIn("hand test on a PC with Smart App Control on", flat, name)
            self.assertIn('"The desktop shortcut worked and the assistant is running now."', flat, name)
            self.assertNotRegex(flat, r"(?i)smart app control is unverified|it is unverified until", name)


class Stamping(unittest.TestCase):
    """tools/make_kit.py: the two launchers handed out beside the zip carry its real sha256; the copies inside the
    zip carry the address only (a zip cannot carry its own hash). Run on a small made-up zip, never a release build."""

    def test_the_outer_launchers_carry_the_zips_real_sha256_and_the_inner_copies_none(self):
        with tempfile.TemporaryDirectory() as td:
            out = _helpers.real(td) / "release" / "seat-kit.zip"
            entries = {"__main__.py": b"print('a made-up kit')\n", "plugins/x.txt": b"x\n"}
            entries.update(make_kit.launcher_entries(ADDRESS))
            pin, outer = make_kit.write_release(out, entries, ADDRESS)
            self.assertEqual(pin, sha256(out))
            self.assertEqual(sorted(p.name for p in outer), ["Assistant.cmd", "Assistant.command", "Assistant.ps1"])
            self.assertEqual({p.parent for p in outer}, {out.parent})
            cmd = (out.parent / "Assistant.cmd").read_bytes()
            ps1 = (out.parent / "Assistant.ps1").read_bytes()
            self.assertIn((SHA_LINE % pin).encode("ascii"), cmd)
            self.assertIn(("$KitSha256 = '%s'" % pin).encode("ascii"), ps1)
            for data in (cmd, ps1):
                self.assertIn(ADDRESS.encode("ascii"), data)
                self.assertNotIn(SHA_MARK.encode("ascii"), data)
                self.assertNotIn(b"PUT-KIT-ZIP-ADDRESS-HERE", data)
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""))              # CRLF, as the zip's copies
            with zipfile.ZipFile(str(out)) as z:
                for name in ("Assistant.cmd", "Assistant.ps1"):
                    inner = z.read(name)
                    self.assertIn(ADDRESS.encode("ascii"), inner, name)
                    self.assertIn(SHA_MARK.encode("ascii"), inner, name)          # unpinned
                    self.assertNotIn(pin.encode("ascii"), inner, name)

    def test_no_address_writes_no_outer_launchers(self):
        with tempfile.TemporaryDirectory() as td:
            out = _helpers.real(td) / "seat-kit.zip"
            entries = dict({"__main__.py": b"x\n"}, **make_kit.launcher_entries(None))
            self.assertEqual(make_kit.write_release(out, entries, None), (None, []))
            self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["seat-kit.zip"])

    def test_the_repo_launchers_are_never_overwritten(self):
        with self.assertRaises(SystemExit) as caught:
            make_kit.write_release(LAUNCHER / "seat-kit.zip", {"x": b"x"}, ADDRESS)
        self.assertIn("REFUSED", str(caught.exception))
        self.assertFalse((LAUNCHER / "seat-kit.zip").exists())

    def test_a_launcher_without_the_pin_placeholder_is_refused(self):
        with self.assertRaises(SystemExit):
            make_kit.stamp_release(b'set "KIT_SOURCE=PUT-KIT-ZIP-ADDRESS-HERE"\r\n', ADDRESS, "0" * 64)

    def fake_plugin(self, root, broken=None):
        """A plugin tree for make_kit to read its launchers from: the real two, or one without the pin placeholder."""
        (root / "launcher").mkdir(parents=True)
        for name in make_kit.LAUNCHERS:
            (root / "launcher" / name).write_bytes((LAUNCHER / name).read_bytes())
        if broken:
            (root / "launcher" / broken).write_bytes(b"$KitSource = 'PUT-KIT-ZIP-ADDRESS-HERE'\r\n")
        return root

    def test_a_refused_stamp_writes_nothing(self):
        """Fix round 1 (Guardian minor 3): the launchers are stamped before anything is written, so a refusal leaves
        no new zip beside launchers from an earlier build, and those launchers as they were."""
        with tempfile.TemporaryDirectory() as td:
            base = _helpers.real(td)
            plugin = self.fake_plugin(base / "plugin", broken="Assistant.ps1")
            out = base / "release" / "seat-kit.zip"
            out.parent.mkdir()
            earlier = {name: ("from an earlier build: %s\r\n" % name).encode("ascii") for name in make_kit.LAUNCHERS}
            for name, data in earlier.items():
                (out.parent / name).write_bytes(data)
            with mock.patch.object(make_kit, "PLUGIN", plugin):
                with self.assertRaises(SystemExit) as caught:
                    make_kit.write_release(out, {"x": b"x"}, ADDRESS)
            self.assertIn("REFUSED", str(caught.exception))
            self.assertFalse(out.exists())
            self.assertEqual({p.name: p.read_bytes() for p in out.parent.iterdir()}, earlier)

    def test_an_out_inside_the_plugin_tree_is_refused(self):
        """Fix round 1 (Guardian minor 3): a zip and launchers written inside the plugin tree would be packed by the
        next build."""
        with tempfile.TemporaryDirectory() as td:
            plugin = self.fake_plugin(_helpers.real(td) / "plugin")
            before = sorted(p.relative_to(plugin).as_posix() for p in plugin.rglob("*"))
            for out in (plugin / "seat-kit.zip", plugin / "tools" / "dist" / "seat-kit.zip"):
                with self.subTest(out=out.relative_to(plugin).as_posix()):
                    with mock.patch.object(make_kit, "PLUGIN", plugin):
                        with self.assertRaises(SystemExit) as caught:
                            make_kit.write_release(out, {"x": b"x"}, ADDRESS)
                    self.assertIn("REFUSED", str(caught.exception))
            self.assertEqual(sorted(p.relative_to(plugin).as_posix() for p in plugin.rglob("*")), before)

    def test_the_build_stamps_the_launchers_beside_the_zip_with_its_real_sha256(self):
        """Fix round 1 (Guardian minor 4): build() itself, with a source and a stand-in for the test run (no release
        build: the suite is not run), writes launchers beside the zip that carry the sha256 of the zip it wrote."""
        tid = "tests.test_x.T.test_x"
        res = {"ok": True, "ran": 2, "skipped": 0, "build_only": [tid], "not_run": [],
               "times": [(tid, 0.1, "ok"), (make_kit.INNER_TEST, 0.1, "ok")],
               "waits": [(tid, 0, 300, None), (make_kit.INNER_TEST, 0, 300, None)], "limits": {}, "phases": []}
        with tempfile.TemporaryDirectory() as td:
            out = _helpers.real(td) / "release" / "seat-kit.zip"
            with redirect_stdout(io.StringIO()):
                version, n = make_kit.build(str(out), ADDRESS, without_private_list=True, tests=lambda: res)
            pin = sha256(out)
            self.assertEqual(version, NEED)
            cmd = (out.parent / "Assistant.cmd").read_bytes()
            ps1 = (out.parent / "Assistant.ps1").read_bytes()
            self.assertIn((SHA_LINE % pin).encode("ascii"), cmd)
            self.assertIn(("$KitSha256 = '%s'" % pin).encode("ascii"), ps1)
            with zipfile.ZipFile(str(out)) as z:
                self.assertEqual(len(z.namelist()), n)
                for name in make_kit.LAUNCHERS:
                    self.assertIn(SHA_MARK.encode("ascii"), z.read(name), name)        # the inner copies: unpinned


if __name__ == "__main__":
    unittest.main()
