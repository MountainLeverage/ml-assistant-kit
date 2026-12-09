r"""An ordinary start of the assistant, from its shortcut (0.1.8). The same steps as Assistant.cmd's start when
everything is already installed, in Python, so that no shortcut ever opens a batch file:

    python -I start.py --kit-home <folder> [setup] [--no-update]

The kit's shortcuts (on the desktop, and in the Startup folder when the person asked for that) open python.exe with
<kit home>\start.py, a small file the kit writes from scripts/start_stub.py; it runs THIS file of the kit named in
kit.txt, with --kit-home. "setup" asks the three questions again, as "Assistant.cmd setup" does.

  1. Claude Code: found where the launcher looks (:findclaude). Missing: it stops and prints the Command Prompt line
     that installs it (the launcher). It never installs anything.
  2. Python: the one running this file (the shortcut names the Python the launcher saved in python.txt).
  3. The kit: the launcher's own check for a newer kit, with the same address and the same programs: curl.exe from
     Windows fetches the kit zip into the kit home and `python -I <zip> --kit-home <kit home>` puts it in place (see
     kit_place.py). The address is the one in the launcher's copy in the kit home (set "KIT_SOURCE=...), or the
     launcher's test switch SEAT_KIT_SOURCE. When no address is known here, the kit already in place is used and the
     step says so; an address is never guessed. Offline, the kit already here is used, as the launcher does.
     Round 5: --no-update (the Startup shortcut passes it) skips this check entirely: a start at sign-in never
     downloads a kit and never runs a placer. It uses the kit already in place, or stops when there is none.
  4 and 5. seat_setup.py of the kit in use, with the launcher's arguments.
  6. Claude Code in the assistant's folder, with MCP_TIMEOUT=90000 and Python's and Claude Code's folders first on
     PATH, in this window. SEAT_KIT_DRY_OPEN=1 says what it would run instead (a test switch, as in the launcher).

Each step prints the launcher's own line. A stop prints "Stopped at step N: ..." and what to do, and waits for Enter
so the window does not close. Standard library only; nothing else from the kit is imported.
"""
import json
import os
import random
import re
import subprocess
import sys

FIRST_PROMPT = "Start my assistant: run the seat-start skill."
KIT_REL = os.path.join("plugins", "ml-seat-kit")
SETUP_REL = os.path.join(KIT_REL, "scripts", "seat_setup.py")
PLACER_REL = os.path.join(KIT_REL, "scripts", "kit_place.py")
PLUGIN_JSON = os.path.join(KIT_REL, ".claude-plugin", "plugin.json")
PLACEHOLDER = "PUT-KIT-ZIP-"
KIT_SOURCE_LINE = re.compile(r'^set "KIT_SOURCE=([^"\r\n]*)"\s*$', re.M | re.I)
NAME_OK = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}$")
AGAIN = "check that you are online and start your assistant again"
SEND = "If it stops here twice, send this window to whoever set up your assistant."
NO_UPDATE = "A start at sign-in never downloads a kit. A start you make yourself looks for a newer one."


class Stop(Exception):
    def __init__(self, step, why, todo):
        Exception.__init__(self, why)
        self.step, self.why, self.todo = step, why, todo


def say(text="", end="\n"):
    sys.stdout.write(text + end)
    sys.stdout.flush()


def pause():
    try:
        input("Press Enter to close this window.")
    except (EOFError, OSError):
        pass


def run(argv, **kw):
    """Every program this file starts goes through here, in this window (the console is inherited)."""
    sys.stdout.flush()
    return subprocess.call([str(a) for a in argv], **kw)


def command_prompt_todo(kit_home):
    """The Command Prompt line that works when this start cannot: the launcher's own copy in the kit home, which
    installs what is missing. A batch file typed in a Command Prompt is the door Windows leaves open."""
    launcher = os.path.join(kit_home, "Assistant.cmd")
    if os.path.isfile(launcher):
        return 'open a Command Prompt, type this line and press Enter: "%s"' % launcher
    return ("open a Command Prompt in the folder that holds the Assistant.cmd you downloaded, type Assistant.cmd and "
            "press Enter.")


def expand(text, env):
    """%NAME% replaced from env (any case), as cmd does; a name env does not have becomes empty."""
    upper = {k.upper(): v for k, v in env.items()}
    return re.sub(r"%(\w+)%", lambda m: upper.get(m.group(1).upper(), ""), text)


def find_claude(env):
    """(claude, where it was found) the way the launcher's :findclaude looks: the native install, then an npm install
    (claude.exe, then the claude.cmd shim), then the first claude.exe and then the first claude.cmd on PATH. (None,
    None) when there is none."""
    for spot, where in ((r"%USERPROFILE%\.local\bin\claude.exe", "native install"),
                        (r"%APPDATA%\npm\claude.exe", "npm install"), (r"%APPDATA%\npm\claude.cmd", "npm install")):
        path = expand(spot, env)
        if os.path.isfile(path):
            return path, where
    for name in ("claude.exe", "claude.cmd"):
        for d in (env.get("PATH") or "").split(os.pathsep):
            d = d.strip().strip('"')
            if d and os.path.isfile(os.path.join(d, name)):
                return os.path.join(d, name), "on PATH"
    return None, None


def kit_source(kit_home, env):
    """The kit's download address: the launcher's test switch, else the line in the launcher's copy in the kit home
    (the launcher copies itself there at every start). None when neither names one."""
    if env.get("SEAT_KIT_SOURCE"):
        return env["SEAT_KIT_SOURCE"]
    try:
        with open(os.path.join(kit_home, "Assistant.cmd"), "rb") as f:
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    m = KIT_SOURCE_LINE.search(text)
    if not m or not m.group(1).strip() or m.group(1).startswith(PLACEHOLDER):
        return None
    return m.group(1).strip()


def kit_version(kit_dir):
    try:
        with open(os.path.join(kit_dir, PLUGIN_JSON), encoding="utf-8") as f:
            v = json.load(f)["version"]
        return v if isinstance(v, str) and v else "unknown"
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def read_first_line(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.readline().strip()
    except OSError:
        return ""


def get_kit(kit_home, py, env, update=True):
    """Step 3: the launcher's check for a newer kit, then which kit is in use. Returns the kit folder. Stop on what
    stops the launcher's ordinary start. update False (--no-update, a start at sign-in): nothing is fetched and no
    placer runs; only the kit already in place is used."""
    say("Step 3 of 6: getting the assistant kit ... ", end="")
    source = kit_source(kit_home, env) if update else None
    tok = "%d%d" % (random.randint(0, 32767), random.randint(0, 32767))
    errf = os.path.join(kit_home, "dl-%s.txt" % tok)
    rc3, why = None, None
    if not update:
        say("not looked for")
        say("   " + NO_UPDATE)
    elif source is None:
        why = "No download address for the kit is known here, so no newer kit was looked for."
    elif os.path.isfile(os.path.join(source, ".claude-plugin", "marketplace.json")):
        rc3 = run([py, "-I", os.path.join(source, PLACER_REL), "--kit-home", kit_home, "--folder", source],
                  stderr=subprocess.DEVNULL)
    elif not source.lower().startswith("https://"):
        if not os.path.exists(source):
            why = "The kit file %s is not there." % source
        else:
            rc3 = run([py, "-I", source, "--kit-home", kit_home], stderr=subprocess.DEVNULL)
    else:
        dl = os.path.join(kit_home, "dl-%s.zip" % tok)
        curl = os.path.join(env.get("SystemRoot") or r"C:\Windows", "System32", "curl.exe")
        try:
            got = run([curl, "-fsSL", "--retry", "2", "--retry-delay", "1", "--stderr", errf, source, "-o", dl])
        except OSError:        # no curl.exe at all: the same as a download that did not work, never a stop
            got = None
        if got != 0:
            why = "The download did not work."
        else:
            rc3 = run([py, "-I", dl, "--kit-home", kit_home], stderr=subprocess.DEVNULL)
        _remove(dl)
    if why:
        say("not done")
        say("   " + why)
        try:
            with open(errf, encoding="utf-8", errors="replace") as f:
                for line in f.read().splitlines():
                    if line.strip():
                        say("   " + line)
        except OSError:
            pass
        say("   The kit folder is %s" % kit_home)
    elif rc3 != 0 and update:
        if rc3 != 3:
            say("not done")
            say("   The kit that was fetched could not put itself in place (a kit older than 0.1.4 cannot).")
        say("   The kit folder is %s" % kit_home)
    _remove(errf)
    pointer = os.path.join(kit_home, "kit.txt")
    active = read_first_line(pointer)
    kit_dir = None
    if active and NAME_OK.match(active) and os.path.isfile(os.path.join(kit_home, "kits", active, SETUP_REL)):
        kit_dir = os.path.join(kit_home, "kits", active)
    current = os.path.join(kit_home, "current")
    if rc3 != 0 and not os.path.exists(pointer) and os.path.isfile(os.path.join(current, SETUP_REL)):
        kit_dir = current
    todo = "%s. %s" % (AGAIN, SEND)
    if rc3 == 0 and kit_dir is None:
        raise Stop(3, "the new kit was put in place but kit.txt does not name it, so nothing was run",
                   "check that you are online, close any window or program using the kit folder named above, and "
                   "start your assistant again. " + SEND)
    if rc3 != 0 and os.path.exists(pointer) and kit_dir is None:
        raise Stop(3, "kit.txt names a kit folder that is not there", todo)
    if kit_dir is None:
        raise Stop(3, "could not get the assistant kit", todo)
    if rc3 != 0 and update:
        say("   Using the kit already on this laptop.")
    say("Kit in use: %s (%s)" % (kit_version(kit_dir), kit_dir))
    return kit_dir


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def start(kit_home, seat_home, ask, env, update=True):
    say("Step 1 of 6: checking for Claude Code ... ", end="")
    claude, where = find_claude(env)
    if claude is None:
        say("not found")
        raise Stop(1, "Claude Code was not found where the kit looks, and a start from the shortcut never installs "
                   "anything", command_prompt_todo(kit_home))
    say("found (%s: %s)" % (where, claude))
    say("Step 2 of 6: checking for Python ... ", end="")
    py = sys.executable
    if sys.version_info < (3, 9) or not os.path.isfile(py):
        say("no Python this kit can use")
        raise Stop(2, "this Python is older than 3.9, or it cannot say where it is", command_prompt_todo(kit_home))
    say("found")
    kit_dir = get_kit(kit_home, py, env, update)
    rc = run([py, "-I", os.path.join(kit_dir, SETUP_REL), "--claude", claude, "--kit-home", kit_home,
              "--seat-home", seat_home, "--desktop", env.get("SEAT_DESKTOP", "")] + (["--ask"] if ask else []))
    if rc != 0:
        return 1                               # seat_setup.py printed its own stop line
    name, _, leaf = read_first_line(os.path.join(kit_home, "last-seat.txt")).partition("|")
    seat = os.path.join(seat_home, leaf) if leaf else ""
    child = dict(env)
    child["PATH"] = os.pathsep.join([os.path.dirname(py), os.path.dirname(claude), env.get("PATH", "")])
    child["MCP_TIMEOUT"] = "90000"
    say("Step 6 of 6: opening your assistant, %s ..." % name)
    if env.get("SEAT_KIT_DRY_OPEN") == "1":
        say('[dry run] would run in "%s": "%s" -n "%s" "%s"' % (seat, claude, name, FIRST_PROMPT))
        return 0
    if not seat or not os.path.isdir(seat):
        raise Stop(6, "your assistant's folder is missing", "start your assistant again")
    run([claude, "-n", name, FIRST_PROMPT], cwd=seat, env=child)
    return 0


def main(argv=None, env=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    env = dict(os.environ if env is None else env)
    kit_home = env.get("SEAT_KIT_HOME") or expand(r"%LOCALAPPDATA%\seat-kit", env)
    seat_home = env.get("SEAT_HOME") or expand(r"%USERPROFILE%\Assistant", env)
    ask, update = False, True
    i = 0
    while i < len(argv):
        if argv[i] in ("--kit-home", "--seat-home") and i + 1 < len(argv):
            if argv[i] == "--kit-home":
                kit_home = argv[i + 1]
            else:
                seat_home = argv[i + 1]
            i += 2
            continue
        if argv[i].lower() == "setup":
            ask = True
        if argv[i].lower() == "--no-update":     # round 5: the Startup shortcut's start never downloads a kit
            update = False
        i += 1
    try:
        rc = start(kit_home, seat_home, ask, env, update)
    except Stop as e:
        say("")
        say("Stopped at step %d: %s." % (e.step, e.why))
        say("What to do: %s" % e.todo)
        pause()
        return 1
    except Exception as e:  # noqa: BLE001
        say("")
        say("Stopped: something unexpected went wrong (%s: %s)." % (type(e).__name__, str(e)[:160]))
        say("What to do: %s" % command_prompt_todo(kit_home))
        pause()
        return 1
    if rc != 0:
        pause()
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
