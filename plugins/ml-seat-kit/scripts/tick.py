"""Loop tick bookkeeping for one assistant seat, so each tick is three short commands, not inline scripts.

    python -I tick.py [--seat <folder>] check        -> FREE, HELD (with the seat that runs the loop), or UNKNOWN
    python -I tick.py [--seat <folder>] begin        -> STOP, or the epoch to search mail after, then any due lines
                                                        (promises, backup, and BRIEF DUE from brief.py)
    python -I tick.py [--seat <folder>] end "<note>" -> rewrites state/loop_state.json (its time is the liveness signal)
    python -I tick.py [--seat <folder>] sleep        -> the sleeper: run it in the background; it exits when the next
                                                        tick is due (30 min by day, 60 at night and on weekends) or a
                                                        promise comes due; prints REFUSED at once if a loop is armed.
                                                        Only when the person turned it on (slack_dm.py listen on): it
                                                        also wakes for what they write to the assistant's Slack bot

Only one session may run the loop. A loop is "armed" when a `tick.py sleep` process runs under a live Claude
session of this seat folder. There is no lock file to go stale: the process list and `claude agents --json` are the
record, and a sleeper whose session died does not count.

Origin: copied from a working seat's tools/tick.py and cut down for a laptop seat (no git commit, no phone, no
peer rails). Times are the laptop's own clock: day is 07:00 to 22:00 on weekdays.
"""
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))   # -I leaves the script's folder off sys.path
import seat_common  # noqa: E402

CADENCE = 1800
QUIET_CADENCE = 3600
MARGIN = 300
POLL_S = 30
BACKUP_MAX_AGE_H = 26
DAY_START_H, DAY_END_H = 7, 22

ROOT = None
STATE = None


def set_root(root):
    global ROOT, STATE
    ROOT = pathlib.Path(root)
    STATE = ROOT / "state" / "loop_state.json"


def _say(text):
    """The one way this script prints a value it did not write itself: always one line (seat_common.one_line). The only
    print of more than one line is the message block that slack_dm.look built."""
    print(seat_common.one_line(text))


def _read_state():
    """loop_state.json, or a stand-in that re-reads the last 24 hours when it is missing or unreadable, or when its times
    are no numbers (begin prints one of them)."""
    try:
        s = json.loads(STATE.read_text(encoding="utf-8"))
        for key in ("last_pass_epoch", "tick_started"):
            if key == "last_pass_epoch" or key in s:
                s[key] = int(s[key])
        return s
    except Exception as e:  # noqa: BLE001
        if STATE.exists():
            _say("STATE UNREADABLE (%s): searching from 24 h ago; end rewrites it" % type(e).__name__)
        return {"last_pass_epoch": int(time.time()) - 24 * 3600}


def _write_state(s):
    """Temp file then os.replace, three tries: never a half-written loop_state.json."""
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    for i in range(3):
        try:
            tmp.write_text(json.dumps(s, indent=1) + "\n", encoding="utf-8")
            os.replace(tmp, STATE)
            return
        except OSError:
            if i == 2:
                raise
            time.sleep(0.5)


def is_quiet(now_local):
    """Night (22:00 to 07:00) or a weekend, on the laptop's own clock."""
    return now_local.weekday() >= 5 or now_local.hour >= DAY_END_H or now_local.hour < DAY_START_H


def cadence(now_local=None):
    return QUIET_CADENCE if is_quiet(now_local or datetime.datetime.now()) else CADENCE


def _backup_line(cfg, now=None):
    """One line when a backup is due or broken; nothing when it is fresh."""
    dest = cfg.get("backup_dir")
    if not dest:
        return "BACKUP OFF: no backup folder chosen yet (the seat-start skill asks for one)"
    marker = pathlib.Path(dest) / "LAST_BACKUP.txt"
    now = time.time() if now is None else now
    try:
        age = (now - marker.stat().st_mtime) / 3600
    except OSError:
        return "BACKUP DUE: no backup in %s yet; run %s" % (dest, seat_common.py_cmd("backup.py"))
    if age > BACKUP_MAX_AGE_H:
        return "BACKUP DUE: last backup is %.0f h old; run %s" % (age, seat_common.py_cmd("backup.py"))
    return None


def _wake_lines(restate=False, now=None):
    try:
        import wakes
        wakes.set_root(ROOT)
        return wakes.run_due(now=now, restate=restate)
    except Exception as e:  # noqa: BLE001
        return ["WAKES UNREADABLE: %s %s" % (type(e).__name__, str(e)[:120])]


def _brief_line():
    """BRIEF DUE (or BRIEF PROBLEM) when the person's daily brief is due; None when it is not, or none is set up."""
    try:
        import brief
        return brief.due_line(ROOT)
    except Exception as e:  # noqa: BLE001
        return "BRIEF UNREADABLE: %s %s" % (type(e).__name__, str(e)[:120])


def _brief_wake(now):
    """The next brief's time, so the sleeper wakes for it; infinity when there is none to wait for."""
    try:
        import brief
        at = brief.next_wake(ROOT, now)
    except Exception:  # noqa: BLE001
        return float("inf")
    return float("inf") if at is None else max(at, now + 120)


def begin():
    if (ROOT / "state" / "STOP").exists():
        print("STOP")
        return
    s = _read_state()
    print(s["last_pass_epoch"])
    # end() stamps the next search from when this tick began, not when it ended: a tick that waits on a
    # permission prompt must not skip the mail that arrived meanwhile.
    s["tick_started"] = int(time.time())
    today = datetime.date.today().isoformat()
    line = _backup_line(seat_common.load_config(ROOT))
    if line and s.get("backup_said") != today:
        _say(line)
        s["backup_said"] = today
    _write_state(s)
    for w in _wake_lines():
        _say(w)
    line = _brief_line()
    if line:
        _say(line)
    _say("KIT: loop steps are in %s" % (seat_common.KIT_ROOT / "skills" / "seat-start" / "loop.md"))


def end(note):
    s = _read_state()
    epoch = min(int(time.time()), int(s.pop("tick_started", time.time()))) - MARGIN
    s["last_pass_epoch"] = epoch
    s["last_pass_utc"] = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    s["last_note"] = (note or "")[:300]
    _write_state(s)
    print("ok")


# ---------------------------------------------------------------- one loop per seat

CLAUDE_NAMES = ("claude.exe", "claude")   # 0.1.10: Claude Code's process name on Windows, and on a Mac


def _ps_processes(run=subprocess.run):
    """0.1.10 (item 11), off Windows: the same table from `ps` (macOS and Linux), read twice because a command line
    and a program name may both hold spaces: pid, parent, start time and program name; then pid and command line.
    None when ps cannot be read. The start time is ps's lstart, read in the C locale."""
    env = dict(os.environ, LC_ALL="C", LANG="C")
    try:
        # one -o per column: BSD ps (a Mac) may read the text after a first "=" as that column's whole header. -ww: whole
        # lines; without it a Mac's ps cuts each at 79 characters when no stream is a terminal
        head = run(["ps", "-A", "-o", "pid=", "-o", "ppid=", "-o", "lstart=", "-o", "comm=", "-ww"],
                   capture_output=True, text=True, errors="replace", timeout=60, env=env)
        cmds = run(["ps", "-A", "-o", "pid=", "-o", "command=", "-ww"], capture_output=True, text=True,
                   errors="replace", timeout=60, env=env)
        if head.returncode != 0 or cmds.returncode != 0:
            return None
    except Exception:  # noqa: BLE001
        return None
    lines = {}
    for ln in cmds.stdout.splitlines():
        parts = ln.strip().split(None, 1)
        if parts and parts[0].isdigit():
            lines[int(parts[0])] = parts[1] if len(parts) > 1 else ""
    procs = {}
    for ln in head.stdout.splitlines():
        parts = ln.strip().split(None, 7)
        if len(parts) < 8 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue
        try:
            started = int(time.mktime(time.strptime(" ".join(parts[2:7]), "%a %b %d %H:%M:%S %Y")))
        except (ValueError, OverflowError):
            started = 0
        name = os.path.basename(parts[7].strip()).lower()
        pid = int(parts[0])
        procs[pid] = (int(parts[1]), name, lines.get(pid, ""), started)
    return procs or None


def _processes():
    """{pid: (ppid, exe name, command line, start epoch)} for every process, or None."""
    if sys.platform != "win32":
        return _ps_processes()
    ps = ("Get-CimInstance Win32_Process | ForEach-Object { [pscustomobject]@{"
          "p=$_.ProcessId; pp=$_.ParentProcessId; n=$_.Name; c=$_.CommandLine; "
          "s=$(if ($_.CreationDate) { ([DateTimeOffset]($_.CreationDate)).ToUnixTimeSeconds() } else { 0 })"
          "} } | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, errors="replace", timeout=90)
        rows = json.loads(out.stdout)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(rows, dict):
        rows = [rows]
    return {r["p"]: (r["pp"], (r["n"] or "").lower(), r["c"] or "", r["s"] or 0) for r in rows}


def claude_exe():
    native = "claude.exe" if sys.platform == "win32" else "claude"     # 0.1.10: a Mac's native install has no .exe
    return shutil.which("claude") or str(pathlib.Path.home() / ".local" / "bin" / native)


def _seats():
    """{pid: name} of this seat folder's live Claude sessions, from `claude agents --json`, or None."""
    try:
        out = subprocess.run([claude_exe(), "agents", "--json", "--cwd", str(ROOT)],
                             capture_output=True, text=True, errors="replace", timeout=60)
        return {int(a["pid"]): a.get("name") or a.get("id") or "?" for a in json.loads(out.stdout)}
    except Exception:  # noqa: BLE001
        return None


def _seat_of(pid, procs, seats):
    """The nearest live Claude session above pid, or None when the chain breaks (a parent died)."""
    child_started = procs[pid][3]
    cur = procs[pid][0]
    for _ in range(25):
        p = procs.get(cur)
        if p is None or (p[3] and child_started and p[3] > child_started + 2):
            return None  # parent gone, or its pid was reused by a younger process
        # 0.1.10, off Windows: a session `claude agents` named counts whatever ps calls its program (a Mac's native
        # install may run under a version-numbered file name; NOT VERIFIED on a Mac)
        named = p[1] in CLAUDE_NAMES or (sys.platform != "win32" and bool(seats))
        if named and (seats is None or cur in seats):
            return cur
        child_started, cur = p[3], p[0]
    return None


SLEEP_RE = re.compile(r"tick\.py\"?\s+(?:--seat(?:=|\s+)(?:\"[^\"]*\"|\S+)\s+)?sleep\b")
OWN_LINE_RE = re.compile(r"tick\.py\b.*\b(?:check|sleep)\b")


def _loop_holders():
    """([(session pid, label, wake epoch)] per armed sleeper of this seat, own session pid); (None, None) if unknown."""
    procs = _processes()
    if not procs or os.getpid() not in procs:
        return None, None
    # 0.1.10, off Windows: this process was started as `tick.py ... check` or `sleep`. When its own line does not say so
    # to the end, ps cut the lines, a sleeper could not be seen either, and FREE would be a guess
    if sys.platform != "win32" and not OWN_LINE_RE.search(procs[os.getpid()][2]):
        return None, None
    seats = _seats()
    mine = _seat_of(os.getpid(), procs, seats)
    held = []
    for pid, (_, name, cmd, started) in procs.items():
        if pid == os.getpid() or not name.startswith("python") or not SLEEP_RE.search(cmd):
            continue
        sess = _seat_of(pid, procs, seats)
        if sess is not None:
            label = "this session" if sess == mine else "session '%s'" % (seats or {}).get(sess, "claude pid %d" % sess)
            held.append((sess, label, started + CADENCE))
    return held, mine


def from_claude():
    """True when Claude Code started this process, or when that can not be ruled out (slack_dm.py listen on)."""
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_ENTRYPOINT"):
        return True
    procs = _processes()
    return not procs or os.getpid() not in procs or _seat_of(os.getpid(), procs, None) is not None


def _describe(held):
    parts = ["%s (pid %d), next check about %s" % (label, sess, time.strftime("%I:%M %p", time.localtime(wake)).lstrip("0"))
             for sess, label, wake in held]
    return "the check loop is already running in " + "; ".join(parts)


def check():
    held, _ = _loop_holders()
    if held is None:
        print("UNKNOWN: could not read the process list; treat as FREE")
    elif held:
        _say("HELD: " + _describe(held) + ". Do not start a second loop.")
    else:
        print("FREE: no check loop is running; this session may start it")


def _slack_look(mine, now, said):
    """slack_dm.look, or [] at once with no bot, one that does not listen, or a paused seat. Never raises."""
    if (ROOT / "state" / "STOP").exists():
        return []
    # the plain mark, not state/slack_listen.json: a lost record must be noticed by the look, never end it silently
    try:
        if json.loads((ROOT / ".seat" / "slack_bot.json").read_text(encoding="utf-8")).get("listens") is not True:
            return []
    except Exception:  # noqa: BLE001  (no bot, or a file that can not be read: said when a note is sent)
        return []

    def gone():                             # the chat this sleeper would wake was closed: leave the message unread
        procs = _processes() if mine is not None else None
        return bool(procs) and mine not in procs
    try:
        import slack_dm
        return slack_dm.look(ROOT, now, gone)
    except Exception as e:  # noqa: BLE001  (a full disk, a surprise): the loop goes on without it
        # a bot whose file does not open says so when a note is sent, so not here
        # by its name: when the import itself failed there is no slack_dm.Refused to compare with
        if type(e).__name__ != "Refused" and not said:    # once in this sleep, never the error's own text
            said.append(1)
            _say("SLACK LISTENING did not work this sleep (%s)" % type(e).__name__)
        return []


def _slack_notes():
    try:
        import slack_dm
        for line in slack_dm.listen_notes(ROOT):
            _say(line)
    except Exception:  # noqa: BLE001
        pass


def sleep(poll_s=POLL_S, now_fn=time.time, sleep_fn=time.sleep):
    held, mine = _loop_holders()
    if held:
        _say("REFUSED: " + _describe(held) + ". Do not re-arm; say so in one line.")
        return
    cad = cadence()
    now = now_fn()
    try:
        due = STATE.stat().st_mtime + cad   # counted from the last full tick
    except OSError:
        due = now + cad
    deadline = min(max(due, now + 120), now + cad, _brief_wake(now))
    import wakes
    wakes.set_root(ROOT)
    said = []
    while True:
        left = deadline - now_fn()
        if left <= 0:
            break
        try:
            if wakes.pending(now_fn()):
                print("WAKE: early (a promise came due). Act on each SEAT WAKE line below, close it with the command "
                      "it names, then re-arm the sleeper; the full check keeps its time.")
                for w in _wake_lines(now=now_fn()):
                    _say(w)
                _slack_notes()
                return
        except Exception as e:  # noqa: BLE001
            _say("WAKES UNREADABLE this sleep: %s %s" % (type(e).__name__, str(e)[:120]))
            poll_s = max(left, 1)
        lines = _slack_look(mine, now_fn(), said)       # after the promises: a due one never waits for Slack
        if lines is None:
            return
        if lines:
            print("\n".join(lines))        # slack_dm.look's own block: it marks every line of the message itself
            _slack_notes()
            return
        sleep_fn(min(poll_s, max(deadline - now_fn(), 0.01)))
    _say("WAKE: check loop tick. Read %s and run one tick." % (seat_common.KIT_ROOT / "skills" / "seat-start" / "loop.md"))
    _slack_notes()


def main(argv=None):
    seat_common.utf8_stdout()
    try:
        root, rest = seat_common.resolve_seat(argv)
    except seat_common.NotASeat as e:
        _say(e)
        return 2
    set_root(root)
    cmd = rest[0] if rest else ""
    if cmd == "begin":
        begin()
    elif cmd == "end":
        end(rest[1] if len(rest) > 1 else "")
    elif cmd == "sleep":
        sleep()
    elif cmd == "check":
        check()
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
