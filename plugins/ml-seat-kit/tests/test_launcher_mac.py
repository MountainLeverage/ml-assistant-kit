"""The Mac launcher, launcher/Assistant.command (0.1.10): a POSIX sh file that makes the same decisions as
Assistant.cmd, with no installer. Three kinds of check:

- Text (every system): LF only, a #!/bin/sh first line, no bash-only syntax, every $ expansion inside double quotes,
  no eval, no sudo, nothing piped into a shell, deletes only its own download, one placeholder for the address and
  one for the kit hash.
- Parity (every system): a table of Assistant.cmd's decisions, each with the line it prints and the line the Mac
  launcher prints for the same decision, pinned against both files' text.
- Runs (where a POSIX sh is on PATH: always on a Mac, as /bin/sh; on Windows only in the release build, with Git Bash's
  sh on PATH, and that sh is bash 5 in POSIX mode, not the Mac's /bin/sh): the launcher end to end in a made-up home folder, with a
  stand-in python3 (it records its arguments and runs this Python), a stand-in curl (records, copies a zip the test
  made, or fails like curl; never the network) and a stand-in claude (records; never a real Claude Code). Nothing is
  downloaded, installed, signed in to or opened, and nothing is written outside the test's own temp folder.
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests import _helpers
from tests.test_kit_place import LAUNCHER, NEED, kit_files, make_tree
import seat_remove
import start

sys.path.insert(0, str(_helpers.KIT / "tools"))
import make_kit  # noqa: E402

WIN = sys.platform == "win32"
MAC_FILE = LAUNCHER / "Assistant.command"
CMD_FILE = LAUNCHER / "Assistant.cmd"
ADDRESS = "https://kits.example.com/seat-kit.zip"
ALLOWED = '${1+"$@"}'   # "$@" for an old bash under set -u (macOS's /bin/sh is bash 3.2): the one unquoted form


def mac_text():
    return MAC_FILE.read_bytes().decode("utf-8")


def cmd_text():
    return CMD_FILE.read_bytes().decode("utf-8").replace("\r\n", "\n")


def scan(src):
    """Walks a POSIX sh text. Returns (unquoted, skeleton, code): each $ expansion or backquote outside double quotes
    as (line, text); the text with comments removed and every quoted part blanked (quote marks kept); and the text
    with only the comments removed."""
    bad, skel, code = [], [], []
    stack = ["top"]
    i, n, line = 0, len(src), 1
    while i < n:
        c, ctx = src[i], stack[-1]
        if ctx == "sq":
            if c == "'":
                stack.pop()
            skel.append(c if c in "'\n" else " ")
            code.append(c)
            line += c == "\n"
            i += 1
            continue
        if c == "\\" and i + 1 < n:
            pair = src[i:i + 2]
            skel.append(pair if ctx in ("top", "cmd") else "  ")
            code.append(pair)
            line += pair[1] == "\n"
            i += 2
            continue
        if c == "`":
            bad.append((line, "`"))
        if ctx in ("top", "cmd") and c == "#" and (i == 0 or src[i - 1] in " \t\n;(|&"):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "$" and ctx != "dq" and src.startswith(ALLOWED, i):
            skel.append(ALLOWED)
            code.append(ALLOWED)
            i += len(ALLOWED)
            continue
        if c == "$" and i + 1 < n:
            nxt = src[i + 1]
            if nxt in "({" or nxt.isalnum() or nxt in "_@*#?$!-":
                if ctx != "dq":
                    bad.append((line, src[i:i + 12].split("\n")[0]))
                stack.append({"(": "cmd", "{": "param"}.get(nxt, ctx))
                if nxt not in "({":
                    stack.pop()
                skel.append("$" + nxt if ctx != "dq" else "  ")
                code.append(src[i:i + 2])
                i += 2
                continue
        if ctx == "dq":
            if c == '"':
                stack.pop()
            skel.append(c if c in '"\n' else " ")
        elif ctx == "param":
            if c == "}":
                stack.pop()
            elif c == '"':
                stack.append("dq")
            skel.append(" " if c not in '"\n' else c)
        else:
            if c == "'":
                stack.append("sq")
            elif c == '"':
                stack.append("dq")
            elif c == ")" and ctx == "cmd":
                stack.pop()
            skel.append(c)
        code.append(c)
        line += c == "\n"
        i += 1
    return bad, "".join(skel), "".join(code)


class MacLauncherText(unittest.TestCase):
    """Read, not run, so it holds on every system."""

    def test_it_is_lf_only_and_starts_with_bin_sh(self):
        data = MAC_FILE.read_bytes()
        self.assertTrue(data.startswith(b"#!/bin/sh\n"), data[:40])
        self.assertNotIn(b"\r", data)                     # a CR after #!/bin/sh makes the file fail to start
        self.assertTrue(data.endswith(b"\n"))
        data.decode("ascii")                              # plain ASCII: no encoding question on any Mac

    def test_git_keeps_it_lf(self):
        attrs = (_helpers.KIT / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("*.command text eol=lf", attrs)

    def test_the_kit_build_ships_it_lf_and_runnable(self):
        crlf = MAC_FILE.read_bytes().replace(b"\n", b"\r\n")        # a Windows checkout without the attribute
        self.assertNotIn(b"\r", make_kit.stamp(crlf, ADDRESS, "Assistant.command"))
        self.assertNotIn(b"\r", make_kit.stamp_release(crlf, ADDRESS, "0" * 64, "Assistant.command"))
        self.assertIn(b"\r\n", make_kit.stamp(CMD_FILE.read_bytes(), ADDRESS, "Assistant.cmd"))
        for name in make_kit.EXECUTABLE:
            info, data = make_kit.zip_entry(name, crlf)
            self.assertEqual((info.create_system, info.external_attr >> 16), (3, 0o100755), name)
            self.assertNotIn(b"\r", data)
        self.assertEqual(make_kit.zip_entry("plugins/ml-seat-kit/README.md", b"x\r\n"),
                         ("plugins/ml-seat-kit/README.md", b"x\r\n"))

    def test_every_expansion_is_inside_double_quotes(self):
        bad, _, _ = scan(mac_text())
        self.assertEqual(bad, [])

    def test_the_quote_check_finds_what_it_should(self):
        """The check above, on small texts: it must catch an unquoted expansion and let a quoted one pass."""
        self.assertEqual(scan('echo "$a"\nx="${b%"$c"}"\ny="$(cd -- "$d" && pwd)"\n')[0], [])
        for src in ('cp $a b\n', 'x=${b}\n', 'y=$(pwd)\n', 'z="$(cd $d)"\n', 'w="${a:-$b}"\n', 'v=`pwd`\n'):
            self.assertNotEqual(scan(src)[0], [], src)
        self.assertEqual(scan("# $a is a comment\nsay '$b'\n")[0], [])

    def test_no_bash_only_syntax(self):
        _, skel, code = scan(mac_text())
        for label, rx in (("[[", r"\[\["), ("]]", r"\]\]"), ("function", r"\bfunction\b"), ("source", r"\bsource\b"),
                          ("echo", r"\becho\b"), ("process substitution", r"[<>]\("), ("local", r"\blocal\b"),
                          ("==", r"=="), ("declare", r"\b(declare|typeset|let)\b"), ("&>", r"&>"), ("|&", r"\|&"),
                          ("pushd", r"\b(pushd|popd)\b"), ("an array", r"\w=\("), ("$'' or $\"\"", r"\$['\"]"),
                          ("-ef", r"\s-(ef|nt|ot)\s"), ("arithmetic", r"\$\(\("),
                          ("select", r"(?m)(^|[;&|])\s*select\s")):
            self.assertIsNone(re.search(rx, skel), label)
        for label, rx in (("substring or replace", r"\$\{[A-Za-z_][A-Za-z0-9_]*(:[^-=?+]|/|\^|,)"),
                          ("indirect", r"\$\{!"), ("array index", r"\[@\]"), ("RANDOM", r"\bRANDOM\b"),
                          ("echo -e", r"echo -e")):
            self.assertIsNone(re.search(rx, code), label)

    def test_no_eval_no_sudo_nothing_piped_into_a_shell(self):
        _, skel, _ = scan(mac_text())
        for label, rx in (("eval", r"\beval\b"), ("sudo", r"\bsudo\b"), ("a pipe into a shell", r"\|\s*\w*sh\b"),
                          ("exec", r"\bexec\b"), ("installer", r"\b(installer|brew|pip3?|softwareupdate)\b")):
            self.assertIsNone(re.search(rx, skel), label)
        self.assertIn("\nset -u\n", mac_text())

    def test_it_deletes_only_its_own_download_and_half_made_copy(self):
        code = scan(mac_text())[2]
        rms = re.findall(r"\brm\b[^\n;|&]*", code)
        self.assertEqual(sorted(set(rms)), ['rm -f -- "$DLZIP"', 'rm -f -- "$ERRF"',
                                            'rm -f -- "$KIT_HOME/Assistant.command.new-$TOK"'])
        self.assertIn('DLZIP="$KIT_HOME/dl-$TOK.zip"', code)
        self.assertIn('ERRF="$KIT_HOME/dl-$TOK.txt"', code)
        self.assertNotRegex(code, r"\b(rmdir|unlink)\b")

    def test_one_address_one_kit_hash_and_this_kits_version(self):
        lines = mac_text().split("\n")
        i = lines.index("KIT_SOURCE='PUT-KIT-ZIP-ADDRESS-HERE'")
        self.assertEqual(lines[i + 1], "KIT_SHA256='%s'" % ("PUT-KIT-" + "SHA256-HERE"))
        self.assertEqual(lines[i + 2], make_kit.kit_need_lines(NEED)["Assistant.command"].decode("ascii"))
        data = MAC_FILE.read_bytes()
        self.assertEqual(data.count(make_kit.PLACEHOLDER), 1)
        self.assertEqual(data.count(make_kit.SHA_PLACEHOLDER), 1)

    def test_every_kit_zip_curl_line_is_https_only(self):
        kit = [ln for ln in mac_text().split("\n") if '"$CURL"' in ln and "-fsSL" in ln]
        self.assertEqual(len(kit), 1)
        self.assertIn(' --proto =https --proto-redir =https ', kit[0])
        self.assertIn('"$KIT_SOURCE" -o "$DLZIP"', kit[0])

    def test_the_default_folders_are_start_pys(self):
        text = mac_text()
        self.assertIn('KIT_HOME="$HOME/Library/Application Support/seat-kit"', text)
        self.assertIn('SEATS="$HOME/Assistant"', text)
        self.assertEqual(start.MAC_LAUNCHER, MAC_FILE.name)

    def test_the_lines_shared_with_start_py_and_the_kit_are_the_same_words(self):
        flat = " ".join(mac_text().split())
        with mock.patch.object(sys, "platform", "darwin"):
            for line in (start.own_words(start.NO_PIN), start.own_words(start.NO_PIN_NOTE), start.NO_HTTP,
                         start.IN_PLACE, start.FIRST_PROMPT):
                self.assertIn(line, flat)
        mismatch = start.MISMATCH % ("$pc_want", "$pc_found")
        self.assertIn(mismatch, flat)
        self.assertIn(seat_remove.MAC_REFUSED, flat)
        self.assertIn("What to do: " + seat_remove.MAC_TODO, flat)

    def test_a_stop_says_start_it_the_same_way_never_double_click(self):
        """A downloaded file has no runnable mark, so a double-click may be refused: the first-time steps use sh."""
        code = scan(mac_text())[2]
        self.assertNotIn("double-click", code)
        self.assertIn('AGAIN="start this file again the same way you started it now"', code)
        self.assertEqual(code.count("$AGAIN"), 6)

    def test_claude_code_is_looked_for_in_start_pys_places_in_its_order(self):
        block = mac_text().split("for fc_spot in ", 1)[1].split("; do", 1)[0]
        spots = [tuple(x.split("|")) for x in re.findall(r'"([^"]+)"', block)]
        want = [("/".join(("$HOME",) + parts[1:] if parts[0] == "~" else parts), where)
                for parts, where in start.MAC_CLAUDE]
        self.assertEqual(spots, want)
        self.assertEqual(spots[-1], ("$HOME/.claude/local/claude", "older local install"))

    def test_start_py_reads_the_address_and_hash_from_the_mac_copy(self):
        """Item 4: on a Mac, start.py's ordinary start takes the address and kit hash from the Assistant.command copy
        the launcher leaves in the kit folder, as it does from the Assistant.cmd copy on Windows."""
        with tempfile.TemporaryDirectory() as td:
            kh = _helpers.real(td)
            (kh / "Assistant.command").write_bytes(make_kit.stamp_release(MAC_FILE.read_bytes(), ADDRESS, "ab" * 32,
                                                                          "Assistant.command"))
            (kh / "Assistant.cmd").write_bytes(make_kit.stamp_release(CMD_FILE.read_bytes(), "https://other.example"
                                                                      ".com/k.zip", "cd" * 32))
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertEqual((start.kit_source(str(kh), {}), start.kit_pin(str(kh))), (ADDRESS, "ab" * 32))
            with mock.patch.object(sys, "platform", "win32"):
                self.assertEqual(start.kit_pin(str(kh)), "cd" * 32)
            (kh / "Assistant.command").write_bytes(make_kit.stamp(MAC_FILE.read_bytes(), ADDRESS, "Assistant.command"))
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertEqual((start.kit_source(str(kh), {}), start.kit_pin(str(kh))), (ADDRESS, None))
            (kh / "Assistant.command").write_bytes(MAC_FILE.read_bytes())                    # the repo's: no address
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertEqual((start.kit_source(str(kh), {}), start.kit_pin(str(kh))), (None, None))

    def test_an_address_a_launcher_cannot_quote_is_refused(self):
        for bad in ("https://x.example/a'b.zip", "https://x.example/a b.zip", 'https://x.example/"a.zip',
                    "https://x.example/%TEMP%.zip", "https://x.example/$HOME.zip"):
            with self.assertRaises(SystemExit) as caught:
                make_kit.stamp(MAC_FILE.read_bytes(), bad, "Assistant.command")
            self.assertIn("REFUSED", str(caught.exception))


# Assistant.cmd's decisions, each with the line it prints and the Mac launcher's line for the same decision. Where a
# word differs, it is the system's own (a PC or a Mac, Assistant.cmd or Assistant.command), or the Mac launcher installs
# nothing where Assistant.cmd would.
DECISIONS = [
    ("Claude Code found", "echo found (%CFROM%: %CLAUDE%)", 'say "found ($CFROM: $CLAUDE)"'),
    ("Claude Code missing in selftest or adopt", "not found where the kit looks; %NOINST% does not install it",
     "not found where the kit looks; $NOINST does not install it"),
    ("Claude Code missing in a start: the .cmd installs it, the Mac launcher stops",
     "https://claude.ai/install.cmd",
     "Claude Code was not found where the kit looks, and this launcher installs nothing on a Mac"),
    ("Python found", "if defined PY echo found", 'say "found"'),
    ("Python too old", '-c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"',
     '-c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)"'),
    ("Python missing or too old", "echo no Python this kit can use", 'say "no Python this kit can use"'),
    ("Python missing: what was found", "echo    found, not used: %%p", 'say "   found, not used: ${REJECTED%%|*}"'),
    ("Python missing: nothing found", "echo    found: no Python at all", 'say "   found: no Python at all"'),
    ("Python missing in a start: the .cmd installs it with winget, the Mac launcher stops", "%PYGET%",
     "this launcher installs nothing, so nothing was changed"),
    ("Python saved for the next start", '>"%KIT_HOME%\\python.txt" echo(%PY%', '> "$KIT_HOME/python.txt"'),
    ("no download address", "This launcher has no download address.", "This launcher has no download address."),
    ("a kit folder named", '"%KIT_SOURCE%\\.claude-plugin\\marketplace.json"',
     '"$KIT_SOURCE/.claude-plugin/marketplace.json"'),
    ("a plain http address", "and its address starts with http://, so nothing was downloaded.",
     "and its address starts with http://, so nothing was downloaded."),
    ("https with no kit hash, a start", "echo using the kit already on this laptop",
     'say "using the kit already on this laptop"'),
    ("https with no kit hash, selftest or adopt", "so no newer kit was looked for. Run a newer Assistant.cmd to update.",
     "so no newer kit was looked for. Run a newer Assistant.command to update."),
    ("the download fails", "The download did not work.", "The download did not work."),
    ("the download is not the kit this launcher was made for",
     "The kit at the download address is not the one this launcher was made for (expected %PIN:~0,12%, found %FOUND%)",
     "The kit at the download address is not the one this launcher was made for (expected $pc_want, found $pc_found)"),
    ("the download matches: the zip places itself", '"%PY%" -I "%DLZIP%" --kit-home "%KIT_HOME%"',
     '"$PY" -I "$DLZIP" --kit-home "$KIT_HOME"'),
    ("the placer could not", "(a kit older than 0.1.4 cannot).", "(a kit older than 0.1.4 cannot)."),
    ("placed, but kit.txt does not name it", "the new kit was put in place but kit.txt does not name it",
     "the new kit was put in place but kit.txt does not name it"),
    ("selftest or adopt: the newest kit not got, an older one here",
     "and the kit already on this PC (%KV%) is never used for %NOINST%, so nothing was run",
     "and the kit already on this Mac ($KV) is never used for $NOINST, so nothing was run"),
    ("selftest or adopt: the kit placed is too old", "and %NOINST% needs kit %KIT_NEED% or newer, so nothing was run",
     "and $NOINST needs kit $KIT_NEED or newer, so nothing was run"),
    ("a start: kit.txt names a missing folder", "kit.txt names a kit folder that is not there",
     "kit.txt names a kit folder that is not there"),
    ("a start: no kit at all", "could not get the assistant kit", "could not get the assistant kit"),
    ("a start: no newer kit, the one here is used", "echo    Using the kit already on this laptop.",
     'say "   Using the kit already on this laptop."'),
    ("the kit in use, said before it runs", "echo Kit in use: %KV% (%KITDIR%)", 'say "Kit in use: $KV ($KITDIR)"'),
    ("the launcher copy kept in the kit folder", 'copy /y "%~f0" "%KIT_HOME%\\Assistant.cmd"',
     '"$KIT_HOME/Assistant.command"'),
    ("steps 4 and 5", '--claude "%CLAUDE%" --kit-home "%KIT_HOME%" --seat-home "%SEATS%" --desktop "%SEAT_DESKTOP%"',
     '--claude "$CLAUDE" --kit-home "$KIT_HOME" --seat-home "$SEATS" --desktop "${SEAT_DESKTOP-}"'),
    ("setup asks the questions again", 'set "ASK=--ask"', "set -- --ask"),
    ("selftest", 'seat_setup.py" selftest --kit-home "%KIT_HOME%"', '"$SETUP" selftest --kit-home "$KIT_HOME"'),
    ("adopt", 'seat_setup.py" adopt --claude "%CLAUDE%" --kit-home "%KIT_HOME%" --seat-home "%SEATS%" --launcher "%~f0"',
     '"$SETUP" adopt --claude "$CLAUDE" --kit-home "$KIT_HOME" --seat-home "$SEATS" --launcher "$SELF"'),
    ("remove: the .cmd runs it, the Mac launcher refuses it first", ":kitremove", seat_remove.MAC_REFUSED),
    ("MCP_TIMEOUT", 'set "MCP_TIMEOUT=90000"', 'MCP_TIMEOUT="90000"'),
    ("dry open", '[dry run] would run in "%SEAT_DIR%": "%CLAUDE%" -n "%SEAT_NAME%" '
                 '"Start my assistant: run the seat-start skill."',
     '\'[dry run] would run in "%s": "%s" -n "%s" "%s"\\n\' "$SEAT_DIR" "$CLAUDE" "$SEAT_NAME" "$FIRST_PROMPT"'),
    ("the assistant's folder missing", "your assistant's folder is missing", "your assistant's folder is missing"),
    ("a normal close of Claude Code", 'set "NORMAL_END=0 129"', 'NORMAL_END="0 129"'),
    ("any other close", "Claude Code ended with code %RC6%, so your assistant is not open",
     "Claude Code ended with code $RC6, so your assistant is not open"),
    ("every stop", "echo Stopped at step %N%: %WHY%.", 'say "Stopped at step $1: $2."'),
]


class DecisionParity(unittest.TestCase):
    def test_each_decision_is_in_both_launchers(self):
        cmd, mac = cmd_text(), mac_text()
        for what, in_cmd, in_mac in DECISIONS:
            with self.subTest(what):
                self.assertIn(in_cmd, cmd, "Assistant.cmd")
                self.assertIn(in_mac, mac, "Assistant.command")

    def test_the_table_covers_the_decisions_asked_for(self):
        names = " | ".join(d[0] for d in DECISIONS)
        for word in ("Python missing", "Python too old", "the kit in use", "no kit at all", "the download fails",
                     "not the kit this launcher was made for", "dry open"):
            self.assertIn(word, names)


def sh_program():
    """A POSIX sh to run the launcher with, and the folder of the tools it uses beside it; (None, why) when there is
    none here."""
    if os.environ.get("SEAT_KIT_SHORT_TEMP_RUN") == "1":
        return None, "the launcher runs set their own folders; they run once, in the main run"
    if WIN and not _helpers.release_build():      # a person's Windows start never depends on some sh on their PATH
        return None, "this is the Mac launcher; on Windows it is run only when the kit is built"
    sh = "/bin/sh" if not WIN and os.path.isfile("/bin/sh") else shutil.which("sh")
    if not sh:
        return None, ("no POSIX sh on this system's PATH (on Windows, Git Bash's sh when it is on PATH; on a Mac, "
                      "/bin/sh)")
    folder = os.path.dirname(sh)
    for tool in ("mkdir", "cp", "mv", "rm"):
        if not (shutil.which(tool, path=folder) or (not WIN and shutil.which(tool, path="/bin"))):
            return None, "the sh found here (%s) has no %s beside it" % (sh, tool)
    return sh, None


class MacRunsOnWindows(unittest.TestCase):
    def test_a_persons_windows_self_test_never_runs_the_mac_launcher(self):
        with mock.patch.object(sys.modules[__name__], "WIN", True), mock.patch.dict(os.environ):
            os.environ.pop(_helpers.RELEASE_BUILD, None)
            os.environ.pop("SEAT_KIT_SHORT_TEMP_RUN", None)
            with mock.patch.object(shutil, "which", side_effect=AssertionError("no sh is looked for")):
                self.assertEqual(sh_program(), (None, "this is the Mac launcher; on Windows it is run only when the kit "
                                                      "is built"))


def posix(path):
    """A path as the sh on this system takes it: the same on a Mac; with forward slashes on Windows."""
    return pathlib.Path(path).as_posix()


CURL_STUB = r'''import json, os, shutil, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "curl-calls.jsonl"), "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
a = sys.argv[1:]
serve = os.path.join(here, "serve.zip")
if not os.path.isfile(serve):
    with open(a[a.index("--stderr") + 1], "w", encoding="utf-8") as f:
        f.write("curl: (6) Could not resolve host: kits.example.com\n")
    sys.exit(6)
shutil.copyfile(serve, a[a.index("-o") + 1])
'''


class MacLauncherRuns(unittest.TestCase):
    """Assistant.command end to end under a real POSIX sh, with stand-ins for python3, curl and claude."""

    def setUp(self):
        sh, why = sh_program()
        if sh is None:
            self.skipTest(why)
        self.sh = sh
        self.td = tempfile.TemporaryDirectory()
        self.base = _helpers.real(self.td) / "with space"
        self.home = self.base / "home"
        self.kh = self.base / "kit home"
        self.seats = self.base / "seats"
        self.fake = self.base / "fake bin"
        self.dl = self.base / "Downloads"
        self.elsewhere = self.home            # a double-click starts the file in the home folder
        for d in (self.home, self.fake, self.dl):
            d.mkdir(parents=True)
        self.write_fake("python3", '#!/bin/sh\nprintf \'%%s\\n\' "$*" >> "%s"\nexec "%s" "$@"\n'
                        % (posix(self.fake / "python3-calls.txt"), posix(sys.executable)))
        self.write_fake("curl", '#!/bin/sh\nexec "%s" -I "%s" "$@"\n'
                        % (posix(sys.executable), posix(self.fake / "curl_stub.py")))
        self.claude_exits(0)
        (self.fake / "curl_stub.py").write_text(CURL_STUB, encoding="utf-8")
        self.serve(kit_files(NEED))

    def tearDown(self):
        self.td.cleanup()

    def write_fake(self, name, text):
        p = self.fake / name
        p.write_bytes(text.encode("utf-8"))
        os.chmod(str(p), 0o755)
        return p

    def claude_exits(self, code):
        self.write_fake("claude", '#!/bin/sh\nprintf \'%%s\\n\' "$*" >> "%s"\nexit %d\n'
                        % (posix(self.fake / "claude-calls.txt"), code))

    def serve(self, files):
        import zipfile
        with zipfile.ZipFile(str(self.fake / "serve.zip"), "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in sorted(files.items()):
                z.writestr(name, data)
        self.pin = hashlib.sha256((self.fake / "serve.zip").read_bytes()).hexdigest()

    def installed(self, version="0.1.3"):
        """A kit already in the kit folder, put there by an earlier start."""
        make_tree(self.kh / "kits" / version, version)
        (self.kh / "kits" / version / ".kit-ready").write_text("x\n", encoding="ascii")
        (self.kh / "kit.txt").write_bytes(version.encode("ascii") + b"\n")

    def env(self, extra=None):
        tools = os.path.dirname(self.sh)
        path = [str(self.fake), tools] + ([] if WIN or tools == "/bin" else ["/bin"])
        env = {"HOME": posix(self.home), "PATH": os.pathsep.join(path), "SEAT_KIT_HOME": posix(self.kh),
               "SEAT_HOME": posix(self.seats), "SEAT_KIT_DRY_OPEN": "1", "LC_ALL": "C"}
        if WIN:   # what Python and Git Bash need to start on Windows; nothing of the real profile
            for k in ("SystemRoot", "windir", "COMSPEC"):
                if os.environ.get(k):
                    env[k] = os.environ[k]
            env["TEMP"] = env["TMP"] = str(self.base)
        else:
            env["TMPDIR"] = str(self.base)
        env.update(extra or {})
        return env

    def launch(self, *args, source=ADDRESS, pin=None, extra=None, launcher=None, cwd=None, relative=False):
        """Run a stamped copy of the launcher, as handed out, from the made-up Downloads folder (or `launcher`), by its
        whole path, by its name (relative=True) or by the relative path given.
        (exit code, lines, raw output)."""
        path = launcher or self.dl / "Assistant.command"
        data = MAC_FILE.read_bytes()
        data = (make_kit.stamp_release(data, source, pin, path.name) if pin else
                make_kit.stamp(data, source, path.name) if source else data)
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)
        os.chmod(str(path), 0o755)
        self.stamped = data
        target = relative if isinstance(relative, str) else path.name if relative else posix(path)
        r = subprocess.run([self.sh, target] + list(args), capture_output=True, text=True, errors="replace",
                           timeout=120, env=self.env(extra), cwd=str(cwd or self.elsewhere), stdin=subprocess.DEVNULL)
        lines = [ln.rstrip() for ln in r.stdout.splitlines() if ln.strip()]
        return r.returncode, lines, r.stdout + r.stderr

    def calls(self, name):
        p = self.fake / name
        if not p.exists():
            return []
        if name.endswith(".jsonl"):
            return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
        return p.read_text(encoding="utf-8").splitlines()

    def stub_runs(self):
        p = self.kh / "stub-ran.txt"
        return p.read_text(encoding="utf-8").split("\n")[:-1] if p.exists() else []

    def downloads_left(self):
        return sorted(p.name for p in self.kh.iterdir() if p.name.startswith("dl-")) if self.kh.exists() else []

    def kit_line(self, version):
        return "Kit in use: %s (%s/kits/%s)" % (version, posix(self.kh), version)

    @_helpers.allow_seconds(300)
    def test_a_start_places_the_matching_kit_runs_setup_and_stops_before_claude(self):
        rc, lines, raw = self.launch(pin=self.pin.upper())                 # the hash is compared in any letter case
        self.assertEqual(rc, 0, raw)
        self.assertRegex(lines[0], r"^Step 1 of 6: checking for Claude Code \.\.\. found \(on PATH: .*/claude\)$")
        self.assertEqual(lines[1], "Step 2 of 6: checking for Python ... found")
        self.assertEqual(lines[2], "Step 3 of 6: getting the assistant kit ... done")    # the placer's own word
        self.assertEqual(lines[3], self.kit_line(NEED))
        self.assertEqual(self.stub_runs(), ["%s start" % NEED])
        self.assertEqual(lines[-2], "Step 6 of 6: opening your assistant, Stub ...")
        self.assertRegex(lines[-1], r'^\[dry run\] would run in "%s": ".*/claude" -n "Stub" '
                                    r'"Start my assistant: run the seat-start skill\."$' % re.escape(
                                        posix(self.seats / "Stub")))
        self.assertEqual(self.calls("claude-calls.txt"), [])                 # never opened
        curl = self.calls("curl-calls.jsonl")
        self.assertEqual(len(curl), 1, raw)
        self.assertEqual(curl[0][:6], ["-fsSL", "--proto", "=https", "--proto-redir", "=https", "--retry"])
        self.assertEqual(curl[0][-3:-1], [ADDRESS, "-o"])
        placer = [c for c in self.calls("python3-calls.txt") if c.startswith("-I ") and ".zip --kit-home " in c]
        self.assertEqual(placer, ["-I %s --kit-home %s" % (curl[0][-1], posix(self.kh))])   # the same call as .cmd
        self.assertEqual(self.downloads_left(), [])                          # the download is not kept
        self.assertEqual((self.kh / "Assistant.command").read_bytes(), self.stamped)   # the copy start.py reads
        self.assertFalse([p.name for p in self.kh.iterdir() if ".new-" in p.name])
        saved = (self.kh / "python.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(saved.endswith("/python3"), saved)
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual((start.kit_source(str(self.kh), {}), start.kit_pin(str(self.kh))),
                             (ADDRESS, self.pin.upper()))
        # nothing in the home folder (off Windows, Apple's own Python may keep its cache in Library)
        self.assertEqual(sorted(p.name for p in self.home.iterdir() if WIN or p.name != "Library"), [])

    @_helpers.allow_seconds(300)
    def test_a_download_that_does_not_match_is_removed_and_the_kit_in_place_starts(self):
        self.installed()
        rc, lines, raw = self.launch(pin="0123456789ab" + "0" * 52)
        self.assertEqual((rc, self.stub_runs()), (0, ["0.1.3 start"]), raw)
        i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
        self.assertEqual(lines[i + 1:i + 5], [
            "   " + start.MISMATCH % ("0123456789ab", self.pin[:12]),
            "   The kit folder is %s" % posix(self.kh),
            "   Using the kit already on this laptop.",
            self.kit_line("0.1.3")])
        self.assertEqual(self.downloads_left(), [])
        self.assertFalse((self.kh / "kits" / NEED).exists())                 # the download never ran

    @_helpers.allow_seconds(300)
    def test_a_download_that_fails_says_what_curl_said_and_the_kit_in_place_starts(self):
        self.installed()
        os.remove(str(self.fake / "serve.zip"))
        rc, lines, raw = self.launch(pin=self.pin)
        self.assertEqual((rc, self.stub_runs()), (0, ["0.1.3 start"]), raw)
        i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
        self.assertEqual(lines[i + 1:i + 5], [
            "   The download did not work.", "   curl: (6) Could not resolve host: kits.example.com",
            "   The kit folder is %s" % posix(self.kh), "   Using the kit already on this laptop."])
        self.assertEqual(self.downloads_left(), [])

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_with_no_kit_hash_a_start_goes_on_quietly_and_selftest_stops(self):
        self.installed()
        rc, lines, raw = self.launch(pin=None)
        self.assertEqual((rc, self.stub_runs(), self.calls("curl-calls.jsonl")), (0, ["0.1.3 start"], []), raw)
        i = lines.index("Step 3 of 6: getting the assistant kit ... using the kit already on this laptop")
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertEqual(lines[i + 1:i + 3], ["   " + start.own_words(start.NO_PIN_NOTE), self.kit_line("0.1.3")])
            no_pin = "   " + start.own_words(start.NO_PIN)
        self.assertFalse([ln for ln in lines if "not done" in ln], lines)
        rc, lines, raw = self.launch("selftest", pin=None)
        self.assertEqual((rc, self.stub_runs()), (1, ["0.1.3 start"]), raw)
        i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
        self.assertEqual(lines[i + 1], no_pin)
        self.assertIn("Stopped at step 3: could not get kit %s, and the kit already on this Mac (0.1.3) is never used "
                      "for selftest, so nothing was run." % NEED, lines)

    @_helpers.allow_seconds(300)
    def test_a_plain_http_address_is_refused(self):
        self.installed()
        rc, lines, raw = self.launch(source="http://kits.example.com/seat-kit.zip", pin=self.pin)
        self.assertEqual((rc, self.stub_runs(), self.calls("curl-calls.jsonl")), (0, ["0.1.3 start"], []), raw)
        i = lines.index("Step 3 of 6: getting the assistant kit ... not done")
        self.assertEqual(lines[i + 1], "   " + start.NO_HTTP)

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_no_kit_at_all_or_a_pointer_to_a_missing_folder_stops_at_step_3(self):
        missing = posix(self.base / "not-there.zip")
        rc, lines, raw = self.launch(extra={"SEAT_KIT_SOURCE": missing})
        self.assertEqual(rc, 1, raw)
        self.assertIn("   The kit file %s is not there." % missing, lines)
        self.assertIn("Stopped at step 3: could not get the assistant kit.", lines)
        self.installed()
        (self.kh / "kit.txt").write_bytes(b"0.0.9\r\n")
        rc, lines, raw = self.launch(extra={"SEAT_KIT_SOURCE": missing})
        self.assertEqual((rc, self.stub_runs()), (1, []), raw)
        self.assertIn("Stopped at step 3: kit.txt names a kit folder that is not there.", lines)

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_selftest_runs_only_a_kit_it_just_placed_and_never_an_older_one(self):
        older = self.base / "older"
        make_tree(older, "0.1.3")                                            # a kit folder named instead of a zip
        rc, lines, raw = self.launch("selftest", extra={"SEAT_KIT_SOURCE": posix(older)})
        self.assertEqual((rc, self.stub_runs()), (1, []), raw)
        self.assertIn("Stopped at step 3: the kit that was put in place is 0.1.3, and selftest needs kit %s or newer, "
                      "so nothing was run." % NEED, lines)
        rc, lines, raw = self.launch("selftest", pin=self.pin)
        self.assertEqual((rc, self.stub_runs()), (0, ["%s selftest" % NEED]), raw)
        self.assertIn(self.kit_line(NEED), lines)
        self.assertFalse((self.kh / "python.txt").exists())                  # self test saves nothing for later
        self.assertFalse((self.kh / "Assistant.command").exists())           # and keeps no copy

    def places_on_this_mac(self, names):
        return [p for p in names if not WIN and os.path.exists(p)]

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_python_missing_or_too_old_stops_at_step_2_and_installs_nothing(self):
        here = self.places_on_this_mac(("/usr/local/bin/python3", "/opt/homebrew/bin/python3"))
        if here:
            self.skipTest("this Mac has a Python in %s, which the launcher would find and use" % ", ".join(here))
        os.rename(str(self.fake / "python3"), str(self.fake / "python3.real"))
        rc, lines, raw = self.launch()
        self.assertEqual(rc, 1, raw)
        self.assertIn("Step 2 of 6: checking for Python ... no Python this kit can use", lines)
        self.assertIn("   found: no Python at all", lines)
        self.assertIn("Stopped at step 2: this Mac has no Python 3.9 or newer that the kit can use, and this launcher "
                      "installs nothing, so nothing was changed.", lines)
        self.assertEqual((self.calls("curl-calls.jsonl"), self.downloads_left()), ([], []))
        old = self.write_fake("python3", '#!/bin/sh\nprintf \'%%s\\n\' "$*" >> "%s"\nexit 1\n'
                              % posix(self.fake / "old-python3-calls.txt"))
        rc, lines, raw = self.launch()
        self.assertEqual(rc, 1, raw)
        self.assertEqual([ln for ln in lines if ln.startswith("   found")], [
            "   found, not used: %s (older than 3.9, or it did not start)" % lines_path(lines, old)])
        self.assertEqual(self.calls("old-python3-calls.txt"),
                         ['-I -c import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'])
        self.assertFalse((self.kh / "python.txt").exists())

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_claude_missing_stops_a_start_and_selftest_goes_on_without_it(self):
        here = self.places_on_this_mac(("/opt/homebrew/bin/claude", "/usr/local/bin/claude"))
        if here:
            self.skipTest("this Mac has Claude Code in %s, which the launcher would find" % ", ".join(here))
        os.remove(str(self.fake / "claude"))
        rc, lines, raw = self.launch(pin=self.pin)
        self.assertEqual(rc, 1, raw)
        self.assertEqual(lines[0], "Step 1 of 6: checking for Claude Code ... not found")
        self.assertIn("Stopped at step 1: Claude Code was not found where the kit looks, and this launcher installs "
                      "nothing on a Mac.", lines)
        self.assertIn("https://code.claude.com/docs/en/setup", raw)           # where the installer's line is
        self.assertEqual(self.calls("python3-calls.txt"), [])                 # nothing else ran
        rc, lines, raw = self.launch("selftest", pin=self.pin)
        self.assertEqual((rc, self.stub_runs()), (0, ["%s selftest" % NEED]), raw)
        self.assertEqual(lines[0], "Step 1 of 6: checking for Claude Code ... not found where the kit looks; selftest "
                                   "does not install it")

    @_helpers.allow_seconds(120)
    def test_remove_is_refused_first_and_nothing_is_made(self):
        rc, lines, raw = self.launch("remove", "--check", pin=self.pin)
        self.assertEqual(rc, 1, raw)
        self.assertEqual(lines, [seat_remove.MAC_REFUSED, "What to do: " + seat_remove.MAC_TODO])
        self.assertFalse(self.kh.exists())
        self.assertEqual((self.calls("python3-calls.txt"), self.calls("curl-calls.jsonl")), ([], []))

    @_helpers.allow_seconds(120)
    def test_adopt_passes_its_words_and_names_this_file(self):
        folder = self.base / "her folder"
        folder.mkdir()
        rc, lines, raw = self.launch("adopt", "--check", posix(folder), pin=self.pin)
        self.assertEqual((rc, self.stub_runs()), (0, ["%s adopt" % NEED]), raw)
        setup = [c for c in self.calls("python3-calls.txt") if "seat_setup.py adopt" in c]
        self.assertEqual(len(setup), 1, raw)
        # the file's own path, from its own folder (Git Bash may name a Windows temp folder /tmp; a Mac /private/var)
        self.assertRegex(setup[0], r" --launcher /\S.*/with space/Downloads/Assistant\.command --check %s$"
                         % re.escape(posix(folder)))
        self.assertFalse((self.kh / "Assistant.command").exists())           # adopt keeps no copy

    @_helpers.allow_seconds(120)
    def test_started_by_its_name_from_its_own_folder(self):
        """`sh Assistant.command` typed in the folder it is in: the file still finds itself, and the copy in the kit
        folder is this file."""
        rc, lines, raw = self.launch(pin=self.pin, cwd=self.dl, relative=True)
        self.assertEqual(rc, 0, raw)
        self.assertEqual((self.kh / "Assistant.command").read_bytes(), self.stamped)

    @_helpers.allow_seconds(120)
    def test_an_exported_cdpath_does_not_change_where_the_file_finds_itself(self):
        rc, lines, raw = self.launch(pin=self.pin, cwd=self.base, relative="Downloads/Assistant.command",
                                     extra={"CDPATH": "."})
        self.assertEqual(rc, 0, raw)
        self.assertEqual((self.kh / "Assistant.command").read_bytes(), self.stamped)

    @_helpers.allow_seconds(120)
    def test_claude_codes_old_local_install_is_found_last(self):
        here = self.places_on_this_mac(("/opt/homebrew/bin/claude", "/usr/local/bin/claude"))
        if here:
            self.skipTest("this Mac has Claude Code in %s, which the launcher would find" % ", ".join(here))
        old = self.home / ".claude" / "local"
        old.mkdir(parents=True)
        os.rename(str(self.fake / "claude"), str(old / "claude"))
        rc, lines, raw = self.launch(pin=self.pin)
        self.assertEqual(rc, 0, raw)
        self.assertRegex(lines[0], r"^Step 1 of 6: checking for Claude Code \.\.\. found \(older local install: /?\S.*"
                                   r"/home/\.claude/local/claude\)$")

    @_helpers.allow_seconds(300)     # 2 launches x 120 s
    def test_how_claude_code_ends_decides_the_last_line(self):
        rc, lines, raw = self.launch(pin=self.pin, extra={"SEAT_KIT_DRY_OPEN": ""})
        self.assertEqual(rc, 0, raw)
        self.assertEqual(lines[-1], "Step 6 of 6: opening your assistant, Stub ...")      # a normal close: quiet
        self.assertEqual(self.calls("claude-calls.txt"), ["-n Stub Start my assistant: run the seat-start skill."])
        self.claude_exits(3)
        rc, lines, raw = self.launch(pin=self.pin, extra={"SEAT_KIT_DRY_OPEN": ""})
        self.assertEqual(rc, 1, raw)
        self.assertIn("Stopped at step 6: Claude Code ended with code 3, so your assistant is not open.", lines)


class MacWords(unittest.TestCase):
    """0.1.10 (item 13): what the kit prints for a person to type or read names this system's things on a Mac."""

    def test_the_command_lines_the_kit_prints_say_python3_on_a_mac(self):
        import seat_common
        with mock.patch.object(sys, "platform", "darwin"):
            self.assertTrue(seat_common.py_cmd("backup.py").startswith('python3 -I "'))
        with mock.patch.object(sys, "platform", "win32"):
            self.assertTrue(seat_common.py_cmd("backup.py").startswith('python -I "'))    # Windows as before

    def test_the_settings_file_is_named_with_this_systems_separator(self):
        import seat_setup
        self.assertEqual(seat_setup.SETTINGS_SHOWN, os.path.join(".claude", "settings.json"))
        self.assertIn("(%s);" % seat_setup.SETTINGS_SHOWN, seat_setup.RULES_ADDED)
        if WIN:
            self.assertEqual(seat_setup.RULES_ADDED % 3, "   3 new safety rules from this kit version were added to "
                             "your assistant's settings (.claude\\settings.json); your own rules were not changed.")

    def test_the_skill_never_offers_a_mac_what_the_kit_refuses_there(self):
        """Items 4 and 13: the skill's Mac words, section by section; the bot and start at sign-in are never offered,
        the way to open is the Terminal line, and commands say python3."""
        folder = _helpers.KIT / "skills" / "seat-start"
        skill = (folder / "SKILL.md").read_text(encoding="utf-8")
        loop = " ".join((folder / "loop.md").read_text(encoding="utf-8").split())

        def sec(title):
            return " ".join(skill.split("## " + title, 1)[1].split("\n## ", 1)[0].split())
        head = " ".join(skill.split("## The hard limits", 1)[0].split())
        self.assertIn("start every command below with `python3` where it says `python`", head)
        self.assertIn("On a Mac the kit has no Slack bot and no start at sign-in; never offer either", head)
        self.assertIn("On a Mac it is not in this version of the kit:** never offer it", sec("Your own Slack bot"))
        self.assertIn("Run nothing else from this section on a Mac.", sec("Your own Slack bot"))
        self.assertIn("On a Mac, never ask this and never run `signin`", sec("Start at sign-in"))
        how = sec("How to open me next time")
        self.assertIn("open Terminal, type this line and press Return:\" and show the `start_line` value exactly", how)
        self.assertIn("drag the Assistant.command you downloaded into the Terminal window", how)
        self.assertIn("Never mention a Command Prompt or a desktop shortcut on a Mac.", how)
        self.assertIn("On a Mac (no shortcut there)", sec("Every start"))
        self.assertIn("Never suggest \"set up my bot\" on a Mac.", loop)
        self.assertIn("On a Mac, start each with `python3`", loop)
        import slack_dm
        self.assertNotIn("set up", slack_dm.FALLBACK_LINE_MAC)

    def test_a_refusal_names_the_system_that_said_it(self):
        import kit_place
        for platform, name in (("win32", "Windows"), ("darwin", "macOS"), ("linux", "the system")):
            with mock.patch.object(sys, "platform", platform):
                self.assertEqual(kit_place.system_name(), name)


def lines_path(lines, path):
    """The path of a stand-in as the sh printed it (Git Bash prints /c/... for C:/...)."""
    for ln in lines:
        if ln.startswith("   found, not used: ") and ln.split(" (", 1)[0].endswith("/" + path.name):
            return ln[len("   found, not used: "):].split(" (", 1)[0]
    return posix(path)


if __name__ == "__main__":
    unittest.main()
