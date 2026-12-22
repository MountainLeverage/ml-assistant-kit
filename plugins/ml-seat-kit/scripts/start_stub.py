r"""Starts your assistant. The kit writes this file as <kit home>\start.py, and the kit's shortcuts open it with
Python (0.1.8). It runs scripts/start.py of the kit named in kit.txt, with --kit-home set to this file's folder, so a
shortcut keeps working when a newer kit is put in place. Standard library only.
"""
import os
import re
import runpy
import sys

HOME = os.path.dirname(os.path.abspath(__file__))
START = os.path.join("plugins", "ml-seat-kit", "scripts", "start.py")


def target(home=HOME):
    """The start.py of the kit in use, or None. kit.txt must name a folder directly under kits."""
    try:
        with open(os.path.join(home, "kit.txt"), encoding="ascii") as f:
            name = f.readline().strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not re.match(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}$", name):
        return None
    path = os.path.join(home, "kits", name, START)
    return path if os.path.isfile(path) else None


def todo(home=HOME):
    """start.command_prompt_todo's words (this file cannot import it): the kit home's launcher copy only when it is
    there. 0.1.10: a Mac's words on a Mac (Terminal and Assistant.command)."""
    if sys.platform != "win32":
        launcher = os.path.join(home, "Assistant.command")
        if os.path.isfile(launcher):
            return 'open Terminal, type this line and press Return: sh "%s"' % launcher
        return ("open Terminal, type sh and a space, drag the Assistant.command you downloaded into the Terminal "
                "window, and press Return.")
    launcher = os.path.join(home, "Assistant.cmd")
    if os.path.isfile(launcher):
        return 'open a Command Prompt, type this line and press Enter: "%s"' % launcher
    return ("open a Command Prompt in the folder that holds the Assistant.cmd you downloaded, type Assistant.cmd and "
            "press Enter.")


def main():
    path = target()
    if path is None:
        print("Stopped: the kit named in %s is not there, so your assistant was not started."
              % os.path.join(HOME, "kit.txt"))
        print("What to do: %s" % todo())
        try:
            input("Press Enter to close this window.")
        except (EOFError, OSError):
            pass
        return 1
    sys.argv = [path, "--kit-home", HOME] + sys.argv[1:]
    runpy.run_path(path, run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
