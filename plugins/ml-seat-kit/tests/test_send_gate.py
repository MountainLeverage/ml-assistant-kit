"""Checks for scripts/send_gate.py and its matcher in hooks/hooks.json. Nothing here can deliver mail: the gate has
no send path at all, and these tests only feed it fake events."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

from tests import _helpers
import send_gate as g

GATE = str(_helpers.SCRIPTS / "send_gate.py")
SENDS = ["mcp__claude_ai_Gmail__send_message", "mcp__claude_ai_Gmail__reply", "mcp__claude_ai_Gmail__forward",
         "mcp__claude_ai_Gmail__send_draft", "mcp__claude_ai_Google_Calendar__respond_to_event",
         "mcp__gmail__gmail_send_message", "mcp__mail__sendMessage", "mcp__outlook__reply_all",
         "mcp__claude_ai_Brain__agent_send", "mcp__x__create_and_send", "mcp__cal__update_rsvp"]
PASSES = ["mcp__claude_ai_Gmail__create_draft", "mcp__claude_ai_Gmail__update_draft",
          "mcp__claude_ai_Gmail__create_reply_draft", "mcp__claude_ai_Gmail__list_replies",
          "mcp__claude_ai_Google_Calendar__get_event_responses"]
NEVER_MATCHED = ["mcp__claude_ai_Gmail__create_draft", "mcp__claude_ai_Gmail__search_threads",
                 "mcp__claude_ai_Gmail__label_thread", "Bash", "Write"]


def ev(tool, cwd):
    return {"session_id": "s", "hook_event_name": "PreToolUse", "cwd": cwd, "tool_name": tool,
            "tool_input": {"to": ["someone@example.invalid"], "subject": "x", "body": "y"}}


class Env:
    """Run with CLAUDE_PROJECT_DIR and the process cwd pointing where we say."""

    def __init__(self, project, cwd):
        self.project, self.cwd = project, cwd

    def __enter__(self):
        self.old_env, self.old_cwd = os.environ.get("CLAUDE_PROJECT_DIR"), os.getcwd()
        if self.project is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = self.project
        os.chdir(self.cwd)

    def __exit__(self, *a):
        os.chdir(self.old_cwd)
        if self.old_env is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = self.old_env


def run_main(stdin_text):
    err = io.StringIO()
    with redirect_stderr(err):
        code = g.main(io.StringIO(stdin_text))
    return code, err.getvalue()


class Decide(unittest.TestCase):
    def test_sends_are_denied(self):
        for t in SENDS:
            deny, why = g.decide({"tool_name": t})
            self.assertTrue(deny, t)
            self.assertTrue(why.startswith("Drafts only:"), t)

    def test_reads_and_drafts_pass(self):
        for t in PASSES:
            self.assertEqual(g.decide({"tool_name": t}), (False, ""), t)

    def test_unknown_shapes_are_denied(self):
        for e in (None, [], "text", {}, {"tool_name": ""}, {"tool_name": 7}, {"tool_name": "mcp__x__frobnicate"}):
            self.assertTrue(g.decide(e)[0], repr(e))

    def test_an_event_with_guests_is_denied(self):
        cal = "mcp__claude_ai_Google_Calendar__create_event"
        for inp in ({"summary": "x", "attendees": ["a@example.invalid"]},
                    {"summary": "x", "attendees": [{"email": "a@example.invalid"}]},
                    {"event": {"guests": "a@example.invalid"}}, {"invitees": ["a@example.invalid"]},
                    {"body": {"participants": [{"email": "a@example.invalid"}]}}):
            deny, why = g.decide({"tool_name": cal, "tool_input": inp})
            self.assertTrue(deny, inp)
            self.assertEqual(why, g.NO_INVITE)
        for bad in (None, "text", ["a"]):                   # an input the gate cannot read: refuse
            self.assertTrue(g.decide({"tool_name": cal, "tool_input": bad})[0], repr(bad))
        self.assertTrue(g.decide({"tool_name": cal})[0])

    def test_an_event_with_no_guests_passes(self):
        for t in ("mcp__claude_ai_Google_Calendar__create_event", "mcp__cal__createEvent", "mcp__cal__quick_add_event"):
            for inp in ({"summary": "Focus block", "start": "2026-11-23T09:00"},
                        {"summary": "x", "attendees": []}, {"summary": "x", "attendees": None}):
                self.assertEqual(g.decide({"tool_name": t, "tool_input": inp}), (False, ""), (t, inp))

    def test_changing_or_removing_an_event_is_denied(self):
        for t in ("mcp__claude_ai_Google_Calendar__update_event", "mcp__claude_ai_Google_Calendar__delete_event",
                  "mcp__cal__move_event", "mcp__cal__patchEvent", "mcp__cal__cancel_meeting",
                  "mcp__cal__invite_to_event", "mcp__cal__add_invitees", "mcp__cal__frobnicate_event"):
            deny, why = g.decide({"tool_name": t, "tool_input": {"event_id": "e1", "summary": "x"}})
            self.assertTrue(deny, t)
            self.assertEqual(why, g.NO_INVITE)

    def test_reading_events_passes(self):
        for t in ("mcp__claude_ai_Google_Calendar__list_events", "mcp__claude_ai_Google_Calendar__get_event",
                  "mcp__cal__search_events", "mcp__cal__find_meeting_times"):
            self.assertEqual(g.decide({"tool_name": t, "tool_input": {"q": "x"}}), (False, ""), t)

    def test_plain_reasons(self):
        self.assertEqual(g.decide({"tool_name": SENDS[0]})[1],
                         "Drafts only: I wrote the draft, you send it yourself from Gmail.")
        self.assertIn("Google Calendar", g.decide({"tool_name": SENDS[4]})[1])


class Hook(unittest.TestCase):
    def setUp(self):
        self.td, self.seat = _helpers.make_seat()
        self.out = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.td.cleanup()
        self.out.cleanup()

    def test_outside_a_seat_does_nothing(self):
        with Env(None, self.out.name):
            for t in SENDS:
                self.assertEqual(run_main(json.dumps(ev(t, self.out.name))), (0, ""))
            self.assertEqual(run_main("not json"), (0, ""))
            self.assertEqual(run_main(""), (0, ""))

    def test_in_a_seat_denies_with_exit_2(self):
        with Env(str(self.seat), str(self.seat)):
            code, err = run_main(json.dumps(ev(SENDS[0], str(self.seat))))
        self.assertEqual(code, 2)
        self.assertIn("Drafts only", err)
        self.assertIn("DENY mcp__claude_ai_Gmail__send_message",
                      (self.seat / ".seat" / "logs" / "send_gate.log").read_text())

    def test_in_a_seat_fails_closed(self):
        with Env(str(self.seat), str(self.seat)):
            for bad in ("not json", "", "[1, 2]", json.dumps({"cwd": str(self.seat)})):
                code, err = run_main(bad)
                self.assertEqual(code, 2, bad)
                self.assertIn("Drafts only", err)

    def test_any_seat_place_counts(self):
        sub = self.seat / "state"
        with Env(None, self.out.name):                     # only the event's cwd is a seat (a subfolder of one)
            self.assertEqual(run_main(json.dumps(ev(SENDS[0], str(sub))))[0], 2)
        with Env(str(self.seat), self.out.name):           # only the project dir is a seat
            self.assertEqual(run_main(json.dumps(ev(SENDS[0], self.out.name)))[0], 2)

    def test_byte_order_mark_is_read(self):
        body = json.dumps(ev(SENDS[0], str(self.seat))).encode("utf-8")
        for raw in (b"\xef\xbb\xbf" + body, body):
            self.assertEqual(json.loads(g.read_event_text(io.BytesIO(raw)))["tool_name"], SENDS[0])
        draft = json.dumps(ev(PASSES[0], str(self.seat))).encode("utf-8")
        with Env(str(self.seat), str(self.seat)):
            self.assertEqual(g.main(io.BytesIO(b"\xef\xbb\xbf" + draft)), 0)

    def test_drafts_pass_in_a_seat(self):
        with Env(str(self.seat), str(self.seat)):
            self.assertEqual(run_main(json.dumps(ev(PASSES[0], str(self.seat)))), (0, ""))

    def test_real_process(self):
        """The hook as Claude Code runs it: a fresh python -I process, JSON on stdin."""
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.seat))
        r = subprocess.run([sys.executable, "-I", GATE], input=json.dumps(ev(SENDS[0], str(self.seat))),
                           capture_output=True, text=True, timeout=60, cwd=str(self.seat), env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Drafts only", r.stderr)
        env["CLAUDE_PROJECT_DIR"] = self.out.name
        r = subprocess.run([sys.executable, "-I", GATE], input=json.dumps(ev(SENDS[0], self.out.name)),
                           capture_output=True, text=True, timeout=60, cwd=self.out.name, env=env)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_probe_sends_nothing(self):
        r = subprocess.run([sys.executable, "-I", GATE, "--probe"], capture_output=True, text=True, timeout=60)
        self.assertTrue(r.stdout.startswith("DENY Drafts only"))


class Matcher(unittest.TestCase):
    def test_gate_matcher(self):
        import seat_setup
        entry = seat_setup.gate_hook(sys.executable, "kit")
        rx = re.compile(entry["matcher"])
        for t in SENDS + ["mcp__claude_ai_Google_Calendar__create_event", "mcp__cal__updateEvent",
                          "mcp__claude_ai_Google_Calendar__delete_event", "mcp__cal__add_invitees",
                          "mcp__cal__cancel_meeting"]:
            self.assertTrue(rx.fullmatch(t) and rx.search(t), t)
        for t in NEVER_MATCHED:
            self.assertFalse(rx.search(t), t)
        self.assertTrue(entry["hooks"][0]["args"][-1].endswith("send_gate.py"))

    def test_plugin_hooks_json_has_no_second_gate(self):
        """The gate is in the seat's settings only; a plugin copy would fire twice in a seat."""
        hooks = json.loads((_helpers.KIT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertEqual(hooks["hooks"], {})


class ExecForm(unittest.TestCase):
    """The hook exactly as the seat's settings hold it, spawned with no shell and a PATH with no Python on it."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        base = os.path.join(self.td.name, "with space")
        self.seat = os.path.join(base, "My Seat")
        os.makedirs(os.path.join(self.seat, ".seat"))
        with open(os.path.join(self.seat, ".seat", "seat.json"), "w", encoding="utf-8") as f:
            f.write("{}")
        self.kit_home = os.path.join(base, "kit home")
        scripts = os.path.join(self.kit_home, "current", "plugins", "ml-seat-kit", "scripts")
        os.makedirs(scripts)
        with open(GATE, "rb") as src, open(os.path.join(scripts, "send_gate.py"), "wb") as dst:
            dst.write(src.read())
        root = os.environ.get("SystemRoot", r"C:\Windows")
        self.env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
        self.env.update(PATH=os.pathsep.join([os.path.join(root, "System32"), root]), CLAUDE_PROJECT_DIR=self.seat)

    def tearDown(self):
        self.td.cleanup()

    def spawn(self, hook):
        return subprocess.run([hook["command"]] + hook["args"], input=json.dumps(ev(SENDS[0], self.seat)),
                              capture_output=True, text=True, timeout=60, cwd=self.seat, env=self.env)

    def test_absolute_python_with_spaces_blocks_without_python_on_path(self):
        import seat_setup
        hook = seat_setup.gate_hook(sys.executable, self.kit_home)["hooks"][0]
        self.assertEqual((hook["onFailure"], hook["args"][0]), ("block", "-I"))
        self.assertTrue(os.path.isabs(hook["command"]) and os.path.isfile(hook["command"]))
        r = self.spawn(hook)
        self.assertEqual(r.returncode, 2)
        self.assertTrue(r.stderr.startswith("Drafts only:"), r.stderr)
        with open(os.path.join(self.seat, ".seat", "logs", "send_gate.log"), encoding="utf-8") as f:
            self.assertIn("DENY " + SENDS[0], f.read())

    def test_a_missing_python_cannot_start(self):
        """What onFailure "block" turns into a block: the saved interpreter is gone, so the hook cannot start."""
        import seat_setup
        hook = seat_setup.gate_hook(os.path.join(self.td.name, "gone", "python.exe"), self.kit_home)["hooks"][0]
        with self.assertRaises(OSError):
            self.spawn(hook)


# The Slack connector's tools as the connector really exposes them (0.1.8 round 1), sorted by what each one DOES, not
# by its name. A write is anything other people can see or that changes Slack: a message, a scheduled message, a
# draft, a file upload (both of its steps), a reaction, a canvas, a list, a list row or comment, a new channel.
SLACK = "mcp__claude_ai_Slack__"
SLACK_WRITES = ["slack_send_message", "slack_send_message_draft", "slack_schedule_message",
                "slack_get_file_upload_url", "slack_complete_file_upload", "slack_add_reaction",
                "slack_create_canvas", "slack_update_canvas", "slack_create_conversation", "slack_create_list",
                "slack_update_list", "slack_add_list_record", "slack_update_list_record", "slack_add_list_comment",
                "slack_update_list_comment"]
SLACK_READS = ["slack_read_channel", "slack_read_thread", "slack_read_canvas", "slack_read_file", "slack_read_list",
               "slack_read_list_comments", "slack_read_user_profile", "slack_get_reactions",
               "slack_list_channel_members", "slack_list_user_channels", "slack_search_channels",
               "slack_search_emojis", "slack_search_public", "slack_search_public_and_private", "slack_search_users"]


class SlackConnector(unittest.TestCase):
    def test_every_slack_write_is_refused_seen_by_the_matcher_and_denied(self):
        import seat_setup
        self.assertEqual(sorted(g.SLACK_WRITES), sorted(SLACK_WRITES))
        for name in SLACK_WRITES:
            tool = SLACK + name
            with self.subTest(tool=tool):
                deny, why = g.decide({"tool_name": tool, "tool_input": {}})
                self.assertTrue(deny)
                self.assertIn("Slack", why)
                self.assertTrue(re.fullmatch(seat_setup.GATE_MATCHER, tool))
                self.assertIn(tool, seat_setup.DENY)

    def test_read_tools_stay_allowed(self):
        import seat_setup
        for name in SLACK_READS:
            tool = SLACK + name
            with self.subTest(tool=tool):
                self.assertEqual(g.decide({"tool_name": tool, "tool_input": {}}), (False, ""))
                self.assertNotIn(tool, seat_setup.DENY)
                self.assertFalse(any(name in w for w in g.SLACK_WRITES))

    def test_an_unknown_slack_connector_tool_fails_closed(self):
        """Carried fix (0.1.9): a Slack connector tool in neither list (one the connector adds later) is seen by the
        matcher and refused, whatever its verb says. Its read tools are the only ones that pass."""
        import seat_setup
        self.assertEqual(sorted(g.SLACK_READS), sorted(SLACK_READS))
        for name in ("slack_update_message", "slack_create_reminder", "slack_delete_message", "slack_set_status",
                     "slack_list_and_post"):
            for server in ("mcp__claude_ai_Slack__", "mcp__slack__", "mcp__SLACK__", "mcp__Team_sLaCk__"):
                tool = server + name
                with self.subTest(tool=tool):
                    deny, why = g.decide({"tool_name": tool, "tool_input": {}})
                    self.assertTrue(deny)
                    self.assertEqual(why, g.NO_SLACK)
                    self.assertTrue(re.fullmatch(seat_setup.GATE_MATCHER, tool))
        for name in SLACK_READS:
            self.assertTrue(re.fullmatch(seat_setup.GATE_MATCHER, SLACK + name))    # seen, and let through
            self.assertEqual(g.decide({"tool_name": SLACK + name, "tool_input": {}}), (False, ""))

    def test_a_seat_set_up_before_0_1_9_gets_the_new_matcher_in_its_settings(self):
        """Fix round 2 (Guardian minor 2): the fail-closed rule reaches a seat that already has a gate hook. Setup,
        which every start runs, replaces the kit's own gate entry and keeps the person's hooks."""
        import pathlib
        import seat_setup as s
        unknown = SLACK + "slack_create_reminder"
        old = ("mcp__.*([Ss]end|SEND|[Rr]eply|REPLY|[Ff]orward|FORWARD|[Rr]espond|RESPOND|[Rr]svp|RSVP|[Ee]vent|EVENT"
               "|[Ii]nvit|INVIT|[Mm]eeting|MEETING|[Aa]ppointment|APPOINTMENT|" + "|".join(SLACK_WRITES) + ").*")
        self.assertIsNone(re.fullmatch(old, unknown), "the 0.1.8 matcher never showed the gate this tool")
        with tempfile.TemporaryDirectory() as td:
            seat, kh = pathlib.Path(td) / "seat", pathlib.Path(td) / "seat-kit"
            (seat / ".claude").mkdir(parents=True)
            gate = s.gate_hook(sys.executable, kh)
            theirs = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo hi"}]}
            path = seat / ".claude" / "settings.json"
            path.write_text(json.dumps({"permissions": {"deny": list(s.DENY)},
                                        "hooks": {"PreToolUse": [dict(gate, matcher=old), theirs]}}), encoding="utf-8")
            self.assertEqual(s.write_settings(seat, gate), "written")
            pre = json.loads(path.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
            self.assertEqual(pre, [theirs, gate])                           # one gate entry, the new one
            self.assertTrue(re.fullmatch(pre[1]["matcher"], unknown))

    def test_a_slack_named_tool_of_another_connector_is_not_the_slack_connector(self):
        import seat_setup
        tool = "mcp__claude_ai_Notes__slack_channel_history"
        self.assertIsNone(re.fullmatch(seat_setup.GATE_MATCHER, tool))


if __name__ == "__main__":
    unittest.main()
