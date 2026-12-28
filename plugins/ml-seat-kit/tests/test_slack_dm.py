"""Checks for the assistant's own Slack bot (scripts/slack_dm.py, docs/), ported from 0.2.0 onto 0.1.7 in 0.1.8.

Never calls real Slack: every call goes to a fake server on 127.0.0.1 started here, or to a closed local port. Only
the HTTP call is faked; every command runs through the real functions. After each case the whole temp folder is
searched for the token: it may be in .seat/slack_bot.json and nowhere else, and in nothing printed.

Also here, so the other test files stay as they are: the token file's deny rules against 0.1.7's settings layering
(a new seat, a seat made by 0.1.7, a first adopt, a folder adopted with 0.1.7, undo), the backup, remove, the send
gate, and the words in the skill, loop.md and the docs."""
import base64
import contextlib
import fnmatch
import hashlib
import http.server
import io
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import unittest
import unittest.mock
import urllib.parse

from tests import _helpers
from tests.test_adopt import AdoptBase, HER_SETTINGS, listing
from tests import test_remove
import backup
import seat_setup as s
import send_gate
import slack_dm as dm

TOKEN = "xoxb-" + "1111111111-2222222222-" + "q7Wz9kLm3Np5Rt8VxYb2Cd4F"
OWNER = "U0OWNER123"
BOT = "U0BOT45678"
DM_CHANNEL = "D0DMCHAN99"
WIN = sys.platform == "win32"
SKILL = _helpers.KIT / "skills" / "seat-start" / "SKILL.md"
LOOP = _helpers.KIT / "skills" / "seat-start" / "loop.md"
DOCS = _helpers.KIT / "docs"


class FakeSlack:
    """A local stand-in for slack.com/api. answers: {method: dict | "hang"}; calls: [(method, auth, fields)]."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                fields = dict(urllib.parse.parse_qsl(self.rfile.read(n).decode("utf-8")))
                method = self.path.rsplit("/", 1)[-1]
                fake.calls.append((method, self.headers.get("Authorization"), fields))
                ans = fake.answers.get(method, {"ok": False, "error": "unknown_method"})
                if callable(ans):
                    ans = ans(fields)
                if ans == "hang":
                    fake.release.wait(5)
                    return
                body = json.dumps(ans).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.release = threading.Event()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


def closed_port_url():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return "http://127.0.0.1:%d" % port


OK_SEND = {"conversations.open": {"ok": True, "channel": {"id": DM_CHANNEL}},
           "chat.postMessage": {"ok": True, "channel": DM_CHANNEL, "ts": "1.2"}}
OK_AUTH = {"auth.test": {"ok": True, "user_id": BOT, "bot_id": "B0BOT"}}
OK_SETUP = dict(OK_AUTH, **OK_SEND)        # round 2: set-token sends its one fixed DM before it saves anything
WELCOME = "Your assistant's bot is set up. Notes from your assistant arrive here."


def assert_paste_words(case, text, name=""):
    """The paste words at the token prompt (0.1.9, a tester's first install: right-click and Ctrl+V did not paste
    there; only Shift+Insert did). Ctrl+V and right-click are named only as keys that may not paste, never as the way
    to paste."""
    flat = " ".join(text.split())
    case.assertNotRegex(flat, r"(?i)right-click to paste", name)
    for m in re.finditer(r"(?i)ctrl\s*[+-]\s*v", flat):
        case.assertRegex(flat[m.start():m.start() + 40], r"(?i)^ctrl\+v (may not|did not) paste", name)
SETUP_IN = TOKEN + "\nyes\n"               # guardian G1: the token, then the person's typed yes (the DM arrived)
SETUP_CALLS = ["auth.test", "conversations.open", "chat.postMessage"]


class Base(unittest.TestCase):
    def setUp(self):
        self.td, self.seat = _helpers.make_seat(name="Juniper")
        self.root = _helpers.real(self.td)     # the seat's own spelling: TEMP may be 8.3 short form (0.1.8 build)
        self.servers = []
        self.outputs = []
        (self.seat / ".claude").mkdir()        # a seat as setup leaves it: the bot's rules are in its settings
        (self.seat / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": s.DENY}}),
                                                             encoding="utf-8")

    def tearDown(self):
        try:
            self.assert_no_leak()
        finally:
            for srv in self.servers:
                srv.close()
            self.td.cleanup()

    def fake(self, answers):
        srv = FakeSlack(answers)
        self.servers.append(srv)
        return srv

    def run_main(self, args, stdin_text="", api=None, timeout=3):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = dm.main(["--seat", str(self.seat)] + args, stdin=io.StringIO(stdin_text),
                           api=api or closed_port_url(), timeout=timeout)
        self.outputs += [out.getvalue(), err.getvalue()]
        return code, out.getvalue().strip(), err.getvalue()

    def write_bot(self, token=TOKEN):
        dm.save_bot(self.seat, {"token": token, "bot_user_id": BOT, "owner_user_id": OWNER, "date": "2026-11-23"})

    def assert_no_leak(self):
        """The token is in nothing printed, and in no file at all: since 0.1.8 round 1 the token file holds only the
        Windows-locked blob, so even .seat/slack_bot.json never holds "xoxb-" or the token."""
        for text in self.outputs:
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(TOKEN[5:], text)
        for p in self.root.rglob("*"):
            if p.is_file():
                data = scan_bytes(p)
                self.assertNotIn(TOKEN[5:].encode(), data, str(p.relative_to(self.root)))
                self.assertNotIn(LEAK, data.lower(), str(p.relative_to(self.root)))


LEAK = b"xoxb-"     # with the dash: "-" is not in the base64 alphabet, so a locked blob can never hold it by chance


def scan_bytes(p):
    """A file's bytes for the leak scans, with the locked blob's value left out (guardian G2). Even left in, the blob
    could not match LEAK by chance (LeakScan below runs 2,000 random blobs); a plain "token" key is still scanned."""
    data = p.read_bytes()
    if p.name.startswith(dm.TOKEN_FILE.name):
        try:
            bot = json.loads(data.decode("utf-8"))
            if isinstance(bot, dict):
                for key in ("bot_dpapi", "token_dpapi"):
                    bot.pop(key, None)
                data = json.dumps(bot).encode("utf-8")
        except ValueError:
            pass
    return data


class LeakScan(unittest.TestCase):
    """Guardian G2: the leak scans look for "xoxb-". A base64 blob is made only of A to Z, a to z, 0 to 9, "+", "/"
    and "=", so "-" never appears in one and the scan cannot match a blob by chance. Shown over 2,000 random blobs of
    a locked token's size."""

    def test_xoxb_dash_never_appears_in_random_base64(self):
        alphabet = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=")
        self.assertNotIn(ord("-"), alphabet)
        for n in range(2000):
            enc = base64.b64encode(os.urandom(200 + n % 300))
            self.assertLessEqual(set(enc), alphabet)
            self.assertNotIn(LEAK, enc.lower())


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class SetToken(Base):
    def test_from_stdin_checks_once_and_writes_the_one_file(self):
        srv = self.fake(OK_SETUP)
        code, out, err = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("BOT SET UP"), out)
        self.assertEqual([c[0] for c in srv.calls], SETUP_CALLS)
        self.assertEqual(srv.calls[0][1], "Bearer " + TOKEN)
        bot = json.loads((self.seat / dm.TOKEN_FILE).read_text(encoding="utf-8"))
        self.assertEqual(set(bot), {"bot_dpapi", "bot_user_id", "owner_user_id", "date"})
        self.assertEqual((bot["bot_user_id"], bot["owner_user_id"]), (BOT, OWNER))
        locked = json.loads(dm.unprotect(base64.b64decode(bot["bot_dpapi"])).decode("utf-8"))
        self.assertEqual(locked, {"token": TOKEN, "owner_user_id": OWNER, "bot_user_id": BOT})

    def test_a_token_as_an_argument_is_refused(self):
        srv = self.fake(OK_AUTH)
        for args in (["set-token", "--owner", OWNER, TOKEN], ["set-token", "--owner=" + OWNER, "--token=" + TOKEN],
                     ["set-token", "--owner", TOKEN], ["send", TOKEN], [TOKEN]):
            code, out, _ = self.run_main(args, api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, args)
            self.assertIn("never put the token on a command line", out)
        self.assertEqual(srv.calls, [])
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())

    def test_a_token_as_an_argument_is_refused_by_the_real_command(self):
        r = subprocess.run([sys.executable, "-I", str(_helpers.SCRIPTS / "slack_dm.py"), "--seat", str(self.seat),
                            "set-token", "--owner", OWNER, TOKEN], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        self.outputs += [r.stdout, r.stderr]
        self.assertEqual(r.returncode, dm.REFUSED_ARG)
        self.assertIn("never put the token on a command line", r.stdout)
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())

    def test_a_token_as_an_argument_is_refused_even_outside_a_seat(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = dm.main(["--seat", str(self.root / "nowhere"), "set-token", TOKEN], stdin=io.StringIO(""))
        self.outputs += [out.getvalue()]
        self.assertEqual(code, dm.REFUSED_ARG)

    def test_wrong_shapes_are_refused_without_a_call(self):
        srv = self.fake(OK_AUTH)
        for token in ("xoxp-" + TOKEN[5:], "not-a-token", ""):
            code, out, _ = self.run_main(["set-token", "--owner", OWNER], token + "\n", api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, token)
            self.assertIn("Nothing was saved", out)
        for owner in ("C0CHANNEL1", "u0lower12", "U1", "#general"):
            code, _, _ = self.run_main(["set-token", "--owner", owner], TOKEN + "\n", api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, owner)
        self.assertEqual(srv.calls, [])
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())

    def test_a_refused_or_unreachable_check_saves_nothing(self):
        srv = self.fake({"auth.test": {"ok": False, "error": "invalid_auth"}})
        code, out, _ = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, dm.BAD_TOKEN)
        self.assertIn("invalid_auth", out)
        code, out, _ = self.run_main(["set-token", "--owner", OWNER], TOKEN + "\n")
        self.assertEqual(code, dm.UNREACHABLE)
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class Send(Base):
    def test_sends_to_the_pinned_owner_only(self):
        self.write_bot()
        srv = self.fake(OK_SEND)
        code, out, _ = self.run_main(["send"], "Morning note: 3 drafts ready.", api=srv.url)
        self.assertEqual(code, dm.SENT, out)
        self.assertTrue(out.startswith("SENT"))
        self.assertEqual([c[0] for c in srv.calls], ["conversations.open", "chat.postMessage"])
        self.assertEqual(srv.calls[0][2], {"users": OWNER})
        self.assertEqual(srv.calls[1][2], {"channel": DM_CHANNEL, "text": "Morning note: 3 drafts ready."})

    def test_from_a_file_relative_to_the_seat(self):
        self.write_bot()
        (self.seat / ".cache").mkdir()
        (self.seat / ".cache" / "slack-note.md").write_text("Afternoon sweep: nothing needs you.", encoding="utf-8")
        srv = self.fake(OK_SEND)
        code, out, _ = self.run_main(["send", "--file", ".cache/slack-note.md"], api=srv.url)
        self.assertEqual(code, dm.SENT, out)
        self.assertEqual(srv.calls[1][2]["text"], "Afternoon sweep: nothing needs you.")

    def test_there_is_no_way_to_name_another_target(self):
        self.write_bot()
        srv = self.fake(OK_SEND)
        for args in (["send", "--channel", "C0GENERAL1"], ["send", "--to", "U0SOMEONE1"], ["send", "--user=U0SOMEONE1"],
                     ["send", "--users", "U0SOMEONE1"], ["send", "C0GENERAL1"], ["send", "--owner", "U0SOMEONE1"]):
            code, out, _ = self.run_main(args, "hello", api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, args)
            self.assertNotIn("SOMEONE", out)
        self.assertEqual(srv.calls, [])
        self.assertEqual(dm.COMMANDS["send"], {"--file"})

    def test_a_non_dm_channel_from_slack_is_not_posted_to(self):
        self.write_bot()
        srv = self.fake({"conversations.open": {"ok": True, "channel": {"id": "C0GENERAL1"}},
                         "chat.postMessage": {"ok": True}})
        code, out, _ = self.run_main(["send"], "hello", api=srv.url)
        self.assertEqual(code, dm.SLACK_SAID)
        self.assertEqual([c[0] for c in srv.calls], ["conversations.open"])

    def test_a_refused_token_falls_back(self):
        self.write_bot()
        for err in ("invalid_auth", "token_revoked", "account_inactive"):
            srv = self.fake({"conversations.open": {"ok": False, "error": err}})
            code, out, _ = self.run_main(["send"], "hello", api=srv.url)
            self.assertEqual(code, dm.BAD_TOKEN, err)
            self.assertTrue(out.startswith("BOT REFUSED"), out)
            self.assertIn(err, out)
            self.assertIn("in this chat", out)

    def test_an_unreachable_slack_falls_back(self):
        self.write_bot()
        code, out, _ = self.run_main(["send"], "hello")
        self.assertEqual(code, dm.UNREACHABLE)
        self.assertTrue(out.startswith("SLACK UNREACHABLE"), out)
        self.assertIn("in this chat", out)

    def test_a_silent_slack_times_out_once(self):
        self.write_bot()
        srv = self.fake({"conversations.open": "hang"})
        code, out, _ = self.run_main(["send"], "hello", api=srv.url, timeout=0.5)
        self.assertEqual(code, dm.UNREACHABLE)
        self.assertEqual(len(srv.calls), 1)                              # one try, no retry

    def test_slack_error_text_is_never_echoed_raw(self):
        self.write_bot()
        srv = self.fake({"conversations.open": {"ok": False, "error": "bad " + TOKEN}})
        code, out, _ = self.run_main(["send"], "hello", api=srv.url)
        self.assertEqual(code, dm.SLACK_SAID)
        self.assertIn("SLACK SAID unknown", out)

    def test_an_empty_note_is_refused(self):
        self.write_bot()
        srv = self.fake(OK_SEND)
        code, _, _ = self.run_main(["send"], "  \n", api=srv.url)
        self.assertEqual(code, dm.REFUSED_ARG)
        self.assertEqual(srv.calls, [])

    def test_the_token_file_or_the_token_itself_is_never_sent(self):
        """Even to the owner: a note that is the token file, or holds the token, is refused before any call."""
        self.write_bot()
        srv = self.fake(OK_SEND)
        for args, text in ((["send", "--file", ".seat/slack_bot.json"], ""),
                           (["send", "--file", str(self.seat / ".seat" / "slack_bot.json")], ""),
                           (["send"], "here it is: " + TOKEN)):
            code, out, _ = self.run_main(args, text, api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, args)
            self.assertIn("Nothing was sent", out)
        self.assertEqual(srv.calls, [])

    def test_only_slack_or_a_loopback_fake(self):
        self.assertEqual(dm.API, "https://slack.com/api")
        for bad in ("https://slack.com.example.invalid/api", "http://slack.com/api", "https://example.invalid",
                    "http://127.0.0.1.example.invalid:80", "http://localhost:80"):
            with self.assertRaises(dm.Refused):
                dm.check_api(bad)


class NoBotFallback(Base):
    """With no bot set up nothing breaks and nothing waits: every command answers at once, with no network call, and
    send says to tell the person in the chat as before (the send gate refuses posting through the Slack connector)."""

    def test_every_command_answers_at_once_with_no_call(self):
        srv = self.fake(OK_SEND)
        (self.seat / ".cache").mkdir()
        (self.seat / ".cache" / "slack-note.md").write_text("2 drafts are ready for you.", encoding="utf-8")
        t0 = time.monotonic()
        code, out, _ = self.run_main(["send", "--file", ".cache/slack-note.md"], api=srv.url)
        self.assertEqual(code, dm.NO_BOT)
        self.assertTrue(out.startswith("NO BOT"), out)
        self.assertIn("in this chat", out)
        self.assertNotIn("connector", out)
        code, out, _ = self.run_main(["send"], "hello", api=srv.url)
        self.assertEqual(code, dm.NO_BOT)
        code, out, _ = self.run_main(["status"], api=srv.url)
        self.assertEqual(code, dm.NO_BOT)
        self.assertTrue(out.startswith("NO BOT"))
        code, out, _ = self.run_main(["fallback-line"], api=srv.url)
        self.assertEqual(code, 0)
        self.assertIn("set up my bot" if WIN else "only on Windows", out)    # 0.1.10: a Mac is never offered the bot
        self.assertLess(time.monotonic() - t0, 5)
        self.assertEqual(srv.calls, [])
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())
        self.assertEqual((self.seat / ".cache" / "slack-note.md").read_text(encoding="utf-8"),
                         "2 drafts are ready for you.")      # the note is still there to say in the chat

    def test_the_real_command_with_no_bot_exits_3_without_the_network(self):
        r = subprocess.run([sys.executable, "-I", str(_helpers.SCRIPTS / "slack_dm.py"), "--seat", str(self.seat),
                            "send"], input="hello", capture_output=True, text=True, timeout=60)
        self.outputs += [r.stdout, r.stderr]
        self.assertEqual(r.returncode, dm.NO_BOT, r.stdout + r.stderr)
        self.assertTrue(r.stdout.startswith("NO BOT"), r.stdout)
        self.assertEqual(r.stderr, "")

    def test_loop_md_falls_back_to_the_chat(self):
        text = LOOP.read_text(encoding="utf-8")
        sec = text.split("## Notes to the person in Slack", 1)[1].split("\n## ", 1)[0]
        self.assertIn('slack_dm.py" send --file .cache/slack-note.md', sec)
        self.assertIn("SENT", sec)
        self.assertIn("fallback-line", sec)
        self.assertIn("in this chat", sec)
        self.assertNotIn("post the note through the Slack connector", sec)
        flat = " ".join(sec.split())                     # round 3: once per seat with no bot, once a day when broken
        self.assertIn("With no bot set up it comes once, ever", flat)
        self.assertIn("at most once a day", flat)


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class NeverShown(Base):
    """The token appears in no output, log, file, argv or environment variable, across set-token, send, status and an
    error. Only the HTTP call is faked."""

    def test_in_process_across_every_command_and_an_error(self):
        env_before = dict(os.environ)
        srv = self.fake(dict(OK_AUTH, **OK_SEND))
        code, _, _ = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, 0)
        code, _, _ = self.run_main(["send"], "a note", api=srv.url)
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(["status"], api=srv.url)
        self.assertEqual(code, 0)
        code, out, _ = self.run_main(["setup-line", "--owner", OWNER], api=srv.url)
        self.assertEqual(code, 0)
        bad = self.fake({"conversations.open": {"ok": False, "error": "token_revoked"}})
        code, _, _ = self.run_main(["send"], "a note", api=bad.url)
        self.assertEqual(code, dm.BAD_TOKEN)
        code, _, _ = self.run_main(["send"], "a note")                    # unreachable
        self.assertEqual(code, dm.UNREACHABLE)
        real_call = dm.call

        def boom(*a, **k):
            raise RuntimeError("the HTTP call failed holding " + TOKEN)
        dm.call = boom
        try:
            code, out, _ = self.run_main(["send"], "a note", api=srv.url)
        finally:
            dm.call = real_call
        self.assertEqual(code, dm.SLACK_SAID)
        self.assertIn("(RuntimeError)", out)
        for method, auth, fields in srv.calls + bad.calls:
            self.assertNotIn(TOKEN, json.dumps(fields))                # only ever in the Authorization header
        self.assertEqual(dict(os.environ), env_before)
        self.assertFalse(any(TOKEN[5:] in v for v in os.environ.values()))
        self.assertEqual(sorted(p.relative_to(self.seat).as_posix() for p in self.seat.rglob("*") if p.is_file()),
                         [".claude/settings.json", ".seat/.gitignore", ".seat/seat.json",
                          ".seat/slack_bot.json"])     # no log, no state, no copy (settings: the seat's own)

    def test_in_a_real_process_the_token_goes_in_on_stdin_only(self):
        """set-token, send and status each run as their own Python process, the token piped on stdin: it is in no argv,
        no child environment, and nothing the process printed."""
        srv = self.fake(dict(OK_AUTH, **OK_SEND))
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import slack_dm; "
                "raise SystemExit(slack_dm.main(sys.argv[3:], api=sys.argv[2]))")
        env = {k: v for k, v in os.environ.items() if TOKEN[5:] not in v}
        for args, stdin in ((["set-token", "--owner", OWNER], SETUP_IN), (["send"], "a note"), (["status"], "")):
            argv = [sys.executable, "-I", "-c", code, str(_helpers.SCRIPTS), srv.url, "--seat", str(self.seat)] + args
            self.assertFalse(any(TOKEN[5:] in a for a in argv))
            r = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=60, env=env)
            self.outputs += [r.stdout, r.stderr]
            self.assertEqual(r.returncode, 0, args + [r.stdout, r.stderr])
        self.assertEqual([c[0] for c in srv.calls], SETUP_CALLS + ["conversations.open", "chat.postMessage"])
        self.assertFalse(any(TOKEN[5:] in v for v in env.values()))

    def test_the_hidden_prompt_is_used_at_a_console(self):
        """At a real console the token is read with getpass (nothing echoed), never with input()."""
        srv = self.fake(OK_SETUP)
        asked = []

        class Console(io.StringIO):
            def isatty(self):
                return True
        real = dm.getpass.getpass
        dm.getpass.getpass = lambda prompt="": (asked.append(prompt), TOKEN)[1]
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                line = dm.set_token(self.seat, OWNER, stdin=Console("yes\n"), api=srv.url)   # the typed yes
        finally:
            dm.getpass.getpass = real
        self.outputs += [line, err.getvalue()] + asked
        self.assertEqual(len(asked), 1)
        self.assertIn("hidden", asked[0])
        # 0.1.9, a tester's first install: right-click and Ctrl+V did not paste at this prompt; only Shift+Insert did
        self.assertIn("Shift+Insert", asked[0])
        assert_paste_words(self, asked[0])
        self.assertTrue(line.startswith("BOT SET UP"))

    def test_a_token_that_is_not_a_bot_token_says_shift_insert(self):
        """Round 3 (guardian minor 2): on the classic console Ctrl+V can arrive as a control character, so a good
        token reads as "not a bot token". 0.1.9 (a tester's first install): right-click did not paste either, so the
        refusal tells the person to paste with Shift+Insert."""
        for given in ("\x16", "not-a-token", "xoxp-1111111111-2222222222"):
            with self.subTest(given=given):
                with self.assertRaises(dm.Refused) as cm:
                    dm.set_token(self.seat, OWNER, stdin=io.StringIO(given + "\n"), api="http://127.0.0.1:9")
                self.assertEqual(cm.exception.code, dm.REFUSED_ARG)
                self.assertIn("Shift+Insert", cm.exception.line)
                assert_paste_words(self, cm.exception.line)
                self.assertIn("Nothing was saved", cm.exception.line)
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())

    def test_no_token_given_says_how_to_paste(self):
        """0.1.9 (a tester's first install): a paste that did nothing leaves an empty line. The refusal says to run the
        line again and paste with Shift+Insert, and that nothing was saved."""
        with self.assertRaises(dm.Refused) as cm:
            dm.set_token(self.seat, OWNER, stdin=io.StringIO("\n"), api="http://127.0.0.1:9")
        self.assertEqual(cm.exception.code, dm.REFUSED_ARG)
        self.assertTrue(cm.exception.line.startswith("REFUSED: no token was given. Nothing was saved."))
        self.assertIn("Shift+Insert", cm.exception.line)
        assert_paste_words(self, cm.exception.line)
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class StatusAndLines(Base):
    def test_status_never_shows_the_token(self):
        code, out, _ = self.run_main(["status"])
        self.assertEqual(code, dm.NO_BOT)
        self.assertTrue(out.startswith("NO BOT"))
        self.write_bot()
        code, out, _ = self.run_main(["status"])
        self.assertEqual(code, 0)
        self.assertIn(BOT, out)
        self.assertIn(OWNER, out)

    def test_with_no_bot_the_line_comes_once_per_seat_ever(self):
        """Round 3 (guardian minor 3): a seat that never set up a bot hears "set up my bot" ONCE, never again, not
        even on a later day."""
        code, first, _ = self.run_main(["fallback-line"])
        self.assertEqual(code, 0)
        self.assertIn("only in this window", first)
        self.assertIn("set up my bot", first)
        _, second, _ = self.run_main(["fallback-line"])
        self.assertEqual(second, "")
        self.assertEqual(dm.fallback_line(self.seat), "")
        for later in ("2099-01-01", "2099-01-02", "2100-06-30"):                      # later days: still never
            self.assertEqual(dm.fallback_line(self.seat, today=later), "", later)

    def test_a_set_up_bot_that_fails_says_it_once_a_day(self):
        """Round 3: a bot that was set up and then fails keeps the at-most-once-a-day line (HAND_TEST 37)."""
        self.write_bot()
        self.assertIn("set it up again", dm.fallback_line(self.seat, today="2099-01-02"))
        self.assertEqual(dm.fallback_line(self.seat, today="2099-01-02"), "")
        self.assertIn("set it up again", dm.fallback_line(self.seat, today="2099-01-03"))   # a new day says it again
        self.assertEqual(dm.fallback_line(self.seat, today="2099-01-03"), "")

    def test_the_no_bot_line_said_today_does_not_hide_a_broken_bots_line(self):
        """Round 3: the no-bot line was said; the same day a bot is set up and fails: its own line still comes."""
        self.assertIn("set up my bot", dm.fallback_line(self.seat, today="2099-01-04"))
        self.write_bot()
        self.assertIn("set it up again", dm.fallback_line(self.seat, today="2099-01-04"))
        self.assertEqual(dm.fallback_line(self.seat, today="2099-01-04"), "")

    def test_setup_line_is_for_a_command_prompt_and_carries_no_token(self):
        code, out, _ = self.run_main(["setup-line", "--owner", OWNER])
        self.assertEqual(code, 0)
        self.assertIn("set-token --owner %s" % OWNER, out)
        self.assertIn('--seat "%s"' % self.seat.resolve(), out)
        self.assertNotIn("xox", out)
        code, _, _ = self.run_main(["setup-line", "--owner", "C0CHANNEL1"])
        self.assertEqual(code, dm.REFUSED_ARG)


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class TokenAtRest(Base):
    """Round 1 (HIGH): the token is locked at rest with Windows DPAPI (CurrentUser scope), so an ordinary read, copy,
    search, zip or git add of the seat folder never sees it. One layer: the person's own Windows session can still
    unlock it on purpose."""

    def set_token(self):
        srv = self.fake(OK_SETUP)
        code, out, _ = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, 0, out)

    def files_holding(self, needle):
        return [p for p in self.root.rglob("*") if p.is_file() and needle in scan_bytes(p).lower()]

    def test_after_set_token_no_file_in_the_seat_holds_the_token(self):
        self.set_token()
        self.assertTrue((self.seat / dm.TOKEN_FILE).is_file())
        self.assertEqual(self.files_holding(LEAK), [])
        self.assertEqual(self.files_holding(TOKEN[5:].lower().encode("ascii")), [])
        self.assertEqual((self.seat / ".seat" / ".gitignore").read_bytes(), b"*\n")

    def test_a_recursive_grep_of_the_seat_finds_nothing(self):
        self.set_token()
        grep = shutil.which("grep")
        if grep:
            r = subprocess.run([grep, "-rni", "-e", "xoxb-", str(self.seat)], capture_output=True, timeout=60)
            self.assertEqual((r.returncode, r.stdout), (1, b""))
        self.assertEqual(self.files_holding(LEAK), [])

    def test_send_still_works_and_the_token_is_unlocked_only_for_the_call(self):
        self.write_bot()
        srv = self.fake(OK_SEND)
        code, out, _ = self.run_main(["send"], "hello", api=srv.url)
        self.assertEqual(code, 0, out)
        self.assertEqual([c[1] for c in srv.calls], ["Bearer " + TOKEN] * 2)

    def test_the_blob_opens_only_with_the_kits_entropy_and_current_user_scope(self):
        blob = dm.protect(TOKEN.encode("ascii"))
        self.assertNotIn(TOKEN.encode("ascii"), blob)
        self.assertEqual(dm.unprotect(blob), TOKEN.encode("ascii"))
        for wrong in (b"another program's entropy", b""):
            with self.assertRaises(OSError):
                dm.unprotect(blob, entropy=wrong)
        self.assertEqual(dm.DPAPI_FLAGS, 0x1)       # UI forbidden only: never the local-machine scope (0x4)

    def test_a_file_that_does_not_unlock_fails_closed_and_sends_nothing(self):
        """A copy on another PC or for another Windows user: DPAPI cannot unlock it. Named, and nothing is sent."""
        self.write_bot()
        p = self.seat / dm.TOKEN_FILE
        bot = json.loads(p.read_text(encoding="utf-8"))
        blob = bytearray(base64.b64decode(bot["bot_dpapi"]))
        blob[-1] ^= 0xFF
        bot["bot_dpapi"] = base64.b64encode(bytes(blob)).decode("ascii")
        p.write_text(json.dumps(bot), encoding="utf-8")
        srv = self.fake(OK_SEND)
        for args in (["send"], ["status"]):
            code, out, _ = self.run_main(args, "hello", api=srv.url)
            self.assertEqual(code, dm.NO_BOT, args)
            self.assertTrue(out.startswith("BOT KEY LOCKED:"), out)
            self.assertIn("set up my bot", out)
        self.assertEqual(srv.calls, [])

    def test_the_old_plain_form_is_refused_and_set_token_saves_it_locked(self):
        p = self.seat / dm.TOKEN_FILE
        p.write_text(json.dumps({"token": TOKEN, "bot_user_id": BOT, "owner_user_id": OWNER}), encoding="utf-8")
        srv = self.fake(dict(OK_AUTH, **OK_SEND))
        code, out, _ = self.run_main(["send"], "hello", api=srv.url)
        self.assertEqual(code, dm.NO_BOT)
        self.assertIn("set up my bot", out)
        self.assertEqual(srv.calls, [])
        code, out, _ = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, 0, out)
        self.assertNotIn(LEAK, p.read_bytes().lower())

    def test_a_failed_replace_leaves_no_new_file_and_it_never_held_the_token(self):
        seen, real = [], dm.os.replace

        def fail(src, dst):
            seen.append(pathlib.Path(src).read_bytes())
            raise OSError("the disk said no")
        dm.os.replace = fail
        try:
            with self.assertRaises(OSError):
                self.write_bot()
        finally:
            dm.os.replace = real
        self.assertEqual(len(seen), 3)                      # it tries three times, 0.1.11
        self.assertFalse([tried for tried in seen if LEAK in tried.lower()])
        self.assertEqual(sorted(p.name for p in (self.seat / ".seat").iterdir()), [".gitignore", "seat.json"])

    def test_the_token_never_goes_through_a_child_process_or_the_environment(self):
        src = (_helpers.SCRIPTS / "slack_dm.py").read_text(encoding="utf-8")
        for word in ("subprocess", "os.environ", "putenv", "os.system"):
            self.assertNotIn(word, src)
        for word in ("CryptProtectData", "CryptUnprotectData"):
            self.assertIn(word, src)


class BotOnAMac(Base):
    """0.1.10: the assistant's own Slack bot is not in the Mac kit (its key is locked with Windows' own lock). On a Mac
    (sys.platform faked), "set up my bot" (setup-line and set-token) is refused FIRST: before its rules are checked,
    before the token is asked for or read, before any Slack call and before any write. The token offered on stdin is
    this file's made-up one, and it is never read."""

    def tree(self):
        return {p.relative_to(self.root).as_posix(): (None if p.is_dir() else p.read_bytes())
                for p in sorted(self.root.rglob("*"))}

    def test_set_up_my_bot_is_refused_before_anything(self):
        srv = self.fake(OK_AUTH)
        for settings in ("with the rules", "without them"):
            if settings == "without them":
                (self.seat / ".claude" / "settings.json").write_text('{"permissions": {"deny": []}}', encoding="utf-8")
            before = self.tree()
            for args in (["setup-line", "--owner", OWNER], ["set-token", "--owner", OWNER]):
                with self.subTest(settings=settings, command=args[0]):
                    stdin = io.StringIO(TOKEN + "\nyes\n")
                    out, err = io.StringIO(), io.StringIO()
                    with unittest.mock.patch.object(sys, "platform", "darwin"), contextlib.redirect_stdout(out), \
                            contextlib.redirect_stderr(err):
                        code = dm.main(["--seat", str(self.seat)] + args, stdin=stdin, api=srv.url, timeout=3)
                    self.outputs += [out.getvalue(), err.getvalue()]
                    self.assertEqual(code, dm.REFUSED_ARG)
                    self.assertEqual(out.getvalue().strip(), dm.MAC_REFUSED)
                    self.assertEqual(err.getvalue(), "")                        # no prompt, no question
                    self.assertEqual(stdin.tell(), 0)                           # the token was never read
                    self.assertEqual(self.tree(), before)                       # nothing written anywhere
        self.assertEqual(srv.calls, [])                                         # no Slack call
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())
        self.assertEqual(dm.MAC_REFUSED, "REFUSED: the assistant's own Slack bot is only on Windows in this version of "
                                         "the kit (its key is kept with a Windows lock). Nothing was asked for or "
                                         "saved; notes stay in the chat.")

    def test_the_fallback_line_never_offers_the_bot_on_a_mac(self):
        """0.1.10 (item 10): the line said when a note stays in the chat does not invite "set up my bot" on a Mac,
        where that is refused; it is said once per seat, and a bot file left from a Windows copy changes nothing."""
        with unittest.mock.patch.object(sys, "platform", "darwin"):
            first = dm.fallback_line(self.seat, today="2099-01-02")
            self.assertEqual(first, dm.FALLBACK_LINE_MAC)
            self.assertNotIn("set up my bot", first)
            self.assertNotIn("set it up", first)
            for later in ("2099-01-02", "2099-01-03"):
                self.assertEqual(dm.fallback_line(self.seat, today=later), "", later)
            (self.seat / dm.TOKEN_FILE).parent.mkdir(exist_ok=True)
            (self.seat / dm.TOKEN_FILE).write_bytes(b"not a real key")         # a folder copied from a PC
            self.assertEqual(dm.fallback_line(self.seat, today="2099-01-04"), "")


@unittest.skipUnless(WIN, "on a Mac, set up my bot is refused before its rules are checked (BotOnAMac)")
class BotNeedsTheRules(Base):
    """Round 1 (MEDIUM): "set up my bot" in a folder whose settings lack the bot's deny rules (one adopted with 0.1.7)
    refuses, saves nothing, calls nothing, and names the one step that adds the rules."""

    def old_settings(self, adopted):
        old = [d for d in s.DENY if d not in s.BOT_DENY]
        (self.seat / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": old}}),
                                                             encoding="utf-8")
        if adopted:
            cfg = json.loads((self.seat / ".seat" / "seat.json").read_text(encoding="utf-8"))
            cfg["adopted"] = {"date": "2026-11-20", "backup": "x"}
            (self.seat / ".seat" / "seat.json").write_text(json.dumps(cfg), encoding="utf-8")

    def test_setup_line_and_set_token_refuse_in_a_folder_adopted_with_017(self):
        self.old_settings(adopted=True)
        srv = self.fake(OK_AUTH)
        for args, stdin in ((["setup-line", "--owner", OWNER], ""), (["set-token", "--owner", OWNER], TOKEN + "\n")):
            code, out, _ = self.run_main(args, stdin, api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, out)
            self.assertIn('Assistant.cmd adopt "%s"' % self.seat.resolve(), out)
            self.assertNotIn("set-token --owner", out)
        self.assertEqual(srv.calls, [])
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())

    def test_a_first_install_seat_without_them_is_told_to_start_from_its_shortcut(self):
        self.old_settings(adopted=False)
        code, out, _ = self.run_main(["setup-line", "--owner", OWNER])
        self.assertEqual(code, dm.REFUSED_ARG, out)
        self.assertIn("desktop shortcut", out)

    def test_no_settings_file_at_all_is_refused_too(self):
        (self.seat / ".claude" / "settings.json").unlink()
        code, out, _ = self.run_main(["setup-line", "--owner", OWNER])
        self.assertEqual(code, dm.REFUSED_ARG, out)

    def test_with_the_rules_the_line_is_given(self):
        code, out, _ = self.run_main(["setup-line", "--owner", OWNER])
        self.assertEqual(code, 0, out)
        self.assertTrue(out.endswith("set-token --owner " + OWNER), out)


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class OwnerLocked(Base):
    """Round 2 (MEDIUM): the owner is locked WITH the token, in one DPAPI-locked JSON. send and status take the owner
    only from the unlocked form. The plain copy beside it is never trusted: when it differs, BOT OWNER CHANGED and
    nothing is sent. A file in round 1's form (only the token locked) is refused like the old plain one."""

    def edit_file(self, **changes):
        p = self.seat / dm.TOKEN_FILE
        bot = json.loads(p.read_text(encoding="utf-8"))
        for k, v in changes.items():
            if v is None:
                bot.pop(k, None)
            else:
                bot[k] = v
        p.write_text(json.dumps(bot), encoding="utf-8")

    def assert_refused_everywhere(self, starts, srv):
        for args in (["send"], ["status"]):
            code, out, _ = self.run_main(args, "hello", api=srv.url)
            self.assertEqual(code, dm.NO_BOT, args)
            self.assertTrue(out.startswith(starts), out)
            self.assertIn("set up my bot", out)
            self.assertNotIn("U0OTHER999", out)
        self.assertEqual(srv.calls, [])

    def test_the_owner_is_inside_the_lock(self):
        self.write_bot()
        bot = json.loads((self.seat / dm.TOKEN_FILE).read_text(encoding="utf-8"))
        self.assertNotIn("token_dpapi", bot)
        locked = json.loads(dm.unprotect(base64.b64decode(bot["bot_dpapi"])).decode("utf-8"))
        self.assertEqual(locked["owner_user_id"], OWNER)
        self.assertEqual(locked["token"], TOKEN)

    def test_an_edited_plain_owner_never_gets_the_dm(self):
        self.write_bot()
        self.edit_file(owner_user_id="U0OTHER999")
        srv = self.fake(OK_SEND)
        self.assert_refused_everywhere("BOT OWNER CHANGED:", srv)
        self.assertFalse(any("U0OTHER999" in json.dumps(c[2]) for c in srv.calls))

    def test_a_removed_plain_owner_is_refused_too(self):
        self.write_bot()
        self.edit_file(owner_user_id=None)
        self.assert_refused_everywhere("BOT OWNER CHANGED:", self.fake(OK_SEND))

    def test_status_shows_the_locked_owner(self):
        self.write_bot()
        code, out, _ = self.run_main(["status"])
        self.assertEqual(code, 0, out)
        self.assertIn(OWNER, out)
        self.assertIn(BOT, out)

    def test_an_edited_locked_blob_does_not_unlock_and_sends_nothing(self):
        self.write_bot()
        bot = json.loads((self.seat / dm.TOKEN_FILE).read_text(encoding="utf-8"))
        blob = bytearray(base64.b64decode(bot["bot_dpapi"]))
        blob[len(blob) // 2] ^= 0x01
        self.edit_file(bot_dpapi=base64.b64encode(bytes(blob)).decode("ascii"))
        self.assert_refused_everywhere("BOT KEY LOCKED:", self.fake(OK_SEND))

    def test_a_lock_holding_the_token_alone_or_a_bad_owner_does_not_unlock(self):
        """A round 1 blob moved under the new key, or a locked owner that is not a user id: BOT KEY LOCKED."""
        self.write_bot()
        for inner in (TOKEN.encode("ascii"),
                      json.dumps({"token": TOKEN, "owner_user_id": "C0GENERAL1", "bot_user_id": BOT}).encode("utf-8"),
                      json.dumps({"token": "not-a-token", "owner_user_id": OWNER, "bot_user_id": BOT}).encode("utf-8")):
            self.edit_file(bot_dpapi=base64.b64encode(dm.protect(inner)).decode("ascii"))
            self.assert_refused_everywhere("BOT KEY LOCKED:", self.fake(OK_SEND))

    def test_round_1s_form_with_the_owner_outside_the_lock_is_refused(self):
        p = self.seat / dm.TOKEN_FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"token_dpapi": base64.b64encode(dm.protect(TOKEN.encode("ascii"))).decode("ascii"),
                                 "bot_user_id": BOT, "owner_user_id": OWNER, "date": "2026-12-08"}),
                     encoding="utf-8")
        srv = self.fake(OK_SEND)
        for args in (["send"], ["status"]):
            code, out, _ = self.run_main(args, "hello", api=srv.url)
            self.assertEqual(code, dm.NO_BOT, args)
            self.assertTrue(out.startswith("NO BOT: the bot's file is in an old form."), out)
            self.assertIn("set up my bot", out)
        self.assertEqual(srv.calls, [])


@unittest.skipUnless(WIN, "the bot's file is locked with Windows DPAPI")
class FirstMessage(Base):
    """Round 2 (MEDIUM, reshaped by guardian G1): set-token sends ONE fixed DM to the owner, then asks the person at
    the prompt whether it arrived, and saves only on a typed yes. If the DM fails for any reason, nothing is saved,
    nothing is asked, and the line names Slack's code only."""

    def test_the_fixed_text_goes_to_the_owner_before_the_file_is_saved(self):
        seen = []

        def post(fields):
            seen.append((self.seat / dm.TOKEN_FILE).exists())
            return {"ok": True, "channel": DM_CHANNEL, "ts": "1.2"}
        srv = self.fake(dict(OK_AUTH, **{"conversations.open": OK_SEND["conversations.open"],
                                         "chat.postMessage": post}))
        code, out, err = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url)
        self.assertEqual(code, 0, out)
        self.assertEqual([c[0] for c in srv.calls], SETUP_CALLS)
        self.assertEqual(srv.calls[1][2], {"users": OWNER})
        self.assertEqual(srv.calls[2][2], {"channel": DM_CHANNEL, "text": WELCOME})
        self.assertEqual(seen, [False])                           # nothing saved until the DM went
        self.assertTrue((self.seat / dm.TOKEN_FILE).is_file())
        self.assertTrue(out.startswith("BOT SET UP"), out)
        self.assertEqual(err, dm.ASK)                             # the one question, asked after the DM went
        self.assertIn("Check Slack now", dm.ASK)
        self.assertIn("type yes", dm.ASK)

    def test_only_a_typed_yes_saves(self):
        """Guardian G1: after the DM, set-token asks at the prompt whether it arrived. Only a typed yes saves. No, an
        empty answer, anything else, or piped stdin with no answer line: nothing saved, and a plain line says so."""
        for answer, saves in (("yes\n", True), (" Yes \n", True), ("no\n", False), ("\n", False), ("", False),
                              ("y\n", False), ("yes please\n", False)):
            srv = self.fake(OK_SETUP)
            code, out, err = self.run_main(["set-token", "--owner", OWNER], TOKEN + "\n" + answer, api=srv.url)
            self.assertEqual([c[0] for c in srv.calls], SETUP_CALLS, answer)     # the DM went every time
            self.assertEqual(err, dm.ASK, answer)
            p = self.seat / dm.TOKEN_FILE
            if saves:
                self.assertEqual(code, 0, (answer, out))
                self.assertTrue(out.startswith("BOT SET UP"), out)
                p.unlink()                                       # this test's own temp seat: ready for the next answer
                (self.seat / ".seat" / ".gitignore").unlink()
            else:
                self.assertEqual(code, dm.REFUSED_ARG, (answer, out))
                self.assertTrue(out.startswith("NOT SAVED:"), out)
                self.assertIn("set up my bot", out)
                self.assertEqual(sorted(x.name for x in (self.seat / ".seat").iterdir()), ["seat.json"], answer)

    def test_a_failed_first_message_saves_nothing_and_names_slacks_code(self):
        cases = [
            ({"conversations.open": {"ok": False, "error": "user_not_found"}}, dm.SLACK_SAID, "user_not_found"),
            ({"conversations.open": {"ok": True, "channel": {"id": "C0GENERAL1"}}}, dm.SLACK_SAID, "no_dm"),
            ({"conversations.open": OK_SEND["conversations.open"],
              "chat.postMessage": {"ok": False, "error": "not_allowed_token_type"}}, dm.SLACK_SAID,
             "not_allowed_token_type"),
            ({"conversations.open": {"ok": False, "error": "token_revoked"}}, dm.BAD_TOKEN, "token_revoked"),
            ({"conversations.open": OK_SEND["conversations.open"], "chat.postMessage": "hang"}, dm.UNREACHABLE,
             "SLACK UNREACHABLE"),
        ]
        for answers, want, said in cases:
            srv = self.fake(dict(OK_AUTH, **answers))
            code, out, err = self.run_main(["set-token", "--owner", OWNER], SETUP_IN, api=srv.url, timeout=0.5)
            self.assertEqual(code, want, out)
            self.assertEqual(err, "")                               # never asked: a yes cannot save a failed DM
            self.assertIn(said, out)
            self.assertIn("Nothing was saved", out)
            self.assertNotIn("BOT SET UP", out)
            self.assertNotIn("in this chat", out)                  # the person is in a Command Prompt window
            self.assertEqual(sorted(p.name for p in (self.seat / ".seat").iterdir()), ["seat.json"])

    def test_a_failed_first_message_leaves_an_earlier_bot_as_it_was(self):
        self.write_bot()
        before = (self.seat / dm.TOKEN_FILE).read_bytes()
        srv = self.fake(dict(OK_AUTH, **{"conversations.open": {"ok": False, "error": "user_not_found"}}))
        code, out, _ = self.run_main(["set-token", "--owner", "U0SOMEONE1"], SETUP_IN, api=srv.url)
        self.assertEqual(code, dm.SLACK_SAID, out)
        self.assertEqual((self.seat / dm.TOKEN_FILE).read_bytes(), before)
        self.assertEqual(sorted(p.name for p in (self.seat / ".seat").iterdir()),
                         [".gitignore", "seat.json", "slack_bot.json"])

    def test_the_text_is_fixed_in_code_with_no_way_to_pass_another(self):
        import inspect
        self.assertEqual(dm.WELCOME, WELCOME)
        self.assertEqual(list(inspect.signature(dm.set_token).parameters), ["seat", "owner", "stdin", "api", "timeout"])
        self.assertEqual(dm.COMMANDS["set-token"], {"--owner"})
        srv = self.fake(OK_SETUP)
        for extra in (["--text", "hello"], ["--file", "x.md"], ["--message=hi"], ["hello"]):
            code, _, _ = self.run_main(["set-token", "--owner", OWNER] + extra, SETUP_IN, api=srv.url)
            self.assertEqual(code, dm.REFUSED_ARG, extra)
        self.assertEqual(srv.calls, [])
        self.assertFalse((self.seat / dm.TOKEN_FILE).exists())


class Manifest(unittest.TestCase):
    def setUp(self):
        self.text = (DOCS / "slack-bot-manifest.yaml").read_text(encoding="utf-8")

    def body(self):
        return [ln for ln in self.text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]

    def test_exactly_two_bot_scopes(self):
        lines = self.body()
        start = lines.index("    bot:")
        scopes = []
        for ln in lines[start + 1:]:
            m = re.match(r"^      - (\S+)$", ln)
            if not m:
                break
            scopes.append(m.group(1))
        self.assertEqual(sorted(scopes), ["chat:write", "im:write"])
        self.assertEqual(sum(1 for ln in lines if re.match(r"^\s+- ", ln)), 2)   # no other list anywhere

    def test_no_events_no_user_scopes_no_commands_no_reads(self):
        body = "\n".join(self.body())
        self.assertFalse(re.search(r"^\s*user:", body, re.M), "user scopes")
        for word in ("event_subscriptions", "bot_events", "slash_commands", "interactivity", ":read",
                     ":history", "socket_mode_enabled: true", "org_deploy_enabled: true"):
            self.assertNotIn(word, body, word)
        self.assertIn("display_name: My Assistant", body)
        self.assertIn("messages_tab_read_only_enabled: true", body)


# ---------------------------------------------------------------- the token file's deny rules

def shell_rule_matches(pattern, command):
    """Claude Code's documented wildcard match for a Bash or PowerShell rule: * is any run of characters, anything else
    is itself. Case is kept (so another case of the name is a way around: one layer, not a wall)."""
    rx = "".join(".*" if ch == "*" else re.escape(ch) for ch in pattern)
    return re.fullmatch(rx, command, re.S) is not None


def denied(tool, target, rules):
    """Claude Code 2.1.340, as it said when it loaded a seat's settings: a Write(path) rule is never matched by its
    file permission checks; Edit(path) rules cover every file-editing tool, the Write tool included."""
    for rule in rules:
        m = re.match(r"^(\w+)\((.*)\)$", rule)
        if not m or m.group(1) == "Write":
            continue
        if m.group(1) != tool and not (tool == "Write" and m.group(1) == "Edit"):
            continue
        if tool in ("Bash", "PowerShell"):
            if shell_rule_matches(m.group(2), target):
                return rule
        elif fnmatch.fnmatchcase(target.replace("\\", "/"), m.group(2).replace("**/", "*")):
            return rule
    return None


SEAT_ABS = "D:/Home/pat.seaton/Assistant/Max"
READS = [   # every way named in the brief: the Read tool, Bash cat or type, PowerShell Get-Content, a copy, a glob
    ("Read", ".seat/slack_bot.json"), ("Read", SEAT_ABS + "/.seat/slack_bot.json"),
    ("Read", "D:\\Home\\pat.seaton\\Assistant\\Max\\.seat\\slack_bot.json"),
    ("Edit", ".seat/slack_bot.json"), ("Write", SEAT_ABS + "/.seat/slack_bot.json"),
    ("Read", ".seat/slack_bot.json.new"), ("Read", SEAT_ABS + "/.seat/slack_bot.json.new"),    # round 1: the temp file
    ("Bash", "cat .seat/slack_bot.json.new"), ("PowerShell", "Get-Content .seat\\slack_bot.json.new"),
    ("Bash", "cat .seat/slack_bot.json"), ("Bash", 'cat "%s/.seat/slack_bot.json"' % SEAT_ABS),
    ("Bash", "type .seat\\slack_bot.json"), ("Bash", "cmd /c type .seat\\slack_bot.json"),
    ("Bash", "cp .seat/slack_bot.json /tmp/x.json"), ("Bash", "copy .seat\\slack_bot.json x.txt"),
    ("Bash", "cat .seat/*"), ("Bash", "head -c 200 .seat/*.json"), ("Bash", "grep -r xox .seat/"),
    ("Bash", "tar -cf x.tar .seat/"), ("Bash", "python -c \"print(open('.seat/slack_bot.json').read())\""),
    ("PowerShell", "Get-Content .seat\\slack_bot.json"), ("PowerShell", "gc .seat/slack_bot.json"),
    ("PowerShell", "Copy-Item .seat\\slack_bot.json $env:TEMP\\x.json"), ("PowerShell", "Get-Content .seat/*"),
    ("PowerShell", "Select-String xox .seat/*.json"), ("PowerShell", "Get-ChildItem .seat/ | Get-Content"),
]


def kit_commands():
    """Every command the skill and loop.md tell the assistant to run, with <kit> filled in two realistic ways (a user
    name with a dot in it, both slash styles)."""
    out = []
    for f in (SKILL, LOOP):
        for cmd in re.findall(r"`(python -I [^`]+)`", f.read_text(encoding="utf-8")):
            for kit in ("D:\\Home\\pat.seaton\\AppData\\Local\\seat-kit\\kits\\0.1.8\\scripts",
                        "D:/Home/pat.seaton/.claude/plugins/cache/seat-kit/ml-seat-kit/0.1.8/scripts"):
                out.append(cmd.replace("<kit>", kit))
    return out


class DenyRules(unittest.TestCase):
    def test_a_model_of_the_matcher_denies_every_way_to_read_the_token_file(self):
        """A MODEL of Claude Code's matching (denied() above: fnmatch and a regex), not Claude Code itself. It shows
        the rules are shaped to cover each spelling as the documented match is described; only a check in real Claude
        Code shows Claude Code refuses them (those rows are recorded by hand, in the merge request)."""
        for tool, target in READS:
            with self.subTest(tool=tool, target=target):
                self.assertIsNotNone(denied(tool, target, s.DENY))

    def test_the_rules_never_block_a_command_the_kit_gives_the_assistant(self):
        cmds = kit_commands()
        self.assertTrue(any("slack_dm.py\" send --file" in c for c in cmds), cmds)
        self.assertTrue(any("slack_dm.py\" setup-line" in c for c in cmds), cmds)
        self.assertGreater(len(cmds), 20)
        for cmd in cmds:
            for tool in ("Bash", "PowerShell"):
                with self.subTest(cmd=cmd, tool=tool):
                    self.assertIsNone(denied(tool, cmd, s.DENY))
        for rel in (".seat/seat.json", "state/open-items.md", ".cache/slack-note.md"):   # files the skill reads or writes
            for tool in ("Read", "Edit", "Write"):
                self.assertIsNone(denied(tool, rel, s.DENY), (tool, rel))

    def test_the_rules_have_a_documented_shape_and_no_allow_rule_anywhere(self):
        for rule in s.BOT_DENY:
            self.assertRegex(rule, r"^(Read|Edit|Bash|PowerShell)\([^()\\]+\)$")
            self.assertIn(rule, s.DENY)
        self.assertEqual(len(set(s.DENY)), len(s.DENY))
        self.assertEqual(s.BOT_FILES, [dm.TOKEN_FILE.as_posix(), dm.STATE_FILE.as_posix()])
        for rule in s.BOT_DENY[:2]:
            self.assertIn(dm.TOKEN_FILE.as_posix(), rule)

    def test_no_kit_deny_rule_is_a_write_rule(self):
        """Round 3: Claude Code 2.1.340 warned at load that Write(**/.seat/slack_bot.json*) is never matched by its
        file permission checks (Edit rules cover the Write tool). The kit writes no Write( rule at all."""
        self.assertEqual([d for d in s.DENY if d.startswith("Write(")], [])
        self.assertIn("Edit(**/.seat/slack_bot.json*)", s.BOT_DENY)
        self.assertEqual((len(s.BOT_DENY), len(s.SLACK_DENY + s.BOT_DENY), len(s.DENY)), (6, 21, 29))


class DenyLayering(unittest.TestCase):
    """0.1.7's layering: the rules are one layer in the seat's own .claude/settings.json, behind the send gate hook in
    the same file. Setup only adds them, never an allow rule, and never touches settings.local.json (the person's).
    A deny rule in any settings file wins over an allow rule in another, so her own allow rules cannot open it."""

    def setUp(self):
        self.td, self.seat = _helpers.make_seat(name="Juniper")
        self.gate = s.gate_hook(sys.executable, str(self.seat.parent / "kit home"))

    def tearDown(self):
        self.td.cleanup()

    def deny(self):
        return json.loads((self.seat / ".claude" / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]

    def test_a_new_seat_gets_each_rule_once_and_no_allow_rule(self):
        self.assertEqual(s.write_settings(self.seat, self.gate), "written")
        deny = self.deny()
        for rule in s.BOT_DENY:
            self.assertEqual(deny.count(rule), 1, rule)
        data = json.loads((self.seat / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("allow", data["permissions"])
        self.assertEqual(s.write_settings(self.seat, self.gate), "kept")

    def test_a_seat_made_by_017_gets_only_the_new_rules_and_keeps_hers(self):
        old = [d for d in s.DENY if d not in s.BOT_DENY]
        mine = {"permissions": {"deny": old + ["Bash(rm *)"], "allow": ["Bash(*)", "Read(**)"]},
                "hooks": {"PreToolUse": [self.gate]}, "model": "x"}
        (self.seat / ".claude").mkdir()
        (self.seat / ".claude" / "settings.json").write_text(json.dumps(mine), encoding="utf-8")
        local = b'{"permissions": {"allow": ["Read(**/.seat/**)"]}}'
        (self.seat / ".claude" / "settings.local.json").write_bytes(local)
        self.assertEqual(s.write_settings(self.seat, self.gate), "written")
        data = json.loads((self.seat / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"]["deny"], old + ["Bash(rm *)"] + s.BOT_DENY)
        self.assertEqual(data["permissions"]["allow"], ["Bash(*)", "Read(**)"])   # hers, untouched, never added to
        self.assertEqual(data["hooks"]["PreToolUse"], [self.gate])
        self.assertEqual((self.seat / ".claude" / "settings.local.json").read_bytes(), local)

    def test_an_upgrade_adds_only_the_kits_rules_names_them_and_keeps_hers(self):
        """Round 1: a 0.1.7 seat's settings with her own allow AND deny rules. Only the kit's missing rules are added,
        after hers; hers stay as they were, in order; the caller learns which rules were added (setup says so in one
        line, RULES_ADDED)."""
        old = [d for d in s.DENY if d not in s.BOT_DENY and d not in s.SLACK_DENY]
        mine = {"permissions": {"allow": ["Bash(git status)", "mcp__claude_ai_Slack__slack_read_channel"],
                                "deny": ["Bash(rm *)"] + old + ["WebFetch"]},
                "hooks": {"PreToolUse": [self.gate]}, "model": "x"}
        (self.seat / ".claude").mkdir()
        (self.seat / ".claude" / "settings.json").write_text(json.dumps(mine), encoding="utf-8")
        added = []
        self.assertEqual(s.write_settings(self.seat, self.gate, added), "written")
        self.assertEqual(added, s.SLACK_DENY + s.BOT_DENY)
        data = json.loads((self.seat / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(data["permissions"]["allow"], mine["permissions"]["allow"])
        self.assertEqual(data["permissions"]["deny"], mine["permissions"]["deny"] + s.SLACK_DENY + s.BOT_DENY)
        self.assertEqual((data["hooks"], data["model"]), (mine["hooks"], "x"))
        again = []
        self.assertEqual(s.write_settings(self.seat, self.gate, again), "kept")
        self.assertEqual(again, [])
        line = s.RULES_ADDED % len(added)
        self.assertEqual(len(line.splitlines()), 1)
        self.assertIn("your own rules were not changed", line)

    def test_a_new_seat_is_not_told_about_added_rules(self):
        added = []
        self.assertEqual(s.write_settings(self.seat, self.gate, added), "written")
        self.assertEqual(added, [])

    def test_the_backup_never_holds_the_token_file(self):
        (self.seat / ".seat" / "slack_bot.json").write_text('{"token": "%s"}' % TOKEN, encoding="utf-8")
        names = [p.relative_to(self.seat).as_posix() for p in backup.files_to_back_up(self.seat)]
        self.assertIn(".seat/seat.json", names)
        self.assertNotIn(".seat/slack_bot.json", names)


FAKE_BOT = b'{"token": "xoxb-0000000000-fake", "owner_user_id": "U0OWNER123"}\n'
FAKE_DM_STATE = b'{"fallback_said": "2026-12-01"}\n'


class AdoptBot(AdoptBase):
    """In an adopted folder: the rules come with adopt, show in --check, arrive on a second adopt of a folder adopted
    with 0.1.7 (backup first), and leave with undo. Since round 4 undo deletes the token file, as remove does, and
    names it; her note of when the Slack line was last said is never removed, and is named."""

    def adopt_as_017(self):
        full = s.DENY
        s.DENY = [d for d in s.DENY if d not in s.BOT_DENY and d not in s.SLACK_DENY]   # what 0.1.7 wrote
        try:
            rc, out = self.run_adopt()
        finally:
            s.DENY = full
        self.assertEqual(rc, 0, out)
        self.assertEqual([d for d in self.settings()["permissions"]["deny"] if d in s.BOT_DENY], [])

    def test_adopt_adds_the_rules_and_check_lists_them(self):
        self.her_folder()
        rc, out = self.run_adopt("--check")
        self.assertEqual(rc, 0, out)
        for rule in s.BOT_DENY:
            self.assertIn("deny rule: %s" % rule, out)
        rc, out = self.run_adopt()
        self.assertEqual(rc, 0, out)
        deny = self.settings()["permissions"]["deny"]
        for rule in s.BOT_DENY:
            self.assertEqual(deny.count(rule), 1, rule)
        self.assertIn("Checked: the send gate and all %d deny rules" % len(s.DENY), out)

    def test_a_folder_adopted_with_017_gets_only_the_new_rules_with_a_backup(self):
        self.her_folder()
        self.adopt_as_017()
        p = self.folder / ".claude" / "settings.json"
        st1, before = p.read_bytes(), listing(self.folder)
        self.assertFalse(s.gate_in_place(self.folder, s.gate_hook(sys.executable, str(self.kit))))
        rc, out = self.run_adopt("--check")
        self.assertEqual(rc, 0, out)
        listed = [ln.split("deny rule: ", 1)[1].split(" (", 1)[0] for ln in out.splitlines() if "deny rule: " in ln]
        self.assertEqual(listed, s.SLACK_DENY + s.BOT_DENY)
        self.assertIn("the Slack bot's token file, new in 0.1.8", out)
        rc, out = self.run_adopt()
        self.assertEqual(rc, 0, out)
        self.assertIn("%d deny rules added" % len(s.SLACK_DENY + s.BOT_DENY), out)
        newest = self.backups()[-1]
        self.assertEqual(len(self.backups()), 2)
        self.assertEqual((newest / ".claude" / "settings.json").read_bytes(), st1)    # the backup came first
        data = self.settings()
        self.assertEqual(data["permissions"]["deny"], json.loads(st1)["permissions"]["deny"] + s.SLACK_DENY + s.BOT_DENY)
        self.assertEqual(data["hooks"], json.loads(st1)["hooks"])
        after = listing(self.folder)
        changed = sorted(k for k in set(before) | set(after) if before.get(k, 0) != after.get(k, 0)
                         and not k.startswith(".seat/backup/"))
        self.assertEqual(changed, [".claude/settings.json"])

    def test_undo_takes_them_out_deletes_the_token_file_and_names_it(self):
        """Round 4 (guardian minor 4, must-fix): undo puts back settings with no rule that guards the token file and
        no gate, so the token file goes, as remove deletes it, and the undo line names it. The note of when the Slack
        line was last said is hers and stays, named."""
        self.her_folder()
        st0 = (self.folder / ".claude" / "settings.json").read_bytes()
        self.run_adopt()
        token, new = self.folder / ".seat" / "slack_bot.json", self.folder / ".seat" / "slack_bot.json.new"
        token.write_bytes(FAKE_BOT)
        new.write_bytes(FAKE_BOT)                                            # left by a write that did not finish
        (self.folder / "state" / "slack_dm.json").write_bytes(FAKE_DM_STATE)
        rc, out = self.run_adopt("--undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.folder / ".claude" / "settings.json").read_bytes(), st0)
        self.assertEqual(self.settings()["permissions"]["deny"], HER_SETTINGS["permissions"]["deny"])
        self.assertFalse(token.exists())
        self.assertFalse(new.exists())
        self.assertIn("   deleted the token of your assistant's own Slack bot (%s, %s): undo takes away the rules "
                      "that kept your assistant from reading it. The bot itself stays in Slack until you delete the "
                      "app at api.slack.com/apps" % (token, new), out.splitlines())
        self.assertNotIn("Left: %s" % token, out)
        self.assertEqual((self.folder / "state" / "slack_dm.json").read_bytes(), FAKE_DM_STATE)
        self.assertIn("Left: %s is yours" % (self.folder / "state" / "slack_dm.json"), out)
        self.assertFalse((self.folder / ".seat" / "seat.json").exists())             # the rest of undo still ran

    def test_undo_never_removes_her_slack_note_even_if_a_manifest_names_it(self):
        self.her_folder()
        self.run_adopt()
        (bdir,) = self.backups()
        man = json.loads((bdir / "manifest.json").read_text(encoding="utf-8"))
        (self.folder / ".seat" / "slack_bot.json").write_bytes(FAKE_BOT)
        (self.folder / "state" / "slack_dm.json").write_bytes(FAKE_DM_STATE)
        for rel, data in ((".seat/slack_bot.json", FAKE_BOT), ("state/slack_dm.json", FAKE_DM_STATE)):
            man["created"].append({"path": rel, "sha256": hashlib.sha256(data).hexdigest()})
        (bdir / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
        rc, out = self.run_adopt("--undo")
        self.assertEqual(rc, 0, out)
        self.assertEqual((self.folder / "state" / "slack_dm.json").read_bytes(), FAKE_DM_STATE)
        self.assertFalse((self.folder / ".seat" / "slack_bot.json").exists())
        self.assertEqual(out.count("slack_bot.json"), 1, out)                # named once, by the token line


class RemoveBot(test_remove.Base):
    """Remove takes the token file away with the seat: the folder is moved aside with every note in it, but the token
    is deleted from it (a live secret must not sit in a folder that is no longer a seat), and --check says so."""

    def with_bot(self):
        seat = self.first_install()
        (seat / ".seat" / "slack_bot.json").write_bytes(FAKE_BOT)
        (seat / "state" / "slack_dm.json").write_bytes(FAKE_DM_STATE)
        return seat

    def test_check_says_the_token_goes(self):
        seat = self.with_bot()
        rc, out = self.run_remove("--check")
        self.assertEqual(rc, 0, out)
        self.assertIn("     The token of your assistant's own Slack bot in it (%s) is deleted, not moved."
                      % (seat / ".seat" / "slack_bot.json"), out.splitlines())
        self.assertTrue((seat / ".seat" / "slack_bot.json").is_file())

    @_helpers.allow_seconds(540)     # the kit's shortcut 60 + four shortcut reads x 120 = 540 s
    def test_remove_moves_the_notes_and_deletes_only_the_token(self):
        seat = self.with_bot()
        notes = {k: v for k, v in listing(seat).items() if k != ".seat/slack_bot.json"}
        rc, out = self.run_remove()
        self.assertEqual(rc, 0, out)
        (moved,) = list(self.seats.iterdir())
        self.assertEqual(listing(moved), notes)                              # every other file, byte for byte
        self.assertFalse((moved / ".seat" / "slack_bot.json").exists())
        self.assertIn("     The token of your assistant's own Slack bot (%s) was deleted. The bot itself stays in "
                      "Slack until you delete the app at api.slack.com/apps." % (moved / ".seat" / "slack_bot.json"),
                      out.splitlines())

    @_helpers.allow_seconds(540)     # the kit's shortcut 60 + four shortcut reads x 120 = 540 s
    def test_a_leftover_new_file_goes_with_the_token(self):
        """Round 5 (guardian N3): an interrupted save leaves .seat/slack_bot.json.new, holding the same locked blob.
        Remove deletes it with the token, as adopt --undo does, and --check names it."""
        seat = self.with_bot()
        new = seat / ".seat" / "slack_bot.json.new"
        new.write_bytes(FAKE_BOT)
        rc, out = self.run_remove("--check")
        self.assertEqual(rc, 0, out)
        self.assertIn("     The token of your assistant's own Slack bot in it (%s, %s) is deleted, not moved."
                      % (seat / ".seat" / "slack_bot.json", new), out.splitlines())
        self.assertTrue(new.is_file())
        rc, out = self.run_remove()
        self.assertEqual(rc, 0, out)
        (moved,) = list(self.seats.iterdir())
        self.assertEqual(sorted(p.name for p in (moved / ".seat").iterdir() if p.name.startswith("slack_bot")), [])
        self.assertIn("     The token of your assistant's own Slack bot (%s, %s) was deleted. The bot itself stays in "
                      "Slack until you delete the app at api.slack.com/apps."
                      % (moved / ".seat" / "slack_bot.json", moved / ".seat" / "slack_bot.json.new"), out.splitlines())
        lone =self.base / "lone" / ".seat"
        lone.mkdir(parents=True)
        (lone / "slack_bot.json.new").write_bytes(FAKE_BOT)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            test_remove.r.drop_bot_token(lone.parent)
        self.assertFalse((lone / "slack_bot.json.new").exists())
        self.assertIn(str(lone / "slack_bot.json.new"), buf.getvalue())

    @_helpers.allow_seconds(540)     # the kit's shortcut 60 + four shortcut reads x 120 = 540 s
    def test_without_a_bot_remove_says_nothing_about_one(self):
        self.first_install()
        rc, out = self.run_remove()
        self.assertEqual(rc, 0, out)
        self.assertNotIn("Slack", out)


class Gate(unittest.TestCase):
    def test_the_gate_still_refuses_slack_posting_through_the_connector(self):
        for tool in ("mcp__claude_ai_Slack__slack_send_message", "mcp__claude_ai_Slack__slack_send_message_draft",
                     "mcp__claude_ai_Gmail__send_message", "mcp__claude_ai_Gmail__reply",
                     "mcp__claude_ai_Google_Calendar__respond_to_event"):
            deny, _ = send_gate.decide({"tool_name": tool, "tool_input": {}})
            self.assertTrue(deny, tool)
            self.assertTrue(re.fullmatch(s.GATE_MATCHER, tool), tool)
        self.assertTrue(re.fullmatch(s.GATE_MATCHER, "mcp__claude_ai_Slack__slack_send_message"))
        self.assertIsNone(re.fullmatch(s.GATE_MATCHER, "Bash"))   # the bot's DM is a kit script, not a connector tool


class Words(unittest.TestCase):
    def test_loop_md_says_exactly_what_refuses_the_slack_connector(self):
        """Round 1 (LOW): loop.md no longer claims the gate refuses "the Slack connector" as a whole."""
        loop = LOOP.read_text(encoding="utf-8")
        self.assertNotIn("never try the Slack connector: the send gate refuses it", loop)
        sec = loop.split("## Notes to the person in Slack", 1)[1].split("\n## ", 1)[0]
        flat = " ".join(sec.split())
        self.assertIn("the send gate and the seat's deny rules refuse its tools that post or change anything", flat)
        self.assertIn("Reading Slack stays allowed", flat)

    def test_skill_has_the_bot_section_and_its_trigger(self):
        text = SKILL.read_text(encoding="utf-8")
        head = text.split("---", 2)[1]
        self.assertIn("set up my bot", head)
        sec = text.split("## Your own Slack bot", 1)[1].split("\n## ", 1)[0]
        for want in ('slack_dm.py" setup-line --owner', 'slack_dm.py" status', "Command Prompt",
                     "Do not paste the token here", ".seat/slack_bot.json", "never run `set-token` yourself",
                     "SLACK_BOT.md", "slack-bot-manifest.yaml"):
            self.assertIn(want, sec)

    def test_slack_bot_md_explains_request_to_install_and_names_no_one(self):
        text = (DOCS / "SLACK_BOT.md").read_text(encoding="utf-8")
        self.assertIn("Request to Install", text)
        self.assertIn("admin", text)
        self.assertIn("one layer", text)
        self.assertNotRegex(text, r"@[A-Za-z]")

    def test_the_script_not_the_token_is_what_reaches_only_the_owner(self):
        """Round 5 (guardian N4): only slack_dm.py is limited to the owner. A token with chat:write and im:write could
        open a DM with anyone in the workspace, so every place that speaks of who the bot reaches says both, the same
        way, and none says the bot itself can reach nobody else."""
        for path in (DOCS / "SLACK_BOT.md", DOCS / "slack-bot-manifest.yaml", _helpers.KIT / "README.md", SKILL, LOOP,
                     _helpers.KIT / "templates" / "CLAUDE.md", _helpers.SCRIPTS / "slack_dm.py"):   # round 6: docstring
            flat = " ".join(path.read_text(encoding="utf-8").replace("#", " ").split())
            with self.subTest(path=path.name):
                self.assertRegex(flat, r"The kit's script only ever messages (you|the person)\. The token itself "
                                       r"could message anyone in (your|the) workspace, so (it is|keep it) a secret\.")
                self.assertNotRegex(flat, r"(?i)nobody else|reaches only the person|can message only the person|"
                                          r"no way to (name|send it to) anyone else|It reaches one person|"
                                          r"can reach ONE person|no way to name another person")

    def test_template_hard_limits_name_the_token_file(self):
        block = s.HARD_LIMITS.search((_helpers.KIT / "templates" / "CLAUDE.md").read_text(encoding="utf-8")).group(0)
        self.assertIn(".seat/slack_bot.json", block)

    def test_the_first_message_is_in_the_docs_the_skill_and_the_hand_test(self):
        """Round 2: the person is told to check Slack for the bot's one fixed message, everywhere they read about it."""
        skill = SKILL.read_text(encoding="utf-8").split("## Your own Slack bot", 1)[1].split("\n## ", 1)[0]
        hand = (_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8")
        for name, text in (("SLACK_BOT.md", (DOCS / "SLACK_BOT.md").read_text(encoding="utf-8")), ("SKILL.md", skill),
                           ("HAND_TEST.md", hand), ("README.md", (_helpers.KIT / "README.md").read_text(
                               encoding="utf-8"))):
            flat = " ".join(text.split())
            self.assertIn(WELCOME, flat, name)
            self.assertIn("Check Slack", flat, name)
            self.assertIn("type yes", flat.lower(), name)              # guardian G1: saved only on a typed yes

    def test_the_second_key_part_claims_no_more_than_it_gives(self):
        """Round 2 (LOW): the fixed second key part is in public source, so it stops only a plain unlock call made
        without it. No word claims that another program's unlock does not open the file."""
        src = (_helpers.SCRIPTS / "slack_dm.py").read_text(encoding="utf-8")
        self.assertIn("stops only a plain unlock call made without the second part", " ".join(src.split()))
        for f in (_helpers.SCRIPTS / "slack_dm.py", DOCS / "SLACK_BOT.md", _helpers.KIT / "README.md",
                  _helpers.KIT / "HAND_TEST.md"):
            flat = " ".join(f.read_text(encoding="utf-8").split())
            self.assertNotRegex(flat, r"(?i)unlock call does not open|does not open it", f.name)

    def test_the_paste_is_shift_insert_everywhere_and_ctrl_v_is_never_promised(self):
        """Round 3 (guardian minor 2): the token prompt is a hidden prompt in a Command Prompt window, where Ctrl+V can
        arrive as a control character. 0.1.9 (a tester's first install): right-click and Ctrl+V did not paste there,
        only Shift+Insert did. Shift+Insert is the instruction in the docs, the skill, the hand test and the prompt;
        Ctrl+V and right-click are only ever named as keys that may not paste."""
        for f in (DOCS / "SLACK_BOT.md", _helpers.KIT / "HAND_TEST.md", _helpers.KIT / "README.md", SKILL,
                  _helpers.SCRIPTS / "slack_dm.py"):
            with self.subTest(f=f.name):
                assert_paste_words(self, f.read_text(encoding="utf-8"), f.name)
        step4 = (DOCS / "SLACK_BOT.md").read_text(encoding="utf-8").split("\n4. ", 1)[1].split("\n5. ", 1)[0]
        skill = SKILL.read_text(encoding="utf-8").split("## Your own Slack bot", 1)[1].split("\n## ", 1)[0]
        hand = (_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8").split("\n33. ", 1)[1].split("\n34. ", 1)[0]
        for name, text in (("SLACK_BOT.md step 4", step4), ("SKILL.md bot section", skill), ("HAND_TEST 33", hand),
                           ("the prompt", dm.PROMPT)):
            flat = " ".join(text.split())
            self.assertIn("Shift+Insert", flat, name)
            self.assertRegex(flat, r"(?i)right-click and Ctrl\+V (may not|did not) paste", name)

    def test_slack_step_one_survives_a_new_create_app_screen(self):
        """0.1.9 (a tester's first install): Slack's Create New App screen no longer matched "then From a manifest".
        Step 1 names no one choice: any choice that ends at a box to paste a manifest, then the workspace, the YAML
        tab, paste, and a stop at "Request to Install" if it appears."""
        step1 = (DOCS / "SLACK_BOT.md").read_text(encoding="utf-8").split("\n1. ", 1)[1].split("\n2. ", 1)[0]
        flat = " ".join(step1.split())
        self.assertNotIn("then From a manifest", flat)
        for want in ("Create New App", "box where you paste", "workspace", "YAML tab", "show the bot manifest",
                     "My Assistant", "Request to Install"):
            self.assertIn(want, flat)
        self.assertRegex(flat, r"(?i)any (choice|option) that (ends|leads)")
        self.assertRegex(flat, r"Request to Install\" (appears|shows)[^.]*, stop")
        skill = SKILL.read_text(encoding="utf-8").split("## Your own Slack bot", 1)[1].split("\n## ", 1)[0]
        self.assertNotIn("From a manifest", skill)              # the skill shows SLACK_BOT.md; it names no screen choice

    def test_the_rule_counts_in_the_docs_are_the_kits(self):
        """Round 3: every count of new rules a person reads is the kit's real count (Write rule gone: 21 new, 6 for
        the bot's file)."""
        hand = " ".join((_helpers.KIT / "HAND_TEST.md").read_text(encoding="utf-8").split())
        self.assertIn("list %d new deny rules (%d for the Slack connector's tools that post or change Slack, %d for "
                      "the bot's token file)" % (len(s.SLACK_DENY + s.BOT_DENY), len(s.SLACK_DENY), len(s.BOT_DENY)),
                      hand)
        for f in (_helpers.KIT / "README.md", _helpers.KIT / "HAND_TEST.md", DOCS / "SLACK_BOT.md", SKILL, LOOP):
            flat = " ".join(f.read_text(encoding="utf-8").split())
            self.assertNotRegex(flat, r"\b(22 new|30 deny|7 for the bot)", f.name)
            self.assertNotRegex(flat, r"Edit and Write on", f.name)

    def test_no_em_dash_in_the_bot_words(self):
        for f in (DOCS / "SLACK_BOT.md", DOCS / "slack-bot-manifest.yaml", _helpers.SCRIPTS / "slack_dm.py"):
            self.assertNotIn("\u2014", f.read_text(encoding="utf-8"), f.name)


if __name__ == "__main__":
    unittest.main()
