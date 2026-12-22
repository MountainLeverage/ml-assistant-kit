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
     0.1.9: the download runs only when its sha256 is the kit hash in the same copy (set "KIT_SHA256=...), the one
     make_kit.py stamped on the launcher that was handed out. A mismatch deletes the download and runs nothing; a
     copy with no hash (a seat first set up with 0.1.7 or 0.1.8) downloads nothing; a plain http address is never
     used. Each is said in one line, and the start goes on with the kit already in place, as when offline.
     0.1.9 push 3: with no hash, the start is routine, so step 3 ends "using the kit already on this laptop" with one
     neutral note; only when no usable kit is in place does it say not done and stop.
     0.1.9 fix round 1: a kit that matches but is OLDER than the kit in use (a kit-home copy left from an older
     launcher) is refused by its placer (exit 4), which says so in one line; the start goes on with the kit in use.
  4 and 5. seat_setup.py of the kit in use, with the launcher's arguments.
  6. Claude Code in the assistant's folder, with MCP_TIMEOUT=90000 and Python's and Claude Code's folders first on
     PATH, in this window. SEAT_KIT_DRY_OPEN=1 says what it would run instead (a test switch, as in the launcher).

Each step prints the launcher's own line. A stop prints "Stopped at step N: ..." and what to do, and waits for Enter
so the window does not close. Standard library only; nothing else from the kit is imported.
"""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys

FIRST_PROMPT = "Start my assistant: run the seat-start skill."
KIT_REL = os.path.join("plugins", "ml-seat-kit")
SETUP_REL = os.path.join(KIT_REL, "scripts", "seat_setup.py")
PLACER_REL = os.path.join(KIT_REL, "scripts", "kit_place.py")
PLUGIN_JSON = os.path.join(KIT_REL, ".claude-plugin", "plugin.json")
PLACEHOLDER = "PUT-KIT-ZIP-"
KIT_SOURCE_LINE = re.compile(r'^set "KIT_SOURCE=([^"\r\n]*)"\s*$', re.M | re.I)
KIT_SHA256_LINE = re.compile(r'^set "KIT_SHA256=([^"\r\n]*)"\s*$', re.M | re.I)
NO_PIN = "This launcher carries no kit hash, so no newer kit was looked for. Run a newer Assistant.cmd to update."
# 0.1.9 push 3: a seat whose kit-home copy has no pin (a 0.1.7 or 0.1.8 seat that reached 0.1.9 through the old unpinned
# address) starts this way EVERY time, so step 3 ends neutrally with one note. NO_PIN stays for a start that then stops.
IN_PLACE = "using the kit already on this laptop"
NO_PIN_NOTE = ("This launcher carries no kit hash, so it does not look for a newer kit; a newer Assistant.cmd from "
               "whoever set up your assistant does.")
NO_HTTP = ("This launcher downloads a kit only over https, and its address starts with http://, so nothing was "
           "downloaded.")
# 0.1.9 push 2: a new release put up at the SAME address makes every seat holding the old pin print this at each start,
# so it says a newer kit is as likely as a changed one (README: each release gets its own address).
MISMATCH = ("The kit at the download address is not the one this launcher was made for (expected %s, found %s). It may "
            "be a newer kit, or it may have been changed. It was not used, and the download was removed. Ask whoever "
            "gave you the kit.")
NAME_OK = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}$")
PLACER_SAID = (3, 4)   # kit_place.py exit codes after which it has printed its own reason (4: an older kit refused)
AGAIN = "check that you are online and start your assistant again"
SEND = "If it stops here twice, send this window to whoever set up your assistant."
NO_UPDATE = "A start at sign-in never downloads a kit. A start you make yourself looks for a newer one."
# 0.1.10, a Mac: the launcher there is Assistant.command (a shell file), and Claude Code is looked for on PATH first,
# then in these places, in order. NOT VERIFIED on a real Mac: the native installer's ~/.local/bin/claude and Homebrew's
# two bin folders (Apple silicon, then Intel; npm's global install also lands in one of them) are general knowledge,
# to be confirmed by the first run of the Mac launcher. "~" is HOME from the environment.
MAC_LAUNCHER = "Assistant.command"
MAC_CLAUDE = ((("~", ".local", "bin", "claude"), "native install"),
              (("/opt/homebrew/bin/claude",), "Homebrew install"),
              (("/usr/local/bin/claude",), "Homebrew or npm install"),
              (("~", ".claude", "local", "claude"), "older local install"))   # reached by a shell alias, not on PATH
MAC_CURL = "/usr/bin/curl"   # the curl macOS ships, when none is on PATH
# 0.1.10 (item 4): on a Mac the launcher's copy in the kit home is Assistant.command, a shell file, and it holds its
# address and kit hash in shell lines (make_kit.py stamps them the same way as the .cmd's).
MAC_SOURCE_LINE = re.compile(r"^KIT_SOURCE='([^'\r\n]*)'\s*$", re.M)
MAC_SHA256_LINE = re.compile(r"^KIT_SHA256='([^'\r\n]*)'\s*$", re.M)


def windows():
    """0.1.10: True on Windows. Read at each call, so every guard below follows the system this runs on."""
    return sys.platform == "win32"


def launcher_name():
    """The launcher a person downloads on this system: Assistant.cmd on Windows, Assistant.command on a Mac."""
    return "Assistant.cmd" if windows() else MAC_LAUNCHER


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
    installs what is missing. A batch file typed in a Command Prompt is the door Windows leaves open. 0.1.10: on a Mac,
    the same in Terminal with Assistant.command; a Mac is never told to open a Command Prompt."""
    if not windows():
        launcher = os.path.join(kit_home, MAC_LAUNCHER)
        if os.path.isfile(launcher):
            return 'open Terminal, type this line and press Return: sh "%s"' % launcher
        return ("open Terminal, type sh and a space, drag the %s you downloaded into the Terminal window, and "
                "press Return." % MAC_LAUNCHER)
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
    None) when there is none. 0.1.10, off Windows: `claude` on PATH first, then MAC_CLAUDE in order (NOT VERIFIED on a
    real Mac, see there); a place counts only when it holds a file that may be run."""
    if not windows():
        found = shutil.which("claude", path=env.get("PATH") or "")
        if found:
            return found, "on PATH"
        home = env.get("HOME") or ""
        for parts, where in MAC_CLAUDE:
            if parts[0] == "~" and not home:
                continue
            path = os.path.join(home, *parts[1:]) if parts[0] == "~" else os.path.join(*parts)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path, where
        return None, None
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


def own_words(text):
    """0.1.10: a line that names the launcher or the PC names this system's (Assistant.command and "Mac" on a Mac)."""
    if windows():
        return text
    return text.replace("Assistant.cmd", MAC_LAUNCHER).replace("this PC", "this Mac").replace("a PC", "a Mac")


def _launcher_copy(kit_home):
    """The launcher's copy in the kit home: Assistant.cmd on Windows; 0.1.10, Assistant.command on a Mac (the Mac
    launcher copies itself there at every ordinary start, as Assistant.cmd does)."""
    try:
        with open(os.path.join(kit_home, launcher_name()), "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def kit_source(kit_home, env):
    """The kit's download address: the launcher's test switch, else the line in the launcher's copy in the kit home
    (the launcher copies itself there at every start). None when neither names one."""
    if env.get("SEAT_KIT_SOURCE"):
        return env["SEAT_KIT_SOURCE"]
    m = (KIT_SOURCE_LINE if windows() else MAC_SOURCE_LINE).search(_launcher_copy(kit_home))
    if not m or not m.group(1).strip() or m.group(1).startswith(PLACEHOLDER):
        return None
    return m.group(1).strip()


def kit_pin(kit_home):
    """0.1.9: the kit hash in the launcher's copy in the kit home (set "KIT_SHA256=..."), or None when there is none:
    no line (a copy from before 0.1.9), an empty one, or the placeholder (the copy inside the zip). 0.1.10, a Mac: the
    KIT_SHA256='...' line of the Assistant.command copy."""
    m = (KIT_SHA256_LINE if windows() else MAC_SHA256_LINE).search(_launcher_copy(kit_home))
    pin = m.group(1).strip() if m else ""
    return None if not pin or pin.upper().startswith("PUT-") else pin


def sha256_of(path):
    """The file's sha256 in lower-case hex, or None when it cannot be read."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def system_root(env):
    """Windows' folder from the environment, its name in any letter case (an environment may say SYSTEMROOT)."""
    for k, v in env.items():
        if k.upper() == "SYSTEMROOT" and v:
            return v
    return r"C:\Windows"


def curl_program(env):
    """Windows' own curl.exe under SystemRoot (as the launcher); 0.1.10, a Mac: the curl on PATH, else macOS's own."""
    if windows():
        return os.path.join(system_root(env), "System32", "curl.exe")
    return shutil.which("curl", path=env.get("PATH") or "") or MAC_CURL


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
    rc3, why, no_pin = None, None, False
    if not update:
        say("not looked for")
        say("   " + NO_UPDATE)
    elif source is None:
        why = "No download address for the kit is known here, so no newer kit was looked for."
    elif os.path.isfile(os.path.join(source, ".claude-plugin", "marketplace.json")):
        rc3 = run([py, "-I", os.path.join(source, PLACER_REL), "--kit-home", kit_home, "--folder", source],
                  stderr=subprocess.DEVNULL)
    elif source.lower().startswith("http://"):
        why = NO_HTTP
    elif not source.lower().startswith("https://"):
        if not os.path.exists(source):
            why = "The kit file %s is not there." % source
        else:
            rc3 = run([py, "-I", source, "--kit-home", kit_home], stderr=subprocess.DEVNULL)
    elif kit_pin(kit_home) is None:
        no_pin = True          # said below, once it is known whether a kit is in place to go on with
    else:
        pin = kit_pin(kit_home)
        dl = os.path.join(kit_home, "dl-%s.zip" % tok)
        curl = curl_program(env)
        try:
            got = run([curl, "-fsSL", "--proto", "=https", "--proto-redir", "=https", "--retry", "2", "--retry-delay",
                       "1", "--stderr", errf, source, "-o", dl])
        except OSError:        # no curl.exe at all: the same as a download that did not work, never a stop
            got = None
        found = sha256_of(dl) if got == 0 else None
        if got != 0:
            why = "The download did not work."
        elif found is None or found.lower() != pin.lower():
            why = MISMATCH % (pin[:12], found[:12] if found else "none")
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
    elif rc3 != 0 and update and not no_pin:
        # 3: the placer said why it could not; 4 (0.1.9): it said, in one line, that the kit offered is older than the
        # one in use, which it kept. Either way the start goes on with the kit in use, never a stop.
        if rc3 not in PLACER_SAID:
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
    if no_pin and kit_dir is None:
        say("not done")
        say("   " + own_words(NO_PIN))
        say("   The kit folder is %s" % kit_home)
    elif no_pin:
        say(IN_PLACE)
        say("   " + own_words(NO_PIN_NOTE))
    if rc3 == 0 and kit_dir is None:
        raise Stop(3, "the new kit was put in place but kit.txt does not name it, so nothing was run",
                   "check that you are online, close any window or program using the kit folder named above, and "
                   "start your assistant again. " + SEND)
    if rc3 != 0 and os.path.exists(pointer) and kit_dir is None:
        raise Stop(3, "kit.txt names a kit folder that is not there", todo)
    if kit_dir is None:
        raise Stop(3, "could not get the assistant kit", todo)
    if rc3 != 0 and update and not no_pin:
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
    if windows():
        kit_home = env.get("SEAT_KIT_HOME") or expand(r"%LOCALAPPDATA%\seat-kit", env)
        seat_home = env.get("SEAT_HOME") or expand(r"%USERPROFILE%\Assistant", env)
    else:   # 0.1.10: a Mac's places, from HOME (the Mac launcher must use the same)
        home = env.get("HOME") or os.path.expanduser("~")
        kit_home = env.get("SEAT_KIT_HOME") or os.path.join(home, "Library", "Application Support", "seat-kit")
        seat_home = env.get("SEAT_HOME") or os.path.join(home, "Assistant")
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
