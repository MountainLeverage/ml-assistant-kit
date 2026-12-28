"""The daily brief: the person's own brief instructions, run once a day at their hour, side by side first.

    python -I brief.py [--seat <folder>] save --file <path>   -> copies the person's text, byte for byte, to
                                                                state/brief-instructions.txt; shows its first and last
                                                                line
    python -I brief.py [--seat <folder>] set --at "7:00 AM" [--compare-days 2]
    python -I brief.py [--seat <folder>] due                  -> the BRIEF DUE line, or when the next brief is
                                                                (tick.py begin prints the BRIEF DUE line itself)
    python -I brief.py [--seat <folder>] done <YYYY-MM-DD>    -> records that day's brief; says what to do with it
    python -I brief.py [--seat <folder>] answer switch | answer keep <N>
    python -I brief.py [--seat <folder>] status

When it is due: once a day, from the person's hour on, on the laptop's own clock (the one wakes.py uses). A brief
missed because the chat was closed is caught up ONCE, at the next tick, for the latest missed day only; a catch-up is
not run when the next brief is less than 3 hours away (that one covers it). Never two briefs for one date.

Side by side: for the first N briefs (the compare days: 2 unless the person chose another number) a brief is a dated
file, state/briefs/<YYYY-MM-DD>.md, and nothing else: no DM, no board. A compare day is a day a brief was written, so
a weekend with the chat closed uses none up. From the last one on, `done` prints one ASK line ("switch" or "keep
comparing N more days") until the person answers. After "switch", `done` prints the one command that DMs the brief
through the person's own Slack bot (dm_line, the only place this script names that bot), or says the brief stays a
file when the kit has no bot script. The kit never writes a board. This script reads and writes files in the seat
folder only: it sends nothing itself.

State: state/brief.json. A script of its own, not a wakes.py row: a wake is one dated promise with a grace and LATE
and OWNER lines, while the brief repeats daily and carries a compare count and a switch, which would bend that fold.
It uses wakes.py's clock, so the tests pin one zone for both.
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))   # -I leaves the script's folder off sys.path
import seat_common  # noqa: E402
import wakes  # noqa: E402

INSTRUCTIONS = pathlib.Path("state") / "brief-instructions.txt"
STATE = pathlib.Path("state") / "brief.json"
BRIEFS = pathlib.Path("state") / "briefs"
DEFAULT_COMPARE_DAYS = 2
MAX_DAYS = 30
CATCH_UP_AFTER_S = 90 * 60       # run later than this after the hour = a catch-up (the chat was closed at the hour)
SKIP_CATCH_UP_S = 3 * 3600       # no catch-up when the next brief is closer than this
AT_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?", re.I)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


# ---------------------------------------------------------------- the hour

def parse_at(said):
    """'7:00 AM', '7 am', '6:45 p.m.' -> 'HH:MM' (24-hour, stored). A time without AM or PM is refused."""
    m = AT_RE.fullmatch((said or "").strip())
    if not m:
        raise ValueError('say the time with AM or PM, like "7:00 AM"')
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if not 1 <= h <= 12 or mi > 59:
        raise ValueError('"%s" is not a time on a clock; say it like "7:00 AM"' % said.strip())
    return "%02d:%02d" % (h % 12 + (12 if m.group(3).lower() == "p" else 0), mi)


def show_at(hm):
    h, mi = (int(x) for x in hm.split(":"))
    return "%d:%02d %s" % ((h - 1) % 12 + 1, mi, "AM" if h < 12 else "PM")


def _n(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def _date(ts):
    return wakes._dt(ts).strftime("%Y-%m-%d")


def _show(ts, now):
    return "now" if ts <= now else "%s %s" % (_date(ts), show_at(wakes._dt(ts).strftime("%H:%M")))


def _slots(now, hm):
    """(the latest time of the hour at or before now, the next one after now)."""
    h, mi = (int(x) for x in hm.split(":"))
    today = wakes._dt(now).date()
    t = wakes._ts(today, h, mi)
    if now >= t:
        return t, wakes._ts(today + dt.timedelta(days=1), h, mi)
    return wakes._ts(today - dt.timedelta(days=1), h, mi), t


# ---------------------------------------------------------------- is a brief due (pure)

def due(st, now):
    """(date, its time, catch_up) of the brief due now, or None."""
    if not st.get("at"):
        return None
    last, nxt = _slots(now, st["at"])
    date = _date(last)
    if last < (st.get("since") or 0) or (st.get("last_slot") or 0) >= last or st.get("last_date") == date:
        return None
    late = now - last > CATCH_UP_AFTER_S
    if late and nxt - now < SKIP_CATCH_UP_S:
        return None
    return date, last, late


def next_brief(st, now):
    """When the next brief runs: now when one is due, else the next time of the hour."""
    return now if due(st, now) else _slots(now, st["at"])[1]


# ---------------------------------------------------------------- files

def load(root):
    try:
        st = json.loads((pathlib.Path(root) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return st if isinstance(st, dict) else {}


def save_state(root, st):
    """Temp file then os.replace: never a half-written brief.json."""
    path = pathlib.Path(root) / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _lines_with_words(data):
    text = data.decode("utf-8", errors="replace").lstrip("﻿")
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def _clip(s, n=300):
    return s if len(s) <= n else s[:n] + " ..."


def save_text(root, src):
    """Copy the person's instruction file to state/brief-instructions.txt exactly as it is: the same bytes, nothing
    decoded, summarized, reworded or trimmed. Refuses a missing or empty file, and then writes nothing."""
    src = pathlib.Path(src)
    try:
        data = src.read_bytes()
    except OSError as e:
        raise ValueError("cannot read %s (%s); nothing was saved" % (src, e.strerror or type(e).__name__))
    words = _lines_with_words(data)
    if not words:
        raise ValueError("%s has no text in it; nothing was saved" % src)
    dest = pathlib.Path(root) / INSTRUCTIONS
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, dest)
    lines = data.count(b"\n") + (0 if data.endswith(b"\n") else 1)
    return ["SAVED: %s, byte for byte (%d lines, %d bytes). Nothing was summarized, reworded or trimmed."
            % (INSTRUCTIONS.as_posix(), lines, len(data)),
            "FIRST LINE: " + _clip(words[0]),
            "LAST LINE: " + _clip(words[-1]),
            "Show the person these two lines and ask whether that is all of their text."]


def dm_script():
    """The person's own Slack bot's script. The ONE place this script names it."""
    return seat_common.KIT_SCRIPTS / "slack_dm.py"


def dm_line(path, root=None):
    """The command that DMs the file at `path` to the person through their own bot, or None with no bot script.
    slack_dm.py's own form: [--seat <folder>] send --file <path>; exit 0 is SENT, any other exit sent nothing."""
    script = dm_script()
    if not script.is_file():
        return None
    seat = ' --seat "%s"' % root if root is not None else ""
    return 'python -I "%s"%s send --file "%s"' % (script, seat, path)


# ---------------------------------------------------------------- the commands

def configure(root, at, compare_days=None, now=None):
    """Set the hour (and the compare days). The first set starts the side by side; a later one keeps where it is."""
    now = time.time() if now is None else now
    hm = parse_at(at)
    if compare_days is not None and not 1 <= int(compare_days) <= MAX_DAYS:
        raise ValueError("the compare days must be a number from 1 to %d" % MAX_DAYS)
    if not (pathlib.Path(root) / INSTRUCTIONS).is_file():
        raise ValueError("no brief instructions are saved yet: run %s first" % seat_common.py_cmd(
            "brief.py", "save", "--file", '"<path>"'))
    st = load(root)
    if not st.get("at"):
        st = {"since": int(now), "mode": "compare", "compare_days": DEFAULT_COMPARE_DAYS,
              "compare_until": DEFAULT_COMPARE_DAYS, "compare_dates": [], "last_date": None, "last_slot": 0}
    st["at"] = hm
    if compare_days is not None:
        st["compare_days"] = st["compare_until"] = int(compare_days)
    save_state(root, st)
    out = ["SET: the brief runs once a day at %s. The next one: %s." % (show_at(hm), _show(next_brief(st, now), now))]
    if st.get("mode") == "switched":
        out.append("Switched: each brief goes to the person by DM through their own Slack bot when one is set up; "
                   "otherwise it stays a dated file in state/briefs/. Never a board.")
    else:
        out.append("Side by side for %s: each brief is only a dated file in state/briefs/, with no DM and no "
                   "board, so it cannot double up with the old one. After the last compare day the person gets one "
                   "question: switch, or keep comparing." % _n(st["compare_until"], "compare day"))
    out.append("Turning off the OLD brief task is the person's own step, whenever they choose; the assistant cannot "
               "do it.")
    return out


def due_line(root, now=None):
    """The one line tick.py begin prints: BRIEF DUE, BRIEF PROBLEM, or None when nothing is due."""
    now = time.time() if now is None else now
    root = pathlib.Path(root)
    st = load(root)
    if not st:
        if (root / STATE).exists():
            return ('BRIEF PROBLEM: state/brief.json cannot be read, so the daily brief is off. Ask the person to say '
                    '"use my brief" again.')
        return None
    d = due(st, now)
    if d is None:
        return None
    date, _, late = d
    if not (root / INSTRUCTIONS).is_file():
        return ('BRIEF PROBLEM: the brief for %s is due, but %s is missing. Ask the person to say "use my brief" '
                'again; never write a brief from memory.' % (date, INSTRUCTIONS.as_posix()))
    why = (" (a catch-up: it was due at %s on %s, when this chat was closed)" % (show_at(st["at"]), date)
           if late else "")
    return ("BRIEF DUE: %s%s. Follow %s exactly as the instructions, write the brief to %s/%s.md and nowhere else, "
            "then run %s" % (date, why, INSTRUCTIONS.as_posix(), BRIEFS.as_posix(), date,
                             seat_common.py_cmd("brief.py", "done", date)))


def done(root, date, now=None):
    """Record the brief for `date` (written to state/briefs/<date>.md) and say what to do with it."""
    now = time.time() if now is None else now
    root = pathlib.Path(root)
    if not isinstance(date, str) or not DATE_RE.fullmatch(date):
        raise ValueError("the date must be YYYY-MM-DD, as the BRIEF DUE line gives it")
    try:
        day = dt.date.fromisoformat(date)
    except ValueError:
        raise ValueError("%s is not a date" % date)
    if date > _date(now):
        raise ValueError("%s is still to come" % date)
    st = load(root)
    if not st.get("at"):
        raise ValueError('no daily brief is set up here (the person says "use my brief")')
    if st.get("last_date") and date <= st["last_date"]:
        return ["ALREADY RECORDED: the brief for %s is done. Do not write or send it again." % date]
    rel = "%s/%s.md" % (BRIEFS.as_posix(), date)
    path = root / BRIEFS / ("%s.md" % date)
    try:
        written = bool(path.read_bytes().strip())
    except OSError:
        written = False
    if not written:
        raise ValueError("%s is missing or empty: write the brief first, then run done" % rel)
    h, mi = (int(x) for x in st["at"].split(":"))
    st["last_date"] = date
    st["last_slot"] = max(int(st.get("last_slot") or 0), int(wakes._ts(day, h, mi)))
    if st.get("mode") == "switched":
        save_state(root, st)
        line = dm_line(path, root)
        if line is None:
            return ["NO BOT: this kit has no Slack bot script, so the brief stays in %s. Tell the person in one line "
                    "where it is." % rel]
        return ["SEND: %s" % line,
                "Exit 0: sent to the person by DM through their own bot. Any other exit: nothing was sent and the "
                "brief stays in %s; tell the person in one plain line where it is and why (the line the bot's "
                "script printed, such as no bot set up yet). Never post it any other way, and never to a board."
                % rel]
    dates = [d for d in (st.get("compare_dates") or []) if d != date] + [date]
    st["compare_dates"] = dates
    save_state(root, st)
    k, n = len(dates), int(st.get("compare_until") or DEFAULT_COMPARE_DAYS)
    head = "COMPARE: day %d of %d." % (k, n) if k <= n else "COMPARE: day %d, past the %s chosen." % (k, _n(n, "day"))
    out = [head + " The brief stays in %s only: no DM, no board, no post. Tell the person in one line where it is, so "
           "they can set it beside the brief from their old task." % rel]
    if k >= n:
        offer = int(st.get("compare_days") or DEFAULT_COMPARE_DAYS)
        out.append('ASK: the compare days are done. Ask the person ONE question with tap answers: "switch" or "keep '
                   'comparing %s" (they may name another number). On "switch" run %s. On "keep comparing" '
                   'run %s. Remind them: turning off their old brief task is their own step; the assistant cannot do '
                   'it.' % (_n(offer, "more day"), seat_common.py_cmd("brief.py", "answer", "switch"),
                            seat_common.py_cmd("brief.py", "answer", "keep", "<N>")))
    return out


def answer(root, what, days=None, now=None):
    """The person's answer to the ASK line: 'switch', or 'keep' with a number of days."""
    now = time.time() if now is None else now
    st = load(root)
    if not st.get("at"):
        raise ValueError('no daily brief is set up here (the person says "use my brief")')
    if what == "switch":
        st["mode"] = "switched"
        st["switched_on"] = _date(now)
        save_state(root, st)
        return ["SWITCHED: from the next brief on, it goes to the person by DM through their own Slack bot when one "
                "is set up; with no bot it stays a dated file in state/briefs/, and the chat says where. Never a "
                "board.",
                "Remind the person once: turning off their OLD brief task is their own step; the assistant cannot do "
                "it."]
    if what != "keep":
        raise ValueError('the answer is "switch" or "keep <N>"')
    try:
        n = int(days)
    except (TypeError, ValueError):
        raise ValueError("keep needs a number of days, 1 to %d" % MAX_DAYS)
    if not 1 <= n <= MAX_DAYS:
        raise ValueError("keep needs a number of days, 1 to %d" % MAX_DAYS)
    k = len(st.get("compare_dates") or [])
    st["mode"] = "compare"
    st["compare_until"] = k + n
    st.pop("switched_on", None)
    save_state(root, st)
    return ["COMPARING: %s (to day %d). Each brief stays a dated file only: no DM, no board."
            % (_n(n, "more day"), k + n)]


def status(root, now=None):
    now = time.time() if now is None else now
    st = load(root)
    if not st.get("at"):
        return ['No daily brief is set up here. The person can say "use my brief".']
    out = ["Daily brief at %s. The next one: %s." % (show_at(st["at"]), _show(next_brief(st, now), now))]
    if st.get("mode") == "switched":
        out.append("Switched on %s: each brief goes by DM through the person's own bot when one is set up; never a "
                   "board." % st.get("switched_on", "?"))
    else:
        out.append("Side by side: %d of %d compare days done. Each brief is a dated file only: no DM, no board."
                   % (len(st.get("compare_dates") or []), int(st.get("compare_until") or DEFAULT_COMPARE_DAYS)))
    if st.get("last_date"):
        out.append("The last brief: %s/%s.md." % (BRIEFS.as_posix(), st["last_date"]))
    return out


def next_wake(root, now):
    """When the sleeper should wake for the next brief, or None (none set up, or one is due already)."""
    st = load(root)
    if not st.get("at") or due(st, now):
        return None
    return _slots(now, st["at"])[1]


def main(argv=None):
    seat_common.utf8_stdout()
    try:
        root, rest = seat_common.resolve_seat(argv)
    except seat_common.NotASeat as e:
        print(e)
        return 2
    ap = argparse.ArgumentParser(prog="python -I brief.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("save").add_argument("--file", required=True)
    s = sub.add_parser("set")
    s.add_argument("--at", required=True)
    s.add_argument("--compare-days", type=int, default=None)
    sub.add_parser("due")
    sub.add_parser("status")
    sub.add_parser("done").add_argument("date")
    a = sub.add_parser("answer")
    a.add_argument("what", choices=("switch", "keep"))
    a.add_argument("days", nargs="?")
    args = ap.parse_args(rest)
    now = time.time()
    try:
        if args.cmd == "save":
            out = save_text(root, args.file)
        elif args.cmd == "set":
            out = configure(root, args.at, args.compare_days, now)
        elif args.cmd == "due":
            line = due_line(root, now)
            out = [line] if line else ["(no brief due)"] + status(root, now)
        elif args.cmd == "done":
            out = done(root, args.date, now)
        elif args.cmd == "answer":
            out = answer(root, args.what, args.days, now)
        else:
            out = status(root, now)
    except ValueError as e:
        print("error: %s" % e)
        return 2
    print("\n".join(seat_common.one_line(ln) for ln in out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
