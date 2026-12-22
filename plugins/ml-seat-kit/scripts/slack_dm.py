"""The assistant's own Slack bot: it sends a direct message to its owner, so Slack notifies them.

The send gate refuses posting through the Slack connector in a seat, so without a bot a note to the person is said in
the chat only. A bot's DM reaches them in Slack, and Slack notifies them. The kit's script only ever messages the
person. The token itself could message anyone in the workspace, so it is a secret. The person is the owner pinned
when the bot was set up; this script takes no other person and no channel. It never reads Slack and never answers
anything.

    python -I slack_dm.py [--seat <folder>] status                  -> is a bot set up (never shows the token)
    python -I slack_dm.py [--seat <folder>] send [--file <path>]    -> DM the owner the text from the file or stdin
    python -I slack_dm.py [--seat <folder>] fallback-line           -> the one "only in this window" line: once per
                                                                       seat with no bot, once a day for a broken one
    python -I slack_dm.py [--seat <folder>] setup-line --owner <id> -> the command line the PERSON runs to set it up
    python -I slack_dm.py  --seat <folder>  set-token --owner <id>  -> run by the person in a Command Prompt window:
                                                                       reads the token from a hidden prompt (or
                                                                       stdin), checks it with Slack once, sends the
                                                                       owner ONE fixed DM, asks whether it arrived,
                                                                       and saves it only on a typed yes

Exit codes (one plain line each): 0 sent or done; 2 refused (a bad argument, nothing to send, or a note that is the
token file or holds the token); 3 no bot set up;
4 Slack refused the bot's token; 5 Slack could not be reached; 6 Slack said something else. Every exit other than 0
from `send` means: tell the person in the chat, as before. With no bot set up, every command answers at once and
makes no network call.

The token lives in ONE file, .seat/slack_bot.json in the seat folder, and nowhere else: it is never printed, logged,
written to the ledger or state, put in an environment variable, sent as a note, or taken from the command line (a
command line is kept in shell history). Since 0.1.8 round 1 that file never holds the token itself. Since round 2 it
holds ONE JSON with the token AND the owner (and the bot's id), locked together with Windows DPAPI for the current
Windows user (CryptProtectData, through ctypes, in this process), as base64. The lock is made in memory before
anything is written, and it is unlocked in memory only to make the HTTP call. send and status take the owner from
the unlocked form only; the plain owner beside it is for a person reading the file, and when it differs nothing is
sent (BOT OWNER CHANGED). A file that will not unlock (copied to another PC or another Windows user, or damaged)
fails closed: BOT KEY LOCKED, nothing sent. A file in an earlier 0.1.8 form is refused: set it up again. set-token
sends the owner one fixed DM ("Your assistant's bot is set up. ..."), then asks the person at the prompt whether it
arrived, and saves only on a typed yes: the person confirms that the pinned owner is them. A failed DM, or any
answer but yes (an empty one, or no answer line on piped stdin), saves nothing. .seat/.gitignore ("*") keeps the folder's kit files out of git. What this defends against:
ordinary reads, copies and searches of the folder. Not against the person's own Windows session acting on purpose:
code run as that user can unlock it. The seat's settings also carry deny rules on the file (seat_setup.BOT_DENY): one
layer, not a wall (shell rules match the command's text). setup-line and set-token refuse in a seat whose settings
lack those rules (a folder adopted with 0.1.7) and name the step that adds them. Network: https://slack.com/api only,
one try per call, a short timeout, no retry, no redirects followed. Standard library only.
"""
import base64
import datetime
import getpass
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import seat_common  # noqa: E402

API = "https://slack.com/api"
TOKEN_FILE = pathlib.Path(".seat") / "slack_bot.json"
STATE_FILE = pathlib.Path("state") / "slack_dm.json"
TIMEOUT_S = 10
MAX_TEXT = 39000
TOKEN_RE = re.compile(r"^xoxb-[A-Za-z0-9-]{10,250}$")
TOKENISH = re.compile(r"xox[a-z]?-", re.I)
OWNER_RE = re.compile(r"^[UW][A-Z0-9]{6,20}$")
REFUSED_CODES = {"invalid_auth", "token_revoked", "account_inactive", "not_authed", "token_expired"}

SENT, REFUSED_ARG, NO_BOT, BAD_TOKEN, UNREACHABLE, SLACK_SAID = 0, 2, 3, 4, 5, 6
FALLBACK = " Tell the person in this chat instead, as before."
WELCOME = "Your assistant's bot is set up. Notes from your assistant arrive here."    # fixed: set-token's one DM
# Shift+Insert is the paste instruction: on the classic console a hidden prompt can take the Control-key paste as a
# control character, and the token then reads as "not a bot token". 0.1.9: in a tester's first install right-click
# and Ctrl+V did not paste at this prompt; only Shift+Insert did. How the token is read is unchanged.
PASTE = "paste it with Shift+Insert (right-click and Ctrl+V may not paste here)"
PROMPT = ("Paste your bot token with Shift+Insert (right-click and Ctrl+V may not paste here). It stays hidden. "
          "Then press Enter: ")
ASK = ("The bot just sent you a message in Slack. Check Slack now. If it arrived, type yes and press Enter. If it "
       "did not, just press Enter: ")
SET_UP_LINE = "BOT SET UP: your assistant's notes will come to you in Slack. You can close this window."
NOT_SAVED_LINE = ("NOT SAVED: you did not type yes, so the bot is not set up. If no message from the bot arrived, "
                  "say \"set up my bot\" to your assistant again.")
FALLBACK_LINE_NEW = ("(This is only in this window, not in Slack. To get notes like this as a Slack message as well, "
                     "say \"set up my bot\" and I show you the steps.)")
FALLBACK_LINE_BROKEN = ("(This is only in this window: your assistant's own Slack bot did not work this time. If this "
                        "keeps happening, say \"set up my bot\" to set it up again.)")
# 0.1.10: on a Mac the bot is refused (MAC_REFUSED), so the line never offers it; said once per seat, as the line above.
FALLBACK_LINE_MAC = ("(This is only in this window, not in Slack. Notes as a Slack message are only on Windows in this "
                     "version of the kit.)")


class Refused(Exception):
    def __init__(self, code, line, said=""):
        Exception.__init__(self, line)
        self.code, self.line, self.said = code, line, said    # said: Slack's own error code, when Slack gave one


# ---------------------------------------------------------------- the network (slack.com/api only)

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # a redirect would carry the token to wherever it points: never follow
        return None


def check_api(api):
    """The real address, or a loopback fake server in tests. Nothing else, ever."""
    if api == API or re.match(r"^http://127\.0\.0\.1:\d+$", api or ""):
        return api
    raise Refused(REFUSED_ARG, "REFUSED: the bot only talks to %s." % API)


def call(api, method, token, fields, timeout=TIMEOUT_S):
    """One POST to <api>/<method>. Returns Slack's JSON answer. Raises Refused for no answer at all."""
    api = check_api(api)
    req = urllib.request.Request("%s/%s" % (api, method), data=urllib.parse.urlencode(fields).encode("utf-8"),
                                 method="POST", headers={
                                     "Authorization": "Bearer " + token,
                                     "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"})
    handlers = [_NoRedirect()]
    if api != API:
        handlers.append(urllib.request.ProxyHandler({}))   # a loopback test server never goes through a proxy
    try:
        with urllib.request.build_opener(*handlers).open(req, timeout=timeout) as r:
            body = r.read(1000000)
    except urllib.error.HTTPError as e:
        try:
            body = e.read(1000000)
        except Exception:  # noqa: BLE001
            body = b""
        if not body:
            raise Refused(UNREACHABLE, "SLACK UNREACHABLE: Slack answered with an error page (HTTP %d)." % e.code
                          + FALLBACK)
    except Exception as e:  # noqa: BLE001  (URLError, timeout, TLS, reset): no answer at all
        raise Refused(UNREACHABLE, "SLACK UNREACHABLE: could not reach Slack (%s)." % type(e).__name__ + FALLBACK)
    try:
        data = json.loads(body.decode("utf-8", "replace"))
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        raise Refused(UNREACHABLE, "SLACK UNREACHABLE: Slack's answer could not be read." + FALLBACK)
    return data


def slack_error(data):
    """Slack's error code, cut to the plain shape Slack uses, so nothing else in an answer is ever echoed."""
    code = str(data.get("error") or "unknown")
    return code if re.match(r"^[a-z0-9_]{1,60}$", code) else "unknown"


def raise_for(data):
    if data.get("ok") is True:
        return
    code = slack_error(data)
    if code in REFUSED_CODES:
        raise Refused(BAD_TOKEN, "BOT REFUSED: Slack refused the bot's token (%s)." % code + FALLBACK, code)
    raise Refused(SLACK_SAID, "SLACK SAID %s: the note was not sent." % code + FALLBACK, code)


def dm_owner(api, token, owner, text, timeout):
    """Opens the bot's one-to-one DM with the owner and posts the text there. Never anywhere else."""
    opened = call(api, "conversations.open", token, {"users": owner}, timeout=timeout)
    raise_for(opened)
    channel = str((opened.get("channel") or {}).get("id") or "")
    if not re.match(r"^D[A-Z0-9]{6,20}$", channel):   # only ever the owner's one-to-one DM with the bot
        raise Refused(SLACK_SAID, "SLACK SAID no_dm: Slack did not open a direct message with you." + FALLBACK, "no_dm")
    raise_for(call(api, "chat.postMessage", token, {"channel": channel, "text": text}, timeout=timeout))


# ---------------------------------------------------------------- the token, locked with Windows DPAPI

# A fixed second key part. It is in public source, so it stops only a plain unlock call made without the second part.
ENTROPY = b"ml-seat-kit slack bot token"
DPAPI_FLAGS = 0x1                          # CRYPTPROTECT_UI_FORBIDDEN only: current-user scope, never the machine's


def _dpapi(data, entropy, lock):
    """Windows CryptProtectData (lock) or CryptUnprotectData, in this process. Raises OSError when it fails."""
    if os.name != "nt":
        raise OSError("the bot's token can only be kept on Windows")
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(b):
        buf = ctypes.create_string_buffer(b, len(b))
        return Blob(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    crypt32, kernel32 = ctypes.WinDLL("crypt32", use_last_error=True), ctypes.WinDLL("kernel32")
    fn = crypt32.CryptProtectData if lock else crypt32.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    data_in, keep1 = blob(data)
    ent, keep2 = blob(entropy)
    out = Blob()
    if not fn(ctypes.byref(data_in), None, ctypes.byref(ent) if entropy else None, None, None, DPAPI_FLAGS,
              ctypes.byref(out)):
        raise OSError("Windows could not %s the token (error %d)" % ("lock" if lock else "unlock",
                                                                     ctypes.get_last_error()))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def protect(data, entropy=ENTROPY):
    return _dpapi(data, entropy, True)


def unprotect(blob, entropy=ENTROPY):
    return _dpapi(blob, entropy, False)


# ---------------------------------------------------------------- the one token file

LOCKED = "bot_dpapi"     # since 0.1.8 round 2: ONE locked JSON holding the token AND the owner (and the bot's id)


def load_bot(seat):
    """The bot's file as saved. Never unlocks it (see unlock)."""
    path = pathlib.Path(seat) / TOKEN_FILE
    if not path.is_file():
        raise Refused(NO_BOT, "NO BOT: no bot is set up for this assistant." + FALLBACK)
    try:
        bot = json.loads(path.read_text(encoding="utf-8"))
        if "token" in bot or "token_dpapi" in bot:
            # an early 0.1.8 build's form (the token in plain text, or the owner outside the lock): set it up again
            raise Refused(NO_BOT, "NO BOT: the bot's file is in an old form. Say \"set up my bot\" to set it up "
                                  "again." + FALLBACK)
        if not isinstance(bot.get(LOCKED), str):
            raise ValueError
    except (OSError, ValueError, AttributeError, TypeError):
        raise Refused(NO_BOT, "NO BOT: the bot's file could not be read; set the bot up again." + FALLBACK)
    return bot


def unlock(bot):
    """The locked part, unlocked in memory for one call: {"token", "owner_user_id", "bot_user_id"}. The owner is
    taken from here only. Fails closed when Windows will not unlock it, and when the plain copy of the owner beside
    it (kept only so a person can read the file) is not the locked one."""
    try:
        inner = json.loads(unprotect(base64.b64decode(bot[LOCKED], validate=True)).decode("utf-8"))
        if not (isinstance(inner, dict) and isinstance(inner.get("token"), str) and TOKEN_RE.match(inner["token"])
                and isinstance(inner.get("owner_user_id"), str) and OWNER_RE.match(inner["owner_user_id"])):
            raise ValueError
    except (OSError, ValueError):
        raise Refused(NO_BOT, "BOT KEY LOCKED: the bot's key only opens for the Windows user who set it up, on the "
                              "PC where it was set up. Say \"set up my bot\" to set it up again here." + FALLBACK)
    if bot.get("owner_user_id") != inner["owner_user_id"]:
        raise Refused(NO_BOT, "BOT OWNER CHANGED: the bot's file was changed to name someone else, so nothing was "
                              "sent. Say \"set up my bot\" to set it up again." + FALLBACK)
    return inner


def lock(bot):
    """The file's content, with the token, the owner and the bot's id locked together in memory. The plain owner and
    bot id beside it are for a person reading the file; they are never used to send."""
    inner = {"token": bot["token"], "owner_user_id": bot["owner_user_id"], "bot_user_id": bot["bot_user_id"]}
    saved = {k: v for k, v in bot.items() if k != "token"}
    saved[LOCKED] = base64.b64encode(protect(json.dumps(inner).encode("utf-8"))).decode("ascii")
    return saved


def save_bot(seat, bot):
    """Locks bot["token"] in memory, then writes the file: no file, not even the .new one, ever holds the token."""
    write_bot_file(seat, lock(bot))


def write_bot_file(seat, saved):
    path = pathlib.Path(seat) / TOKEN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    ignore = path.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_bytes(b"*\n")
    tmp = path.with_name(path.name + ".new")
    try:
        tmp.write_text(json.dumps(saved, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def scrub(text, token):
    return text.replace(token, "[token]") if token else text


# ---------------------------------------------------------------- commands

MAC_REFUSED = ("REFUSED: the assistant's own Slack bot is only on Windows in this version of the kit (its key is kept "
               "with a Windows lock). Nothing was asked for or saved; notes stay in the chat.")


def windows_only():
    """0.1.10: "set up my bot" off Windows is refused FIRST, before its rules are checked, the token is asked for or
    read, Slack is called, or anything is written. Until 0.1.9 a Mac was asked for the token and Slack was called
    before the Windows lock failed."""
    if sys.platform != "win32":
        raise Refused(REFUSED_ARG, MAC_REFUSED)


def set_token(seat, owner, stdin=None, api=API, timeout=TIMEOUT_S):
    windows_only()
    if not OWNER_RE.match(owner or ""):
        raise Refused(REFUSED_ARG, "REFUSED: --owner must be a Slack user id (it starts with U or W, like U0123ABCD); "
                                   "ask your assistant for the line again.")
    needs_rules(seat)
    stdin = sys.stdin if stdin is None else stdin
    try:
        if stdin.isatty():
            token = getpass.getpass(PROMPT)
        else:
            token = stdin.readline()
    except (EOFError, KeyboardInterrupt):
        token = ""
    token = (token or "").strip()
    if not token:
        raise Refused(REFUSED_ARG, "REFUSED: no token was given. Nothing was saved. Run the line again and, at the "
                                   "prompt, %s." % PASTE)
    if not TOKEN_RE.match(token):
        what = ("that is a user token, not the bot's" if token.lower().startswith("xoxp-")
                else "that is not a bot token")
        raise Refused(REFUSED_ARG, "REFUSED: %s. Copy the Bot User OAuth Token (it starts with xoxb-) from OAuth & "
                                   "Permissions, run the line again, and at the prompt %s. Nothing was saved."
                                   % (what, PASTE))
    try:
        data = call(api, "auth.test", token, {}, timeout=timeout)
        if data.get("ok") is not True:
            code = slack_error(data)
            if code in REFUSED_CODES:
                raise Refused(BAD_TOKEN, "REFUSED: Slack did not accept that token (%s). Copy it again from OAuth & "
                                         "Permissions. Nothing was saved." % code)
            raise Refused(SLACK_SAID, "REFUSED: Slack said %s. Nothing was saved." % code)
    except Refused as e:
        if e.code == UNREACHABLE:
            raise Refused(UNREACHABLE, "SLACK UNREACHABLE: could not check the token with Slack. Nothing was saved; "
                                       "try again when you are online.")
        raise Refused(e.code, scrub(e.line, token))
    bot_id = str(data.get("user_id") or "")
    if not OWNER_RE.match(bot_id):
        raise Refused(SLACK_SAID, "REFUSED: Slack did not say which bot this token belongs to. Nothing was saved.")
    saved = lock({"token": token, "bot_user_id": bot_id, "owner_user_id": owner,
                  "date": datetime.date.today().isoformat()})
    try:     # one fixed DM, so the person sees in Slack that the pinned owner is them; nothing is saved before it
        dm_owner(api, token, owner, WELCOME, timeout)
    except Refused as e:
        if e.code == UNREACHABLE:
            raise Refused(UNREACHABLE, "SLACK UNREACHABLE: the bot's first message to you did not go. Nothing was "
                                       "saved; try again when you are online.")
        raise Refused(e.code, "REFUSED: Slack said %s when the bot tried to message you. Nothing was saved. Ask "
                              "your assistant for the line again." % (e.said or "unknown"))
    sys.stderr.write(ASK)          # the person at the prompt confirms the DM reached THEM; only a typed yes saves
    sys.stderr.flush()
    try:
        answer = stdin.readline()
    except (EOFError, KeyboardInterrupt, OSError):
        answer = ""
    if (answer or "").strip().lower() != "yes":
        raise Refused(REFUSED_ARG, NOT_SAVED_LINE)
    write_bot_file(seat, saved)
    return SET_UP_LINE


def read_message(seat, file_arg, stdin=None):
    if file_arg:
        p = pathlib.Path(file_arg)
        if not p.is_absolute() and not p.is_file():
            p = pathlib.Path(seat) / p
        try:
            if p.name.lower() == TOKEN_FILE.name or os.path.samefile(str(p), str(pathlib.Path(seat) / TOKEN_FILE)):
                raise Refused(REFUSED_ARG, "REFUSED: that is the bot's own file, never a note. Nothing was sent.")
        except OSError:
            pass
        try:
            text = p.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            raise Refused(REFUSED_ARG, "REFUSED: could not read the note file. Nothing was sent.")
    else:
        stdin = sys.stdin if stdin is None else stdin
        raw = getattr(stdin, "buffer", stdin).read()
        text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else raw
    text = (text or "").strip()
    if not text:
        raise Refused(REFUSED_ARG, "REFUSED: the note is empty. Nothing was sent.")
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n(cut short)"
    return text


def send(seat, file_arg=None, stdin=None, api=API, timeout=TIMEOUT_S):
    inner = unlock(load_bot(seat))
    token, owner = inner["token"], inner["owner_user_id"]      # the owner from the locked form only
    text = read_message(seat, file_arg, stdin)
    if token in text or token[5:] in text:
        raise Refused(REFUSED_ARG, "REFUSED: the note holds the bot's token, which is never sent. Nothing was sent.")
    try:
        dm_owner(api, token, owner, text, timeout)
    except Refused as e:
        raise Refused(e.code, scrub(e.line, token))
    return "SENT: the note is in your direct messages from your assistant's bot."


def status(seat):
    try:
        bot = load_bot(seat)
        inner = unlock(bot)      # the token is never shown or kept; the ids shown are the locked ones
    except Refused as e:
        return e.code, e.line.replace(FALLBACK, "")
    return SENT, "BOT SET UP: bot %s sends its notes to %s (set up %s)." % (
        inner.get("bot_user_id") or "?", inner["owner_user_id"], bot.get("date") or "?")


def fallback_line(seat, today=None):
    """The one plain line to add under a note that stayed in the chat; '' when already said. With no bot set up it
    comes ONCE per seat, ever (since round 3: not every day forever). A bot that was set up and fails: at most once
    a day. Each keeps its own mark in state/slack_dm.json."""
    today = today or datetime.date.today().isoformat()
    path = pathlib.Path(seat) / STATE_FILE
    try:
        st = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except (OSError, ValueError):
        st = {}
    if sys.platform != "win32":   # 0.1.10: never offer on a Mac what the kit refuses there; once per seat
        key, line, said = "no_bot_said", FALLBACK_LINE_MAC, bool(st.get("no_bot_said"))
    elif (pathlib.Path(seat) / TOKEN_FILE).exists():
        key, line, said = "fallback_said", FALLBACK_LINE_BROKEN, st.get("fallback_said") == today
    else:
        key, line, said = "no_bot_said", FALLBACK_LINE_NEW, bool(st.get("no_bot_said"))
    if said:
        return ""
    st[key] = today
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(st) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return line


def needs_rules(seat):
    """Refuse (with the one step that fixes it) when the seat's settings lack the bot's deny rules: a folder adopted
    with 0.1.7 keeps 0.1.7's settings until it is adopted again."""
    import seat_setup                   # imported here: only setup-line and set-token need it
    try:
        data = json.loads((pathlib.Path(seat) / ".claude" / "settings.json").read_text(encoding="utf-8"))
        deny = data["permissions"]["deny"]
        if all(rule in deny for rule in seat_setup.BOT_DENY):
            return
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if seat_common.load_config(seat).get("adopted"):
        step = ('First run this line in a Command Prompt: Assistant.cmd adopt "%s" (it makes a backup, then adds '
                'them).' % pathlib.Path(seat).resolve())
    else:
        step = "First close this window and open your assistant once from its desktop shortcut (each start adds them)."
    raise Refused(REFUSED_ARG, "REFUSED: your assistant's folder does not have the rules that keep the bot's key "
                               "private yet. %s Then say \"set up my bot\" again. Nothing was saved." % step)


def setup_line(seat, owner):
    windows_only()
    if not OWNER_RE.match(owner or ""):
        raise Refused(REFUSED_ARG, "REFUSED: --owner must be a Slack user id (it starts with U or W).")
    needs_rules(seat)
    py = seat_common.load_config(seat).get("python") or sys.executable
    return '"%s" -I "%s" --seat "%s" set-token --owner %s' % (
        os.path.abspath(py), pathlib.Path(__file__).resolve(), pathlib.Path(seat).resolve(), owner)


# ---------------------------------------------------------------- the command line

COMMANDS = {"status": set(), "send": {"--file"}, "fallback-line": set(), "setup-line": {"--owner"},
            "set-token": {"--owner"}}


def parse(rest):
    """(command, {option: value}). Never echoes an argument back: one may be a pasted token."""
    if any(TOKENISH.search(a) for a in rest):
        raise Refused(REFUSED_ARG, "REFUSED: never put the token on a command line (it is kept in your command "
                                   "history). Run the line without it and paste the token when it asks. Nothing "
                                   "was saved.")
    if not rest or rest[0] not in COMMANDS:
        raise Refused(REFUSED_ARG, "REFUSED: say one of: %s." % ", ".join(sorted(COMMANDS)))
    cmd, opts, i = rest[0], {}, 1
    while i < len(rest):
        a = rest[i]
        key, _, val = a.partition("=")
        if key not in COMMANDS[cmd]:
            raise Refused(REFUSED_ARG, "REFUSED: %s takes %s and nothing else (the bot can only message its owner)."
                          % (cmd, ", ".join(sorted(COMMANDS[cmd])) or "no options"))
        if not val:
            if i + 1 >= len(rest):
                raise Refused(REFUSED_ARG, "REFUSED: %s needs a value." % key)
            val, i = rest[i + 1], i + 1
        opts[key] = val
        i += 1
    return cmd, opts


def main(argv=None, stdin=None, api=API, timeout=TIMEOUT_S):
    seat_common.utf8_stdout()
    argv = list(sys.argv[1:] if argv is None else argv)
    code, line = SENT, ""
    try:
        try:
            root, rest = seat_common.resolve_seat(argv)
        except seat_common.NotASeat as e:
            if any(TOKENISH.search(a) for a in argv):
                raise Refused(REFUSED_ARG, "REFUSED: never put the token on a command line. Nothing was saved.")
            raise Refused(REFUSED_ARG, str(e))
        cmd, opts = parse(rest)
        if cmd == "set-token":
            line = set_token(root, opts.get("--owner"), stdin=stdin, api=api, timeout=timeout)
        elif cmd == "send":
            line = send(root, opts.get("--file"), stdin=stdin, api=api, timeout=timeout)
        elif cmd == "status":
            code, line = status(root)
        elif cmd == "setup-line":
            line = setup_line(root, opts.get("--owner"))
        elif cmd == "fallback-line":
            line = fallback_line(root)
    except Refused as e:
        code, line = e.code, e.line
    except Exception as e:  # noqa: BLE001
        code, line = SLACK_SAID, "FAILED: something unexpected went wrong (%s)." % type(e).__name__ + FALLBACK
    if line:
        print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
