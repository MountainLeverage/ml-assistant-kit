"""Checks for scripts/tick.py (no network, no real sleeper, no process list)."""
import datetime
import io
import json
import os
import pathlib
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import _helpers
import tick


def out_of(fn, *a, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue()


def _helpers_platform(name):
    """0.1.10: tick.py reads sys.platform at each call; this fakes it for one block."""
    return mock.patch.object(sys, "platform", name)


class FakeRun:
    """Stands in for subprocess.run inside tick._ps_processes: answers the two ps calls from fixed text."""

    def __init__(self, head, cmds, rc=0):
        self.head, self.cmds, self.rc, self.argvs = head, cmds, rc, []

    def __call__(self, argv, **kw):
        self.argvs.append((argv, kw))
        out = self.head if "lstart=" in argv else self.cmds
        return mock.Mock(returncode=self.rc, stdout=out)


class ProcessListOffWindows(unittest.TestCase):
    """0.1.10 (item 11): the one-loop guard off Windows reads `ps`, never PowerShell. Unit checks with ps's output made
    up; on a real Mac or Linux the last test also reads the real process list (read only)."""

    HEAD = ("  501   1 Mon Dec 21 18:01:02 2026     /Users/example/.local/bin/claude\n"
            "  502 501 Mon Dec 21 18:01:40 2026     /Library/Frameworks/Python.framework/Versions/3.12/Resources/"
            "Python.app/Contents/MacOS/Python\n"
            "  503   1 Mon Dec 21 18:02:00 2026     /Applications/My App.app/Contents/MacOS/My App\n"
            "  junk line\n")
    CMDS = ("  501 claude -n Juniper Start my assistant: run the seat-start skill.\n"
            "  502 python3 -I /kit/tick.py sleep\n"
            "  503 /Applications/My App.app/Contents/MacOS/My App --flag\n")

    def test_the_two_ps_reads_make_one_table(self):
        run = FakeRun(self.HEAD, self.CMDS)
        procs = tick._ps_processes(run)
        self.assertEqual(sorted(procs), [501, 502, 503])
        self.assertEqual(procs[501][:3], (1, "claude", "claude -n Juniper Start my assistant: run the seat-start skill."))
        self.assertEqual(procs[502][:3], (501, "python", "python3 -I /kit/tick.py sleep"))
        self.assertEqual(procs[503][1], "my app")                               # a name with a space stays whole
        self.assertTrue(tick.SLEEP_RE.search(procs[502][2]))
        self.assertEqual(procs[502][3] - procs[501][3], 38)                     # lstart read as a time
        self.assertEqual([a[0][:3] for a in run.argvs], [["ps", "-A", "-o"], ["ps", "-A", "-o"]])
        self.assertTrue(all(kw["env"]["LC_ALL"] == "C" and kw["timeout"] for _, kw in run.argvs))

    def test_ps_that_cannot_be_read_is_unknown(self):
        self.assertIsNone(tick._ps_processes(FakeRun(self.HEAD, self.CMDS, rc=1)))
        self.assertIsNone(tick._ps_processes(FakeRun("", "")))

        def missing(argv, **kw):
            raise FileNotFoundError(2, "No such file or directory: 'ps'")
        self.assertIsNone(tick._ps_processes(missing))

    def test_windows_still_asks_powershell_and_a_mac_asks_ps(self):
        seen = []

        def powershell(argv, **kw):
            seen.append(argv[0])
            return mock.Mock(stdout='{"p": 7, "pp": 1, "n": "Python.exe", "c": "python tick.py check", "s": 5}')
        with _helpers_platform("win32"), mock.patch.object(tick.subprocess, "run", powershell), \
                mock.patch.object(tick, "_ps_processes", lambda: seen.append("ps")):
            self.assertEqual(tick._processes(), {7: (1, "python.exe", "python tick.py check", 5)})
        self.assertEqual(seen, ["powershell"])
        seen.clear()
        saved = tick._ps_processes
        tick._ps_processes = lambda: seen.append("ps") or None
        try:
            with _helpers_platform("darwin"):
                self.assertIsNone(tick._processes())
        finally:
            tick._ps_processes = saved
        self.assertEqual(seen, ["ps"])

    TICK = '/Users/example/Library/Application Support/seat-kit/kits/0.1.10/plugins/ml-seat-kit/scripts/tick.py'

    def check_with_ps(self, cut, wide_works=True, tick_py=TICK):
        """What `tick.py check` says on a Mac in a second window while the first window's sleeper runs. Every ps line is
        cut at `cut` characters, as a Mac's ps cuts it when no stream is a terminal; -ww stops that if wide_works."""
        me = os.getpid()
        python = "/Library/Frameworks/Python.framework/Versions/3.13/Resources/Python.app/Contents/MacOS/Python"
        when = "Mon Dec 21 18:0%d:00 2026    "
        rows = [(900001, 1, 1, "/Users/example/.local/bin/claude", "claude -n Juniper Start my assistant"),
                (900002, 900001, 2, python, "python3 -I %s sleep" % tick_py),
                (900003, 1, 3, "/Users/example/.local/bin/claude", "claude -n Juniper Start my assistant"),
                (me, 900003, 4, python, "python3 -I %s check" % tick_py)]

        def ps(argv, **kw):
            whole = "-ww" in argv and wide_works
            text = ["%6d %6d %s %s" % (p, pp, when % n, comm) if "lstart=" in argv else "%6d %s" % (p, cmd)
                    for p, pp, n, comm, cmd in rows]
            return mock.Mock(returncode=0, stdout="".join((ln if whole else ln[:cut]) + "\n" for ln in text))
        table = tick._ps_processes(ps)
        with mock.patch.object(tick, "_processes", lambda: table), _helpers_platform("darwin"), \
                mock.patch.object(tick, "_seats", lambda: {900001: "Juniper", 900003: "Juniper"}):
            return out_of(tick.check)

    def test_ps_is_asked_for_whole_lines(self):
        self.assertTrue(self.check_with_ps(79).startswith("HELD: the check loop is already running in session "
                                                          "'Juniper' (pid 900001)"))

    def test_cut_ps_lines_say_unknown_never_free(self):
        """Lines still cut at 79 characters: the sleeper cannot be seen, so the guard must not say FREE."""
        self.assertTrue(self.check_with_ps(79, wide_works=False).startswith("UNKNOWN"))
        whole = "%6d python3 -I %s check" % (os.getpid(), self.TICK)
        for cut in range(len(whole) - len("s/tick.py check"), len(whole)):    # cut anywhere in or after "tick.py"
            self.assertTrue(self.check_with_ps(cut, wide_works=False).startswith("UNKNOWN"), cut)

    @unittest.skipIf(sys.platform == "win32", "ps is the process list off Windows; Windows reads it with PowerShell")
    def test_the_real_ps_here_lists_this_process(self):
        procs = tick._ps_processes()
        self.assertIsNotNone(procs)
        self.assertIn(os.getpid(), procs)
        self.assertIn("python", procs[os.getpid()][1])


class Cadence(unittest.TestCase):
    def test_day_night_weekend(self):
        thu = datetime.datetime(2026, 11, 12)
        self.assertEqual(tick.cadence(thu.replace(hour=10)), 1800)
        self.assertEqual(tick.cadence(thu.replace(hour=7)), 1800)
        self.assertEqual(tick.cadence(thu.replace(hour=21, minute=59)), 1800)
        self.assertEqual(tick.cadence(thu.replace(hour=22)), 3600)
        self.assertEqual(tick.cadence(thu.replace(hour=6, minute=59)), 3600)
        self.assertEqual(tick.cadence(datetime.datetime(2026, 11, 14, 12)), 3600)   # Saturday
        self.assertEqual(tick.cadence(datetime.datetime(2026, 11, 15, 12)), 3600)   # Sunday

    def test_sleep_pattern_matches_with_and_without_seat(self):
        for cmd in ('python -I "C:\\kit\\scripts\\tick.py" sleep',
                    'python -I tick.py --seat "C:\\Some Seat" sleep',
                    'python -I tick.py --seat=C:\\seat sleep'):
            self.assertTrue(tick.SLEEP_RE.search(cmd), cmd)
        self.assertFalse(tick.SLEEP_RE.search('python -I tick.py check'))


class Ticks(unittest.TestCase):
    def setUp(self):
        self.td, self.seat = _helpers.make_seat()
        tick.set_root(self.seat)

    def tearDown(self):
        self.td.cleanup()

    def test_begin_end_round_trip(self):
        out = out_of(tick.begin).splitlines()
        first = int(out[0])
        self.assertLessEqual(abs(first - (time.time() - 24 * 3600)), 5)       # no state yet: last 24 hours
        self.assertTrue(any(l.startswith("BACKUP OFF") for l in out))
        self.assertTrue(out[-1].startswith("KIT: loop steps are in "))
        self.assertTrue(pathlib.Path(out[-1].split(" in ", 1)[1]).is_file())
        self.assertFalse(any(l.startswith("BACKUP OFF") for l in out_of(tick.begin).splitlines()))  # once a day
        self.assertEqual(out_of(tick.end, "3 done, 1 drafted").strip(), "ok")
        s = json.loads((self.seat / "state" / "loop_state.json").read_text())
        self.assertNotIn("tick_started", s)
        self.assertLessEqual(s["last_pass_epoch"], time.time() - tick.MARGIN + 1)
        self.assertEqual(s["last_note"], "3 done, 1 drafted")
        self.assertEqual(int(out_of(tick.begin).splitlines()[0]), s["last_pass_epoch"])

    def test_stop_file(self):
        (self.seat / "state" / "STOP").write_text("")
        self.assertEqual(out_of(tick.begin).strip(), "STOP")
        self.assertFalse((self.seat / "state" / "loop_state.json").exists())

    def test_unreadable_state_reads_last_day(self):
        (self.seat / "state" / "loop_state.json").write_text("{half")
        out = out_of(tick.begin).splitlines()
        self.assertTrue(out[0].startswith("STATE UNREADABLE"))
        self.assertLessEqual(abs(int(out[1]) - (time.time() - 24 * 3600)), 5)

    def test_backup_line(self):
        self.assertIn("BACKUP OFF", tick._backup_line({}))
        with _helpers.tempfile.TemporaryDirectory() as d:
            self.assertIn("BACKUP DUE: no backup", tick._backup_line({"backup_dir": d}))
            marker = pathlib.Path(d) / "LAST_BACKUP.txt"
            marker.write_text("x")
            self.assertIsNone(tick._backup_line({"backup_dir": d}))
            old = time.time() - 30 * 3600
            os.utime(marker, (old, old))
            self.assertIn("30 h old", tick._backup_line({"backup_dir": d}))

    def test_sleep_refuses_second_arm(self):
        orig = tick._loop_holders
        tick._loop_holders = lambda: ([(1234, "session 'other'", time.time() + 900)], 99)
        try:
            out = out_of(tick.sleep)
        finally:
            tick._loop_holders = orig
        self.assertTrue(out.startswith("REFUSED: the check loop is already running in session 'other' (pid 1234)"))

    def test_check_lines(self):
        orig = tick._loop_holders
        try:
            tick._loop_holders = lambda: (None, None)
            self.assertTrue(out_of(tick.check).startswith("UNKNOWN"))
            tick._loop_holders = lambda: ([], 5)
            self.assertTrue(out_of(tick.check).startswith("FREE"))
            tick._loop_holders = lambda: ([(7, "this session", time.time())], 7)
            self.assertTrue(out_of(tick.check).startswith("HELD"))
        finally:
            tick._loop_holders = orig

    def test_on_a_mac_a_second_window_is_told_the_loop_is_held(self):
        """0.1.10 (item 11): off Windows the process list comes from ps, and Claude Code's process is named claude
        (or anything `claude agents` names); the second window is refused the loop as on Windows."""
        me, t0 = os.getpid(), time.time() - 600
        for first_name in ("claude", "2.1.348"):          # the native install may run under a version-numbered file
            procs = {1000: (1, first_name, 'claude -n Juniper "Start my assistant"', t0),
                     1001: (1000, "python3.12", 'python3 -I "/kit/tick.py" sleep', t0 + 30),
                     2000: (1, "claude", 'claude -n Juniper "Start my assistant"', t0 + 300),
                     me: (2000, "python", 'python3 -I "/kit/tick.py" check', t0 + 330)}
            saved = (tick._processes, tick._seats)
            tick._processes = lambda: procs
            tick._seats = lambda: {1000: "Juniper", 2000: "Juniper"}
            try:
                with _helpers_platform("darwin"):
                    out = out_of(tick.check)
            finally:
                tick._processes, tick._seats = saved
            self.assertTrue(out.startswith("HELD: the check loop is already running in session 'Juniper' (pid 1000)"),
                            (first_name, out))

    def _fake_sleep(self, start, wake_at=None):
        """Run sleep() on a fake clock; optionally a wake row comes due at `wake_at`."""
        clock = [start]
        orig = tick._loop_holders
        tick._loop_holders = lambda: ([], None)
        if wake_at is not None:
            import wakes
            wakes.set_root(self.seat)
            wakes.add(wake_at, "call back the vendor", now=start)
        try:
            return out_of(tick.sleep, poll_s=30, now_fn=lambda: clock[0],
                          sleep_fn=lambda s: clock.__setitem__(0, clock[0] + s)), clock[0] - start
        finally:
            tick._loop_holders = orig

    def test_sleep_wakes_on_time(self):
        out, slept = self._fake_sleep(time.time())
        self.assertTrue(out.startswith("WAKE: check loop tick. Read "))
        self.assertIn(slept, (1800, 3600))

    def test_sleep_wakes_early_for_a_promise(self):
        now = time.time()
        out, slept = self._fake_sleep(now, wake_at=now + 300)
        self.assertTrue(out.startswith("WAKE: early"))
        self.assertIn("SEAT WAKE:", out)
        self.assertIn("call back the vendor", out)
        self.assertLessEqual(slept, 330)

    def test_main_refuses_outside_a_seat(self):
        with _helpers.tempfile.TemporaryDirectory() as d:
            self.assertEqual(tick.main(["--seat", d, "begin"]), 2)
            self.assertFalse((pathlib.Path(d) / "state").exists())


if __name__ == "__main__":
    unittest.main()
