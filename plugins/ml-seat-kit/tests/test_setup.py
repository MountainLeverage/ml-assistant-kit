"""Checks for scripts/seat_setup.py. Everything happens in temp folders; `claude` is faked, no shortcut is made."""
import argparse
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import _helpers
import seat_common
import seat_setup as s


def args(tmp, ask=False):
    return argparse.Namespace(claude="claude", kit_home=str(tmp / "kit"), seat_home=str(tmp / "seats"),
                              desktop=str(tmp / "no-desktop"), ask=ask, no_plugin=True, no_tests=True)


class Setup(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = _helpers.real(self.td)
        (self.tmp / "kit").mkdir()
        self.orig_tick = s.dry_tick
        s.dry_tick = lambda seat: (True, "FREE: test")
        os.environ["SEAT_ANSWERS"] = "Pat|Juniper|Lee Park, Sam Ortiz"

    def tearDown(self):
        s.dry_tick = self.orig_tick
        os.environ.pop("SEAT_ANSWERS", None)
        self.td.cleanup()

    def run_setup(self, ask=False):
        buf = io.StringIO()
        with redirect_stdout(buf):
            seat, cfg = s.setup_seat(args(self.tmp, ask))
        return seat, cfg, buf.getvalue()

    def test_first_run_makes_the_seat(self):
        seat, cfg, out = self.run_setup()
        self.assertEqual(seat, self.tmp / "seats" / "Juniper")
        self.assertTrue((seat / ".seat" / "seat.json").is_file())
        self.assertEqual((cfg["person_name"], cfg["seat_name"], cfg["leadership"]), ("Pat", "Juniper", ["Lee Park", "Sam Ortiz"]))
        for rel in ("state/open-items.md", "state/corrections.md", "state/senders.md", "state/decisions.md",
                    "state/ledger.jsonl", "state/wakes.jsonl", "CLAUDE.md", ".claude/settings.json"):
            self.assertTrue((seat / rel).is_file(), rel)
        md = (seat / "CLAUDE.md").read_text()
        self.assertIn("# Juniper, Pat's assistant", md)
        self.assertIn("Lee Park, Sam Ortiz", md)
        self.assertNotIn("{{", md)
        self.assertEqual((self.tmp / "kit" / "last-seat.txt").read_text().strip(), "Juniper|Juniper")
        self.assertIn("Step 5 of 6: setting up your assistant's folder ... ", out)
        self.assertIn("What only you can do", out)

    def test_a_setup_on_python_3_9_writes_the_same_files(self):
        """Path.write_text knows `newline` only from Python 3.10 on. A Mac with only Apple's own tools has 3.9."""
        def files():
            seat, _, _ = self.run_setup()
            seat, _, _ = self.run_setup(ask=True)                # a repeat also writes the names again
            return {rel: (seat / rel).read_bytes() for rel in ("CLAUDE.md", ".claude/settings.json", "state/senders.md",
                                                               "state/open-items.md")}
        now = files()

        def write_text_3_9(self, data, encoding=None, errors=None):
            with self.open(mode="w", encoding=encoding, errors=errors) as f:
                return f.write(data)
        self.td.cleanup()
        self.td = tempfile.TemporaryDirectory()
        self.tmp = _helpers.real(self.td)
        (self.tmp / "kit").mkdir()
        with mock.patch.object(pathlib.Path, "write_text", write_text_3_9):
            then = files()
        self.assertEqual(set(now), set(then))
        for rel in now:
            self.assertNotIn(b"\r\n", then[rel], rel)
        for rel in ("CLAUDE.md", "state/senders.md", "state/open-items.md"):     # settings.json names the temp folder
            self.assertEqual(now[rel], then[rel], rel)

    def test_settings_hold_deny_rules_and_the_gate_only(self):
        seat, _, _ = self.run_setup()
        data = json.loads((seat / ".claude" / "settings.json").read_text())
        self.assertEqual(set(data), {"permissions", "hooks"})
        self.assertEqual(set(data["permissions"]), {"deny"})
        self.assertIn("mcp__claude_ai_Gmail__send_message", data["permissions"]["deny"])
        self.assertFalse((seat / ".claude" / "settings.local.json").exists())
        (entry,) = data["hooks"]["PreToolUse"]
        hook = entry["hooks"][0]
        self.assertEqual(hook["command"], s.long_path(sys.executable))   # the Python setup ran with
        self.assertEqual(hook["onFailure"], "block")
        self.assertEqual(pathlib.Path(hook["args"][1]),
                         (self.tmp / "kit").resolve() / "current/plugins/ml-seat-kit/scripts/send_gate.py")

    def test_gate_is_replaced_not_doubled_and_her_hooks_stay(self):
        seat, _, _ = self.run_setup()
        p = seat / ".claude" / "settings.json"
        data = json.loads(p.read_text())
        old = data["hooks"]["PreToolUse"][0]
        old["hooks"][0]["command"] = "C:\\old\\python.exe"                    # a Python that has since moved
        hers = {"matcher": "Bash", "hooks": [{"type": "command", "command": "her-check"}]}
        data["hooks"]["PreToolUse"].insert(0, hers)
        p.write_text(json.dumps(data))
        self.run_setup()
        pre = json.loads(p.read_text())["hooks"]["PreToolUse"]
        self.assertEqual(pre[0], hers)
        self.assertEqual(len(pre), 2)
        self.assertEqual(pre[1]["hooks"][0]["command"], s.long_path(sys.executable))
        _, _, out = self.run_setup()
        done = out.split("done (", 1)[1].split("What only you can do", 1)[0]   # push 2: the checklist names settings
        self.assertNotIn("settings", done)                                     # third run: nothing to change

    def test_unreadable_settings_stop_setup(self):
        seat, _, _ = self.run_setup()
        (seat / ".claude" / "settings.json").write_text("{ not json")
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(s.Stop) as cm:
                s.setup_seat(args(self.tmp))
        self.assertIn("send gate could not be put in place", str(cm.exception))

    def test_existing_settings_keep_her_entries(self):
        seat, _, _ = self.run_setup()
        p = seat / ".claude" / "settings.json"
        p.write_text(json.dumps({"permissions": {"allow": ["mcp__her__own_rule"], "deny": ["x"]}, "model": "m"}))
        self.run_setup()
        data = json.loads(p.read_text())
        self.assertEqual(data["permissions"]["allow"], ["mcp__her__own_rule"])   # hers, untouched
        self.assertEqual(data["model"], "m")
        self.assertIn("x", data["permissions"]["deny"])
        self.assertIn("mcp__claude_ai_Google_Calendar__respond_to_event", data["permissions"]["deny"])

    def test_second_run_overwrites_nothing_of_hers(self):
        seat, _, _ = self.run_setup()
        mine = {"state/ledger.jsonl": '{"thread":"t1"}\n', "state/open-items.md": "# mine\n- 1. keep me\n",
                "state/corrections.md": "my rules", "state/senders.md": "my senders",
                "state/decisions.md": "my decisions", "state/wakes.jsonl": '{"op":"add"}\n',
                "CLAUDE.md": "my own CLAUDE.md, edited"}
        for rel, text in mine.items():
            (seat / rel).write_text(text)
        os.environ["SEAT_ANSWERS"] = "Someone|Else|Nobody"     # must NOT be asked again
        seat2, cfg, out = self.run_setup()
        self.assertEqual(seat2, seat)
        self.assertEqual(cfg["seat_name"], "Juniper")
        for rel, text in mine.items():
            self.assertEqual((seat / rel).read_text(), text, rel)
        self.assertNotIn("Three quick questions", out)
        self.assertEqual(len(s.find_seats(self.tmp / "seats")), 1)

    def test_ask_again_updates_only_the_about_block(self):
        seat, _, _ = self.run_setup()
        md = seat / "CLAUDE.md"
        md.write_text(md.read_text() + "\n## Her own section\nkeep this\n")
        os.environ["SEAT_ANSWERS"] = "|| Ana Ruiz"           # name skipped: keep it; new leadership
        seat2, cfg, _ = self.run_setup(ask=True)
        self.assertEqual(seat2, seat)
        self.assertEqual((cfg["person_name"], cfg["seat_name"], cfg["leadership"]), ("Pat", "Juniper", ["Ana Ruiz"]))
        text = md.read_text()
        self.assertIn("Ana Ruiz", text)
        self.assertNotIn("Lee Park", text)
        self.assertIn("keep this", text)

    def test_skipped_answers_give_a_working_seat(self):
        os.environ["SEAT_ANSWERS"] = "||"
        seat, cfg, _ = self.run_setup()
        self.assertEqual(seat.name, "Assistant")
        md = (seat / "CLAUDE.md").read_text()
        self.assertIn("# Assistant, your assistant", md)
        self.assertNotIn("{{", md)

    def test_names_are_cleaned(self):
        os.environ["SEAT_ANSWERS"] = 'Pat|..\\Evil/"Name"|'
        seat, cfg, _ = self.run_setup()
        self.assertEqual(seat.parent, self.tmp / "seats")
        self.assertEqual(cfg["seat_name"], "EvilName")

    def test_failed_self_tests_stop_setup(self):
        orig = s.run_self_tests
        s.run_self_tests = lambda *a: (False, "FAILED (failures=1)")
        a = args(self.tmp)
        a.no_tests = False
        try:
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(s.Stop) as cm:
                    s.setup_seat(a)
        finally:
            s.run_self_tests = orig
        self.assertIn("Stopped at step 5", str(cm.exception))


class Plugin(unittest.TestCase):
    def fake(self, responses):
        calls = []

        def _claude(claude, *a, timeout=180):
            calls.append(" ".join(a))
            for key, val in responses.items():
                if " ".join(a).startswith(key):
                    return val
            return 0, ""
        return calls, _claude

    def test_first_time_adds_and_installs(self):
        calls, f = self.fake({"plugin marketplace list": (0, "[]"), "plugin list": (0, "[]")})
        orig, s._claude = s._claude, f
        try:
            with redirect_stdout(io.StringIO()) as out:
                s.ensure_plugin("claude", "C:\\kit-home")
        finally:
            s._claude = orig
        self.assertTrue(calls[1].startswith("plugin marketplace add ") and calls[1].endswith("current --scope user"))
        self.assertEqual(calls[3], "plugin install ml-seat-kit@seat-kit --scope user")
        self.assertIn("done (installed", out.getvalue())

    def test_later_runs_update(self):
        calls, f = self.fake({"plugin marketplace list": (0, '[{"name": "seat-kit"}]'),
                              "plugin list": (0, '[{"id": "ml-seat-kit@seat-kit"}]')})
        orig, s._claude = s._claude, f
        try:
            with redirect_stdout(io.StringIO()):
                s.ensure_plugin("claude", "kit")
        finally:
            s._claude = orig
        self.assertEqual(calls, ["plugin marketplace list --json", "plugin marketplace update seat-kit",
                                 "plugin list --json", "plugin update ml-seat-kit@seat-kit"])

    def test_a_failure_stops_with_a_plain_line(self):
        calls, f = self.fake({"plugin marketplace list": (124, "timed out after 180 s")})
        orig, s._claude = s._claude, f
        try:
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(s.Stop) as cm:
                    s.ensure_plugin("claude", "kit")
        finally:
            s._claude = orig
        self.assertTrue(str(cm.exception).startswith("Stopped at step 4: "))
        self.assertIn("What to do:", str(cm.exception))


class UnlistableFolder(unittest.TestCase):
    """Round 6 (guardian minor 6): a desktop or Startup folder that is there but cannot be listed never stops a start.
    The shortcut steps are best effort, so they give their existing "not made" or "could not be checked" answer."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = _helpers.real(self.td)
        self.folder = self.tmp / "desk"
        self.folder.mkdir()
        self.kh = self.tmp / "kit"
        self.kh.mkdir()
        (self.kh / s.START_FILE).write_text("# the kit's start file\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def unlistable(self):
        def refuse(path):
            raise PermissionError(13, "Access is denied", str(path))
        return mock.patch.object(pathlib.Path, "iterdir", refuse)

    def test_make_shortcut_says_not_made(self):
        with self.unlistable():
            ok, msg, lnk = s.make_shortcut(self.folder, "Max", self.kh, self.tmp, sys.executable)
        self.assertEqual((ok, lnk), (False, None))
        self.assertEqual(msg, "not made (the desktop folder could not be read (PermissionError))")

    def test_make_shortcut_with_its_shortcut_there_says_could_not_be_checked(self):
        (self.folder / "Max.lnk").write_bytes(b"made up")
        with self.unlistable():
            ok, msg, lnk = s.make_shortcut(self.folder, "Max", self.kh, self.tmp, sys.executable, where="Startup")
        self.assertEqual((ok, lnk), (None, self.folder / "Max.lnk"))
        self.assertEqual(msg, "could not be checked (the Startup folder could not be read (PermissionError))")
        self.assertEqual((self.folder / "Max.lnk").read_bytes(), b"made up")

    def test_signin_shortcut_gone_decides_nothing(self):
        with self.unlistable():
            self.assertIs(s.signin_shortcut_gone(self.folder, "Max", self.kh), False)


class RenamedAssistantShortcuts(unittest.TestCase):
    """0.1.9 push 2 (Guardian minor 2): under 0.1.8 a renamed assistant got a second kit shortcut beside its first.
    0.1.9 makes no NEW duplicate (the old one takes the new name), and removes nothing: a duplicate already made under
    0.1.8 stays. The shortcut reads and writes are stand-ins here; tests/test_start.py makes real ones."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = _helpers.real(self.td)
        self.desk = self.tmp / "desk"
        self.kh = self.tmp / "kit"
        self.seat = self.tmp / "seats" / "Maple"
        self.py = self.tmp / "py" / "python.exe"
        for d in (self.desk, self.kh, self.seat, self.py.parent):
            d.mkdir(parents=True)
        self.py.write_bytes(b"")
        (self.kh / s.START_FILE).write_text("# the kit's start file\n", encoding="utf-8")

    def tearDown(self):
        self.td.cleanup()

    def kit_lnk(self, name):
        lnk = self.desk / name
        lnk.write_bytes(b"made up")
        return (lnk, str(self.py), "", '-I "%s"' % (self.kh / s.START_FILE), str(self.seat))

    def make(self, found):
        with mock.patch.object(s, "read_lnks", return_value=(found, None)), \
                mock.patch.object(s, "_write_lnk", return_value=None) as wrote, \
                mock.patch.object(s.os, "rename") as renamed, mock.patch.object(s.os, "remove") as removed:
            ok, msg, lnk = s.make_shortcut(self.desk, "Maple", self.kh, self.seat, str(self.py))
        return ok, msg, lnk, wrote, renamed, removed

    def test_a_duplicate_made_under_0_1_8_stays(self):
        found = [self.kit_lnk("Juniper.lnk"), self.kit_lnk("Maple.lnk")]
        ok, msg, lnk, wrote, renamed, removed = self.make(found)
        self.assertEqual((ok, msg, lnk), (True, "already there", self.desk / "Maple.lnk"))
        self.assertEqual(sorted(p.name for p in self.desk.iterdir()), ["Juniper.lnk", "Maple.lnk"])
        renamed.assert_not_called()
        removed.assert_not_called()
        wrote.assert_not_called()

    def test_a_rename_makes_no_new_duplicate(self):
        found = [self.kit_lnk("Juniper.lnk")]
        ok, msg, lnk, wrote, renamed, removed = self.make(found)
        self.assertEqual((ok, lnk), (True, self.desk / "Maple.lnk"))
        self.assertEqual(msg, "%s renamed to Maple.lnk" % (self.desk / "Juniper.lnk"))
        renamed.assert_called_once_with(str(self.desk / "Juniper.lnk"), str(self.desk / "Maple.lnk"))
        wrote.assert_not_called()                                   # no second shortcut is written
        removed.assert_not_called()


class FirstInstallWords(unittest.TestCase):
    """0.1.9: the words a tester's first install (a clean Teams account, Windows) found wrong."""
    SKILL = _helpers.KIT / "skills" / "seat-start" / "SKILL.md"
    ONE_OPTION = "the one Gmail connector option that allows creating labels"

    def test_the_gmail_ask_is_the_one_label_option(self):
        """The assistant asked the person to turn on every Gmail connector option; only the one that allows creating
        labels was needed. The first-run steps, the printed checklist and the hand test ask for that one option by
        what it does, and never for every option."""
        skill = self.SKILL.read_text(encoding="utf-8").split("## First run", 1)[1].split("\n## ", 1)[0]
        hand = (_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8").split("\n7. ", 1)[1].split("\n8. ", 1)[0]
        for name, text in (("SKILL.md first run", skill), ("CHECKLIST", s.CHECKLIST), ("HAND_TEST 7", hand)):
            flat = " ".join(text.split())
            with self.subTest(name):
                self.assertIn(self.ONE_OPTION, flat)
                self.assertNotRegex(flat, r"(?i)(enable|turn on|allow) (everything|all\b)")
        flat = " ".join(skill.split())
        self.assertIn("never for every option", flat)               # least access, said to the assistant in words
        items = flat.split("1. **Connectors.**", 1)[1].split("3. **Backup folder.**", 1)[0]
        self.assertEqual(items.count(self.ONE_OPTION), 2)         # the connectors check and the labels item

    # 0.1.9 push 2: the ONE text that may name Run as administrator. A fallback for a double-click that shows nothing,
    # the first time only, never a normal step; it says why. HAND_TEST item 4 and README carry it, word for word.
    FALLBACK = ("If a plain double-click of Assistant.cmd shows nothing, the first time only: right-click it and choose "
                "Run as administrator. If Windows then asks for another account's password, stop there and ask "
                "whoever gave you the kit. When your assistant opens, close it, and from then on start it from its "
                "desktop shortcut as usual. This is a fallback, never the normal way: an assistant started from that "
                "window runs with full rights on this PC.")

    def test_no_text_tells_anyone_to_run_as_administrator_but_the_one_fallback(self):
        """A tester's first install ran Assistant.cmd only after Run as administrator. Nothing the kit does on a first
        run needs it (every install and write is for the user only), and an elevated launcher opens an elevated
        assistant. So no text a person or a tester follows tells them to run anything as administrator, and the
        launchers say nothing about elevation, except FALLBACK, exactly (push 2: the tester's first plain
        double-click showed nothing and the cause is not known). README records the finding; it is not a step text."""
        rx = re.compile(r"(?i)\bas\s+(an\s+)?administrator\b|\brun\s*as\s+admin|\brunas\b|\belevat")
        files = [p for p in _helpers.KIT.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                 and "tests" not in p.relative_to(_helpers.KIT).parts and p.name != "README.md"
                 and p.suffix.lower() in (".md", ".py", ".cmd", ".ps1", ".yaml", ".json")]
        self.assertGreater(len(files), 20)
        for p in files:
            with self.subTest(p.relative_to(_helpers.KIT).as_posix()):
                flat = " ".join(p.read_text(encoding="utf-8").split())
                self.assertIsNone(rx.search(flat.replace(self.FALLBACK, "")))
                if p.name != "HAND_TEST.md":
                    self.assertNotIn(self.FALLBACK, flat)
        hand = " ".join((_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8").split())
        self.assertEqual(hand.count(self.FALLBACK), 1)
        item4 = hand.split(" 4. ", 1)[1].split(" 5. ", 1)[0]
        self.assertIn(self.FALLBACK, item4)                         # a condition inside the first-start item
        self.assertFalse(item4.startswith("If a plain double-click"))   # never the step itself
        readme = " ".join((_helpers.KIT / "README.md").read_text(encoding="utf-8").split())
        self.assertEqual(readme.count(self.FALLBACK), 1)

    ALSO_SENDS = "also allows sending email"

    def test_the_label_option_says_it_also_allows_sending_and_what_blocks_it(self):
        """0.1.9 push 2 (B3 and C): a tester found that the Gmail connector option that allows creating labels ALSO
        allows sending email; there is no labels-only option. Each text that asks for it says so plainly, and says
        what keeps the assistant from sending: the kit's settings in its folder (the send gate and its deny rules),
        which do not reach anywhere else the connector is on."""
        skill = self.SKILL.read_text(encoding="utf-8").split("## First run", 1)[1].split("\n## ", 1)[0]
        hand = (_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8").split("\n7. ", 1)[1].split("\n8. ", 1)[0]
        for name, text in (("SKILL.md first run", skill), ("CHECKLIST", s.CHECKLIST), ("HAND_TEST 7", hand)):
            flat = " ".join(text.split())
            with self.subTest(name):
                self.assertIn(self.ALSO_SENDS, flat)
                self.assertIn("claude.ai", flat)                    # where the kit's block does not reach
                self.assertIn("kit's settings", flat)               # the block is the kit's settings, not a promise
        self.assertIn("there is no option for labels alone", " ".join(skill.split()))

    def test_the_block_the_texts_name_is_real(self):
        """What the texts promise, checked against the kit's settings: each Gmail send tool the kit names is a deny
        rule, is seen by the send gate's matcher, and is refused by the gate in a seat; the label and read tools the
        kit names are none of these. (Tool names only as the kit already names them; none is invented here.)"""
        import send_gate
        sends = [d for d in s.DENY if d.startswith("mcp__claude_ai_Gmail__")]
        self.assertEqual(sorted(t.rsplit("__", 1)[1] for t in sends),
                         ["forward", "reply", "reply_all", "send_draft", "send_message"])
        for tool in sends:
            with self.subTest(tool):
                self.assertTrue(re.fullmatch(s.GATE_MATCHER, tool))
                self.assertEqual(send_gate.decide({"tool_name": tool, "tool_input": {}})[0], True)
        for tool in ("mcp__claude_ai_Gmail__label_thread", "mcp__claude_ai_Gmail__search_threads",
                     "mcp__claude_ai_Gmail__create_draft"):
            with self.subTest(tool):
                self.assertNotIn(tool, s.DENY)
                self.assertIsNone(re.fullmatch(s.GATE_MATCHER, tool))


def tree(folder):
    """{relative path: bytes, or None for a folder} under folder."""
    return {p.relative_to(folder).as_posix(): (None if p.is_dir() else p.read_bytes())
            for p in sorted(pathlib.Path(folder).rglob("*"))}


class OnAMac(unittest.TestCase):
    """0.1.10 (items 7 and 8): on a Mac (sys.platform faked; the folders are this system's), first setup makes no
    desktop shortcut and never asks Windows for a Desktop or Startup folder; it says how to open the assistant from
    Terminal. Start at sign-in is refused before anything is read or written."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.tmp = _helpers.real(self.td)
        (self.tmp / "kit").mkdir()
        (self.tmp / "kit" / "python.txt").write_text(sys.executable + "\n", encoding="utf-8")
        self.saved = (s.dry_tick, s.make_shortcut, s.desktop_folder, s.startup_folder, s.read_lnks)
        s.dry_tick = lambda seat: (True, "FREE: test")

        def refuse(*a, **k):
            raise AssertionError("a Mac has no Windows shortcut or Startup folder")
        s.make_shortcut = s.desktop_folder = s.startup_folder = s.read_lnks = refuse
        os.environ["SEAT_ANSWERS"] = "Pat|Juniper|Lee Park"
        p = mock.patch.object(sys, "platform", "darwin")
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        s.dry_tick, s.make_shortcut, s.desktop_folder, s.startup_folder, s.read_lnks = self.saved
        os.environ.pop("SEAT_ANSWERS", None)
        self.td.cleanup()

    def test_first_setup_makes_no_shortcut_and_says_terminal(self):
        a = args(self.tmp)
        a.startup = None
        buf = io.StringIO()
        with redirect_stdout(buf):
            seat, cfg = s.setup_seat(a)
        out = buf.getvalue()
        self.assertTrue((seat / ".seat" / "seat.json").is_file())
        self.assertIn("desktop shortcut not made (a Mac has no desktop shortcut from the kit in this version)", out)
        self.assertIn("   To open your assistant next time, open Terminal, type sh and a space, drag the "
                      "Assistant.command you downloaded into the Terminal window, and press Return.", out)
        self.assertNotIn("Command Prompt", out)
        self.assertIsNone(cfg.get("shortcut"))
        self.assertIsNone(cfg["start_line"])
        (self.tmp / "kit" / "Assistant.command").write_bytes(b"#!/bin/bash\n")     # the Mac launcher's copy (run 2)
        with redirect_stdout(io.StringIO()) as buf:
            seat, cfg = s.setup_seat(a)
        self.assertEqual(cfg["start_line"], 'sh "%s"' % (self.tmp / "kit" / "Assistant.command"))
        self.assertIn("   To open your assistant next time, open Terminal, type this line and press Return:\n      %s"
                      % cfg["start_line"], buf.getvalue())

    def test_a_seat_copied_from_windows_with_start_at_sign_in_makes_nothing(self):
        a = args(self.tmp)
        a.startup = None
        with redirect_stdout(io.StringIO()):
            seat, cfg = s.setup_seat(a)
        cfg["start_at_signin"] = True
        seat_common.save_config(seat, cfg)
        with redirect_stdout(io.StringIO()):
            s.setup_seat(a)                                    # the refuse() stand-ins raise if anything is asked

    def test_start_at_sign_in_is_refused_and_nothing_is_read_or_written(self):
        a = args(self.tmp)
        a.startup = None
        with redirect_stdout(io.StringIO()):
            seat, _ = s.setup_seat(a)
        before = tree(self.tmp)
        for what in ("on", "off"):
            with self.subTest(what):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = s.main(["signin", what, "--seat", str(seat), "--startup", str(self.tmp / "startup")])
                self.assertEqual(rc, 1)
                self.assertEqual(buf.getvalue().strip(), s.MAC_SIGNIN_REFUSED)
                self.assertEqual(tree(self.tmp), before)
        self.assertEqual(s.MAC_SIGNIN_REFUSED, "Not done: starting your assistant when you sign in is only on Windows "
                                               "in this version of the kit, so nothing was changed.")


class Marker(unittest.TestCase):
    def test_marker_is_what_the_gate_reads(self):
        import send_gate
        self.assertEqual(pathlib.Path(send_gate.MARKER), seat_common.MARKER)


if __name__ == "__main__":
    unittest.main()
