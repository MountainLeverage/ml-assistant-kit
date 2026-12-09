"""Checks for scripts/brief.py, the daily brief (no network, no real Slack, no real sleeper). The clock zone is pinned
to US Eastern, as in test_wakes.py, so the answers are the same on any laptop clock.

    python -I -m unittest discover -s tests -t .
"""
import datetime as dt
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout

from tests import _helpers
import brief
import tick
import wakes


def et(y, mo, d, h=0, mi=0):
    return wakes._ts(dt.date(y, mo, d), h, mi)


def setUpModule():
    wakes.ZONE = _helpers.EasternZone()


def tearDownModule():
    wakes.ZONE = wakes.LocalZone()


def out_of(fn, *a, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue()


INSTRUCTIONS = "Brief for Pat Example\n\nRead my mail from the last day.\nList what needs me today.\n"


class SeatCase(unittest.TestCase):
    """A throwaway seat folder in TEMP (never the real profile), with instruction text saved."""

    def setUp(self):
        self.td, self.seat = _helpers.make_seat()
        src = self.seat / ".cache" / "paste.txt"
        src.parent.mkdir()
        src.write_text(INSTRUCTIONS, encoding="utf-8")
        brief.save_text(self.seat, src)
        self.orig_dm = brief.dm_script

    def tearDown(self):
        brief.dm_script = self.orig_dm
        self.td.cleanup()

    def write_brief(self, date, text="Today: two things need you.\n"):
        p = self.seat / "state" / "briefs" / ("%s.md" % date)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def run_day(self, now):
        """What one tick does on a day the brief is due: due, write the file, done. Returns done's lines."""
        d = brief.due(brief.load(self.seat), now)
        self.assertIsNotNone(d, "a brief should be due at %s" % wakes._dt(now))
        self.write_brief(d[0])
        return brief.done(self.seat, d[0], now=now)


# ---------------------------------------------------------------- the hour, with AM or PM

class Hours(unittest.TestCase):
    def test_times_with_am_or_pm(self):
        for said, hm in (("7:00 AM", "07:00"), ("7 am", "07:00"), ("7:30AM", "07:30"), ("12:30 PM", "12:30"),
                         ("12:15 AM", "00:15"), ("6:45 p.m.", "18:45"), (" 11 PM ", "23:00")):
            with self.subTest(said):
                self.assertEqual(brief.parse_at(said), hm)

    def test_a_time_without_am_or_pm_is_refused(self):
        for bad in ("7", "7:00", "19:00", "13:00 PM", "0:30 AM", "7:75 AM", "noon", ""):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    brief.parse_at(bad)

    def test_shown_with_am_or_pm(self):
        self.assertEqual(brief.show_at("07:00"), "7:00 AM")
        self.assertEqual(brief.show_at("18:45"), "6:45 PM")
        self.assertEqual(brief.show_at("00:15"), "12:15 AM")
        self.assertEqual(brief.show_at("12:00"), "12:00 PM")


# ---------------------------------------------------------------- is today's brief due

class Due(unittest.TestCase):
    def st(self, **kw):
        s = {"at": "07:00", "since": et(2026, 11, 2, 9, 0), "mode": "compare", "compare_until": 2,
             "compare_dates": [], "last_date": "2026-11-11", "last_slot": et(2026, 11, 11, 7, 0)}
        s.update(kw)
        return s

    def test_before_and_after_the_hour(self):
        s = self.st()
        self.assertIsNone(brief.due(s, et(2026, 11, 12, 6, 59)))
        self.assertEqual(brief.due(s, et(2026, 11, 12, 7, 0)), ("2026-11-12", et(2026, 11, 12, 7, 0), False))
        self.assertEqual(brief.due(s, et(2026, 11, 12, 8, 0))[2], False)              # an hour on: still on time
        self.assertEqual(brief.due(s, et(2026, 11, 12, 11, 0))[2], True)              # later: a catch-up

    def test_not_set_up_is_never_due(self):
        self.assertIsNone(brief.due({}, et(2026, 11, 12, 10, 0)))

    def test_nothing_due_for_an_hour_that_passed_before_it_was_set_up(self):
        s = self.st(since=et(2026, 11, 12, 9, 0), last_date=None, last_slot=0)
        self.assertIsNone(brief.due(s, et(2026, 11, 12, 10, 0)))
        self.assertEqual(brief.due(s, et(2026, 11, 13, 7, 5))[0], "2026-11-13")

    def test_missed_days_are_caught_up_once_not_once_each(self):
        s = self.st(at="18:00", last_date="2026-11-09", last_slot=et(2026, 11, 9, 18, 0))
        # The chat was closed on the 10th and the 11th at 6:00 PM; it opens on the 12th at 9:00 AM.
        self.assertEqual(brief.due(s, et(2026, 11, 12, 9, 0)), ("2026-11-11", et(2026, 11, 11, 18, 0), True))

    def test_a_catch_up_waits_for_the_next_brief_when_that_is_close(self):
        s = self.st(last_date="2026-11-10", last_slot=et(2026, 11, 10, 7, 0))
        self.assertIsNone(brief.due(s, et(2026, 11, 12, 5, 0)))                       # 7:00 AM is two hours off
        self.assertEqual(brief.due(s, et(2026, 11, 12, 7, 0))[0], "2026-11-12")

    def test_one_brief_per_date_even_when_the_hour_moves(self):
        s = self.st(last_date="2026-11-12", last_slot=et(2026, 11, 12, 7, 0), at="09:00")
        self.assertIsNone(brief.due(s, et(2026, 11, 12, 10, 0)))
        self.assertEqual(brief.due(s, et(2026, 11, 13, 9, 0))[0], "2026-11-13")


class CatchUpWithFiles(SeatCase):
    def test_a_missed_day_is_caught_up_once_not_twice(self):
        brief.configure(self.seat, "06:00 PM", now=et(2026, 11, 9, 9, 0))
        self.run_day(et(2026, 11, 9, 18, 0))
        # Closed on the 10th and the 11th at 6:00 PM. Opens on the 12th at 9:00 AM: one catch-up, for the 11th.
        lines = self.run_day(et(2026, 11, 12, 9, 0))
        self.assertTrue(lines[0].startswith("COMPARE: day 2 of 2"), lines)
        st = brief.load(self.seat)
        self.assertEqual((st["last_date"], st["compare_dates"]), ("2026-11-11", ["2026-11-09", "2026-11-11"]))
        self.assertIsNone(brief.due(st, et(2026, 11, 12, 9, 30)))                    # the next tick: not again
        again = brief.done(self.seat, "2026-11-11", now=et(2026, 11, 12, 9, 30))
        self.assertEqual(len(again), 1)
        self.assertTrue(again[0].startswith("ALREADY RECORDED"), again)
        self.assertEqual(brief.load(self.seat)["compare_dates"], ["2026-11-09", "2026-11-11"])
        self.assertEqual(brief.due(brief.load(self.seat), et(2026, 11, 12, 18, 0))[0], "2026-11-12")

    def test_the_due_line_names_the_file_the_instructions_and_the_done_command(self):
        brief.configure(self.seat, "06:00 PM", now=et(2026, 11, 9, 9, 0))
        self.assertIsNone(brief.due_line(self.seat, now=et(2026, 11, 9, 17, 0)))
        line = brief.due_line(self.seat, now=et(2026, 11, 9, 18, 5))
        self.assertTrue(line.startswith("BRIEF DUE: 2026-11-09"), line)
        self.assertIn("state/brief-instructions.txt", line)
        self.assertIn("state/briefs/2026-11-09.md", line)
        self.assertIn('brief.py" done 2026-11-09', line)
        self.assertNotIn("catch-up", line)
        late = brief.due_line(self.seat, now=et(2026, 11, 10, 9, 0))
        self.assertIn("catch-up", late)
        self.assertIn("6:00 PM", late)

    def test_a_missing_instruction_file_is_said_not_guessed(self):
        brief.configure(self.seat, "06:00 PM", now=et(2026, 11, 9, 9, 0))
        (self.seat / "state" / "brief-instructions.txt").unlink()
        line = brief.due_line(self.seat, now=et(2026, 11, 9, 18, 5))
        self.assertTrue(line.startswith("BRIEF PROBLEM:"), line)
        self.assertIn("use my brief", line)


# ---------------------------------------------------------------- side by side, then the switch

class SideBySide(SeatCase):
    def setUp(self):
        super().setUp()
        self.fake_dm = self.seat.parent / "kit scripts" / "slack_dm.py"
        self.fake_dm.parent.mkdir()
        self.fake_dm.write_text("# stands in for the bot's script; never run\n", encoding="utf-8")
        brief.dm_script = lambda: self.fake_dm

    def assert_file_only(self, lines):
        text = "\n".join(lines)
        self.assertNotIn("slack_dm", text)
        self.assertNotIn("SEND", text)
        self.assertIn("no DM", text)
        self.assertIn("no board", text)

    def test_compare_days_counted_across_a_weekend_then_keep_comparing_then_switch(self):
        out = brief.configure(self.seat, "7:00 AM", now=et(2026, 11, 13, 6, 0))   # a Friday
        self.assertIn("7:00 AM", "\n".join(out))
        self.assertIn("2026-11-13", "\n".join(out))
        self.assertEqual(brief.load(self.seat)["compare_until"], 2)                 # the default is 2
        fri = self.run_day(et(2026, 11, 13, 7, 0))
        self.assertTrue(fri[0].startswith("COMPARE: day 1 of 2"), fri)
        self.assertFalse([l for l in fri if l.startswith("ASK")])
        self.assert_file_only(fri)
        # Saturday and Sunday the chat stays closed: no brief, so no compare day. Monday 8:00 AM:
        mon = self.run_day(et(2026, 11, 16, 8, 0))
        self.assertEqual(brief.load(self.seat)["compare_dates"], ["2026-11-13", "2026-11-16"])
        self.assertTrue(mon[0].startswith("COMPARE: day 2 of 2"), mon)
        ask = [l for l in mon if l.startswith("ASK")]
        self.assertEqual(len(ask), 1, mon)
        self.assertIn('"switch"', ask[0])
        self.assertIn('"keep comparing 2 more days"', ask[0])
        self.assertIn("old", ask[0])                                                # turning it off is theirs
        self.assert_file_only(mon)
        tue = self.run_day(et(2026, 11, 17, 7, 0))                                  # no answer yet: asked again
        self.assertTrue(tue[0].startswith("COMPARE: day 3, past the 2 days"), tue)
        self.assertTrue([l for l in tue if l.startswith("ASK")])
        self.assert_file_only(tue)
        keep = brief.answer(self.seat, "keep", 2)
        self.assertTrue(keep[0].startswith("COMPARING: 2 more days"), keep)
        self.assertEqual(brief.load(self.seat)["compare_until"], 5)
        wed = self.run_day(et(2026, 11, 18, 7, 0))
        self.assertTrue(wed[0].startswith("COMPARE: day 4 of 5"), wed)
        self.assertFalse([l for l in wed if l.startswith("ASK")])
        thu = self.run_day(et(2026, 11, 19, 7, 0))
        self.assertTrue([l for l in thu if l.startswith("ASK")])
        sw = brief.answer(self.seat, "switch", now=et(2026, 11, 19, 7, 30))
        self.assertTrue(sw[0].startswith("SWITCHED"), sw)
        self.assertIn("old brief task", "\n".join(sw).lower())
        st = brief.load(self.seat)
        self.assertEqual((st["mode"], st["switched_on"]), ("switched", "2026-11-19"))
        fri2 = self.run_day(et(2026, 11, 20, 7, 0))
        send = [l for l in fri2 if l.startswith("SEND:")]
        self.assertEqual(len(send), 1, fri2)
        self.assertIn('"%s" --seat "%s" send --file "' % (self.fake_dm, self.seat), send[0])
        self.assertIn(str(self.seat / "state" / "briefs" / "2026-11-20.md"), send[0])
        self.assertIn("state/briefs/2026-11-20.md", "\n".join(fri2))               # where it stays if not sent
        self.assertEqual(brief.load(self.seat)["compare_dates"][-1], "2026-11-19")  # not a compare day any more

    def test_after_the_switch_with_no_bot_script_the_brief_stays_a_file(self):
        brief.dm_script = lambda: self.seat / "no such folder" / "slack_dm.py"
        brief.configure(self.seat, "7:00 AM", compare_days=1, now=et(2026, 11, 12, 6, 0))
        self.run_day(et(2026, 11, 12, 7, 0))
        brief.answer(self.seat, "switch", now=et(2026, 11, 12, 8, 0))
        lines = self.run_day(et(2026, 11, 13, 7, 0))
        self.assertFalse([l for l in lines if l.startswith("SEND")], lines)
        self.assertTrue(lines[0].startswith("NO BOT"), lines)
        self.assertIn("state/briefs/2026-11-13.md", lines[0])

    def test_the_send_line_runs_the_kits_real_bot_script_and_no_bot_keeps_the_file(self):
        """The fit with slack_dm.py as shipped (0.1.8): the path brief.py names is the real script, the line it prints
        is one slack_dm.py accepts, and with no bot set up it exits 3 with one plain line, at once and with no network
        call, while the dated file stays as it was."""
        brief.dm_script = self.orig_dm
        real = brief.dm_script()
        self.assertEqual(real, _helpers.SCRIPTS / "slack_dm.py")
        self.assertTrue(real.is_file(), real)
        brief.configure(self.seat, "7:00 AM", compare_days=1, now=et(2026, 11, 12, 6, 0))
        self.run_day(et(2026, 11, 12, 7, 0))
        brief.answer(self.seat, "switch", now=et(2026, 11, 12, 8, 0))
        lines = self.run_day(et(2026, 11, 13, 7, 0))
        send = [l for l in lines if l.startswith("SEND: ")]
        self.assertEqual(len(send), 1, lines)
        self.assertIn("one plain line where it is and why", "\n".join(lines))
        argv = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', send[0][len("SEND: "):])]
        self.assertEqual(argv[:2], ["python", "-I"])
        self.assertEqual(argv[2:], [str(real), "--seat", str(self.seat), "send", "--file",
                                    str(self.seat / "state" / "briefs" / "2026-11-13.md")])
        kept = (self.seat / "state" / "briefs" / "2026-11-13.md").read_bytes()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        started = time.monotonic()
        r = subprocess.run([sys.executable] + argv[1:], capture_output=True, text=True, timeout=60,
                           stdin=subprocess.DEVNULL, cwd=str(self.td.name), env=env)
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        said = r.stdout.strip().splitlines()
        self.assertEqual(len(said), 1, r.stdout)
        self.assertTrue(said[0].startswith("NO BOT"), said)
        self.assertEqual((self.seat / "state" / "briefs" / "2026-11-13.md").read_bytes(), kept)
        self.assertFalse((self.seat / ".seat" / "slack_bot.json").exists())

    def test_the_switch_state_is_kept_and_keep_comparing_reopens_it(self):
        brief.configure(self.seat, "7:00 AM", compare_days=3, now=et(2026, 11, 12, 6, 0))
        st = brief.load(self.seat)
        self.assertEqual((st["mode"], st["compare_until"], st["compare_dates"]), ("compare", 3, []))
        brief.answer(self.seat, "switch", now=et(2026, 11, 12, 6, 30))              # may switch early
        self.assertEqual(brief.load(self.seat)["mode"], "switched")
        brief.configure(self.seat, "8:00 AM", now=et(2026, 11, 12, 6, 40))          # a new hour keeps the switch
        self.assertEqual((brief.load(self.seat)["mode"], brief.load(self.seat)["at"]), ("switched", "08:00"))
        brief.answer(self.seat, "keep", 1)
        st = brief.load(self.seat)
        self.assertEqual((st["mode"], st["compare_until"]), ("compare", 1))

    def test_bad_answers_and_bad_done_lines_change_nothing(self):
        brief.configure(self.seat, "7:00 AM", now=et(2026, 11, 12, 6, 0))
        before = (self.seat / "state" / "brief.json").read_bytes()
        for args in (("keep", 0), ("keep", 31), ("keep", None), ("maybe", None)):
            with self.subTest(args):
                with self.assertRaises(ValueError):
                    brief.answer(self.seat, *args)
        now = et(2026, 11, 12, 7, 5)
        with self.assertRaises(ValueError):
            brief.done(self.seat, "2026-11-12", now=now)                             # no brief file written yet
        self.write_brief("2026-11-12", text="  \n")
        with self.assertRaises(ValueError):
            brief.done(self.seat, "2026-11-12", now=now)                             # an empty one
        for bad in ("12/11/2026", "2026-11-13", "2026-11-12; del x"):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    brief.done(self.seat, bad, now=now)
        self.assertEqual((self.seat / "state" / "brief.json").read_bytes(), before)

    def test_set_needs_the_instructions_first(self):
        (self.seat / "state" / "brief-instructions.txt").unlink()
        with self.assertRaises(ValueError):
            brief.configure(self.seat, "7:00 AM", now=et(2026, 11, 12, 6, 0))
        self.assertFalse((self.seat / "state" / "brief.json").exists())
        for bad in (0, 31):
            with self.assertRaises(ValueError):
                brief.configure(self.seat, "7:00 AM", compare_days=bad, now=et(2026, 11, 12, 6, 0))


# ---------------------------------------------------------------- the person's text, byte for byte

class SavedVerbatim(unittest.TestCase):
    def setUp(self):
        self.td, self.seat = _helpers.make_seat()
        self.src = self.seat.parent / "my brief.txt"

    def tearDown(self):
        self.td.cleanup()

    def save(self, data):
        self.src.write_bytes(data)
        lines = brief.save_text(self.seat, self.src)
        self.assertEqual((self.seat / "state" / "brief-instructions.txt").read_bytes(), data)
        return lines

    def test_unusual_characters_blank_lines_and_line_endings_are_kept(self):
        text = ("﻿\n\n  Daily brief for Pat Example \t \r\n\r\n"
                "Skip anything marked ORDER REQUEST. Then “quotes”, café, 日本, "
                "\U0001F4CB and a tab\there.\n"
                "\n\n\n"
                "    1. Mail   (indented, with trailing spaces)   \n"
                "Last line: tell Max the assistant thanks.\n\n\n")
        lines = self.save(text.encode("utf-8"))
        joined = "\n".join(lines)
        self.assertIn("Daily brief for Pat Example", joined)                         # the first line with words
        self.assertIn("Last line: tell Max the assistant thanks.", joined)          # the last line with words
        self.assertIn("byte for byte", joined)

    def test_bytes_that_are_not_utf8_and_no_final_newline_are_kept(self):
        self.save(b"Caf\xe9 list\r\nno newline at the end")

    def test_a_long_text_is_kept_whole(self):
        body = "".join("Line %05d: look at the calendar, then the mail, then the open items.\n" % i
                       for i in range(6000))
        lines = self.save(("Long brief\n" + body + "The end.").encode("utf-8"))
        self.assertIn("The end.", "\n".join(lines))
        self.assertGreater((self.seat / "state" / "brief-instructions.txt").stat().st_size, 400000)

    def test_saving_again_replaces_the_text_exactly(self):
        self.save(b"first version\nwith two lines\n")
        self.save(b"second")

    def test_an_empty_or_missing_file_saves_nothing(self):
        dest = self.seat / "state" / "brief-instructions.txt"
        for data in (b"", b"  \r\n\t\n"):
            self.src.write_bytes(data)
            with self.assertRaises(ValueError):
                brief.save_text(self.seat, self.src)
            self.assertFalse(dest.exists())
        with self.assertRaises(ValueError):
            brief.save_text(self.seat, self.seat / "absent.txt")
        self.assertFalse(dest.exists())

    def test_the_command_line_saves_and_sets(self):
        self.src.write_bytes(INSTRUCTIONS.encode("utf-8"))
        s = ["--seat", str(self.seat)]
        out = out_of(brief.main, s + ["save", "--file", str(self.src)])
        self.assertIn("Brief for Pat Example", out)
        self.assertEqual(brief.main(s + ["set", "--at", "7:00 AM"]), 0)
        self.assertEqual(brief.main(s + ["set", "--at", "19:00"]), 2)               # no AM or PM
        self.assertEqual(brief.main(s + ["status"]), 0)
        self.assertEqual(brief.main(s + ["due"]), 0)
        self.assertEqual(brief.main(s + ["answer", "keep", "x"]), 2)
        self.assertEqual(brief.main(s + ["answer", "keep", "3"]), 0)
        self.assertEqual(brief.main(s + ["done", "not-a-date"]), 2)
        self.assertEqual(brief.main(s + ["save", "--file", str(self.seat / "absent.txt")]), 2)
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(brief.main(["--seat", d, "status"]), 2)
            self.assertFalse((pathlib.Path(d) / "state").exists())


# ---------------------------------------------------------------- the tick and the sleeper

class WithTheTick(SeatCase):
    def setUp(self):
        super().setUp()
        tick.set_root(self.seat)
        self.now = time.time()

    def set_state(self, **kw):
        brief.configure(self.seat, "7:00 AM", now=self.now - 3 * 86400)
        st = brief.load(self.seat)
        st.update(kw)
        brief.save_state(self.seat, st)

    def hm(self, ts):
        return wakes._dt(ts).strftime("%H:%M")

    def test_begin_prints_the_brief_line_before_the_kit_line(self):
        self.set_state(at=self.hm(self.now - 1800))
        out = out_of(tick.begin).splitlines()
        due = [l for l in out if l.startswith("BRIEF DUE:")]
        self.assertEqual(len(due), 1, out)
        self.assertTrue(out[-1].startswith("KIT: loop steps are in "))

    def test_begin_says_nothing_of_a_brief_when_none_is_set_up(self):
        (self.seat / "state" / "brief.json").unlink(missing_ok=True)
        self.assertFalse([l for l in out_of(tick.begin).splitlines() if l.startswith("BRIEF")])

    def test_stop_holds_the_brief_too(self):
        self.set_state(at=self.hm(self.now - 1800))
        (self.seat / "state" / "STOP").write_text("")
        self.assertEqual(out_of(tick.begin).strip(), "STOP")

    def _fake_sleep(self):
        clock = [self.now]
        orig = tick._loop_holders
        tick._loop_holders = lambda: ([], None)
        try:
            out = out_of(tick.sleep, poll_s=30, now_fn=lambda: clock[0],
                         sleep_fn=lambda s: clock.__setitem__(0, clock[0] + s))
        finally:
            tick._loop_holders = orig
        return out, clock[0] - self.now

    def test_the_sleeper_wakes_at_the_brief_hour(self):
        yesterday = wakes._dt(self.now - 86400).strftime("%Y-%m-%d")
        self.set_state(at=self.hm(self.now + 600), last_date=yesterday, last_slot=self.now - 1200)
        out, slept = self._fake_sleep()
        self.assertTrue(out.startswith("WAKE: check loop tick"), out)
        self.assertLessEqual(slept, 600)
        self.assertGreaterEqual(slept, 120)

    def test_a_brief_already_due_does_not_shorten_the_sleep(self):
        self.set_state(at=self.hm(self.now - 1800))
        out, slept = self._fake_sleep()
        self.assertTrue(out.startswith("WAKE: check loop tick"), out)
        self.assertIn(slept, (1800, 3600))


# ---------------------------------------------------------------- no board, no send

BOARD_TOOLS = re.compile(r"monday[._ ]com|monday_|__create_item|change_item_column_values|create_update|update_items"
                         r"|create_board|board_items", re.I)


class NoBoardNoSend(SeatCase):
    def test_no_kit_script_or_skill_names_a_board_tool(self):
        hits = []
        for p in sorted(list((_helpers.KIT / "scripts").rglob("*.py")) + list((_helpers.KIT / "skills").rglob("*.md"))
                        + list((_helpers.KIT / "templates").rglob("*"))):
            if p.is_file():
                for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                    if BOARD_TOOLS.search(line):
                        hits.append("%s:%d: %s" % (p.relative_to(_helpers.KIT).as_posix(), n, line.strip()))
        self.assertEqual(hits, [], "\n".join(hits))

    def test_brief_py_sends_nothing_itself(self):
        src = (_helpers.KIT / "scripts" / "brief.py").read_text(encoding="utf-8")
        for word in ("subprocess", "urllib", "http.client", "socket", "requests", "os.system", "Popen"):
            self.assertNotIn(word, src)

    def test_every_line_brief_py_prints_about_a_board_says_no_board(self):
        brief.dm_script = lambda: self.seat / "slack_dm.py"
        (self.seat / "slack_dm.py").write_text("# never run\n", encoding="utf-8")
        said = brief.configure(self.seat, "7:00 AM", compare_days=1, now=et(2026, 11, 12, 6, 0))
        said += [brief.due_line(self.seat, now=et(2026, 11, 12, 7, 0))]
        said += self.run_day(et(2026, 11, 12, 7, 0))
        said += brief.answer(self.seat, "keep", 1)
        said += self.run_day(et(2026, 11, 13, 7, 0))
        said += brief.answer(self.seat, "switch", now=et(2026, 11, 13, 8, 0))
        said += self.run_day(et(2026, 11, 14, 7, 0))
        said += brief.status(self.seat, now=et(2026, 11, 14, 8, 0))
        board = [l for l in said if re.search(r"\bboard", l, re.I)]
        self.assertTrue(board)
        for l in board:
            self.assertRegex(l, r"(?i)no board|never .*board|not .*board")

    def test_the_loop_section_puts_delivery_with_the_kit(self):
        loop = (_helpers.KIT / "skills" / "seat-start" / "loop.md").read_text(encoding="utf-8")
        self.assertIn("## The daily brief", loop)
        section = loop.split("## The daily brief", 1)[1].split("\n## ", 1)[0]
        self.assertIn("state/brief-instructions.txt", section)
        self.assertIn("board", section)
        self.assertNotIn("chief-of-staff", section)     # round 1: the brief runs from the instruction file alone
        skill = (_helpers.KIT / "skills" / "seat-start" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("use my brief", skill)
        self.assertIn("brief.py\" save --file", skill)


if __name__ == "__main__":
    unittest.main()
