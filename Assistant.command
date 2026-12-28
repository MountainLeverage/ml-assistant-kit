#!/bin/sh
# Starts your assistant on a Mac (0.1.10). The same steps and lines as Assistant.cmd, in plain POSIX sh, with one
# difference: it installs nothing. When Claude Code or Python is missing it stops and says what to do.
# To open it: in Terminal type sh and a space, drag this file into that window, and press Return. A double-click in
# Finder does not start a downloaded copy (it has no runnable mark), so no text of the kit offers one.
# Test switches, as in Assistant.cmd: SEAT_KIT_SOURCE, SEAT_KIT_HOME, SEAT_HOME, SEAT_DESKTOP, SEAT_KIT_DRY_OPEN=1.
# (No SEAT_KIT_SIMULATE_MISSING: there is no installer here to simulate.)
# Modes, as in Assistant.cmd: setup, selftest, adopt [--check | --undo] "<your folder>". remove is refused on a Mac.
# It writes only in the kit folder (the kit, kit.txt, python.txt, a copy of this file, and its own download) and,
# through seat_setup.py, in the assistants' folder. It deletes only its own download and its own half-made copy.
# Every expansion is quoted; no eval, no sudo, nothing downloaded is ever given to a shell.
set -u
unset CDPATH    # set, it makes cd print a second path into the $( ) below

say() { printf '%s\n' "$1"; }
say_n() { printf '%s' "$1"; }
pause_here() {
  if [ -t 0 ]; then
    printf '%s' "Press Return to finish."
    read -r _pause_answer || :
  fi
}
stop() {
  say ""
  say "Stopped at step $1: $2."
  say "What to do: $3"
  pause_here
  exit 1
}
AGAIN="start this file again the same way you started it now"
CR="$(printf '\r')"

# Where this file is. A double-click starts it in the home folder, and a line typed in Terminal in whatever folder that
# window is in, so the folder it is in comes from its own path, never from the current folder.
case "$0" in
  */*) SELF_DIR="${0%/*}" ;;
  *) SELF_DIR="." ;;
esac
SELF_NAME="${0##*/}"
SELF_DIR="$(cd -- "$SELF_DIR" 2>/dev/null && pwd -P)" || SELF_DIR=""
if [ -z "$SELF_DIR" ] || [ -z "${HOME-}" ]; then
  say "Stopped: this file could not find its own folder or your home folder, so nothing was changed."
  say "What to do: send this window to whoever set up your assistant."
  pause_here
  exit 1
fi
SELF="$SELF_DIR/$SELF_NAME"

ADOPT=""
SELFTEST=""
REMOVE=""
NOINST=""
MODE=""
ASK=""
case "${1-}" in
  [Aa][Dd][Oo][Pp][Tt]) ADOPT=1; NOINST="adopt" ;;
  [Ss][Ee][Ll][Ff][Tt][Ee][Ss][Tt]) SELFTEST=1; NOINST="selftest"; MODE="selftest" ;;
  [Rr][Ee][Mm][Oo][Vv][Ee]) REMOVE=1 ;;
  [Ss][Ee][Tt][Uu][Pp]) ASK=1 ;;
esac
if [ -n "$ADOPT" ]; then
  for a do case "$a" in --[Cc][Hh][Ee][Cc][Kk]) MODE="check" ;; esac; done
  for a do case "$a" in --[Uu][Nn][Dd][Oo]) MODE="undo" ;; esac; done
fi
if [ -n "$REMOVE" ]; then
  # 0.1.10: remove is not in the Mac kit. Refused first: nothing is looked for, downloaded, read or written.
  say "Stopped at step 4: remove is only on Windows in this version of the kit, so nothing was changed."
  say "What to do: to take the assistant off this Mac by hand, close it, then in Terminal run claude plugin uninstall ml-seat-kit@seat-kit and claude plugin marketplace remove seat-kit, then keep a copy of your assistant's folder if you want its notes, and move that folder and the kit's folder (Library/Application Support/seat-kit in your home folder, unless SEAT_KIT_HOME names another) to the Trash."
  pause_here
  exit 1
fi

KIT_SOURCE='https://github.com/MountainLeverage/ml-assistant-kit/releases/download/v0.1.11/seat-kit.zip'
KIT_SHA256='PUT-KIT-SHA256-HERE'
KIT_NEED='0.1.11'
if [ -n "${SEAT_KIT_SOURCE-}" ]; then KIT_SOURCE="$SEAT_KIT_SOURCE"; fi
# 0.1.9, as in Assistant.cmd: a kit zip from an https address runs only when its sha256 is KIT_SHA256, the hash
# make_kit.py stamps on this file when it is handed out. No pin here (the copy inside the zip): nothing is downloaded.
# A plain http address is never used. A kit folder or kit file named instead is not hashed (tests, dev).
PIN="$KIT_SHA256"
case "$PIN" in [Pp][Uu][Tt]-*) PIN="" ;; esac
NOPIN="This launcher carries no kit hash, so no newer kit was looked for. Run a newer Assistant.command to update."
NOPINNOTE="This launcher carries no kit hash, so it does not look for a newer kit; a newer Assistant.command from whoever set up your assistant does."
NOHTTP="This launcher downloads a kit only over https, and its address starts with http://, so nothing was downloaded."
FIRST_PROMPT="Start my assistant: run the seat-start skill."
# The codes of a normal close of Claude Code, as in Assistant.cmd (measured on Windows; NOT VERIFIED on a Mac).
NORMAL_END="0 129"
KIT_HOME="$HOME/Library/Application Support/seat-kit"
if [ -n "${SEAT_KIT_HOME-}" ]; then KIT_HOME="$SEAT_KIT_HOME"; fi
SEATS="$HOME/Assistant"
if [ -n "${SEAT_HOME-}" ]; then SEATS="$SEAT_HOME"; fi
TOK="$$"

first12() {
  f12_rest="${1#????????????}"
  if [ "$f12_rest" = "$1" ]; then printf '%s' "$1"; else printf '%s' "${1%"$f12_rest"}"; fi
}
name_ok() {
  # The kit folder name in kit.txt: a letter or digit first, then letters, digits and . + _ -, at most 40 (start.py).
  case "$1" in
    '' | *[!0-9A-Za-z.+_-]* | [!0-9A-Za-z]*) return 1 ;;
  esac
  [ "${#1}" -le 40 ]
}
find_claude() {
  # As start.py looks on a Mac: claude on PATH, then the native install, Homebrew's two folders and the old local
  # install (a shell alias reaches that one, not PATH). NOT VERIFIED on a real Mac: these places are general knowledge.
  # A place counts only when it holds a file that may be run.
  CFROM=""
  CLAUDE="$HOME/.local/bin/claude"
  fc_path="$(command -v claude 2>/dev/null)" || fc_path=""
  case "$fc_path" in
    /*) if [ -f "$fc_path" ] && [ -x "$fc_path" ]; then CLAUDE="$fc_path"; CFROM="on PATH"; return 0; fi ;;
  esac
  for fc_spot in "$HOME/.local/bin/claude|native install" "/opt/homebrew/bin/claude|Homebrew install" \
                 "/usr/local/bin/claude|Homebrew or npm install" "$HOME/.claude/local/claude|older local install"; do
    fc_path="${fc_spot%%|*}"
    if [ -f "$fc_path" ] && [ -x "$fc_path" ]; then CLAUDE="$fc_path"; CFROM="${fc_spot#*|}"; return 0; fi
  done
  return 0
}
try_py() {
  # Takes $1 as PY when it is a Python 3.9 or newer; otherwise names it on a "found, not used" line.
  tp_path="$1"
  if [ -n "$PY" ] || [ -z "$tp_path" ]; then return 0; fi
  case "$TRIED" in *"|$tp_path|"*) return 0 ;; esac
  TRIED="$TRIED|$tp_path|"
  if [ ! -f "$tp_path" ] || [ ! -x "$tp_path" ]; then return 0; fi
  if [ "$tp_path" = "/usr/bin/python3" ] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
    # macOS's own python3 without Apple's developer tools only offers to install them (NOT VERIFIED here).
    REJECTED="$REJECTED$tp_path (it would ask to install Apple's developer tools)|"
    return 0
  fi
  if "$tp_path" -I -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" >/dev/null 2>&1; then
    PY="$tp_path"
  else
    REJECTED="$REJECTED$tp_path (older than 3.9, or it did not start)|"
  fi
}
find_py() {
  # The Python saved in python.txt, then python3 on PATH, then the places python.org's installer and Homebrew use.
  PY=""
  TRIED="|"
  REJECTED=""
  fp_saved=""
  if [ -f "$KIT_HOME/python.txt" ]; then IFS= read -r fp_saved < "$KIT_HOME/python.txt" || :; fi
  try_py "${fp_saved%"$CR"}"
  fp_path="$(command -v python3 2>/dev/null)" || fp_path=""
  case "$fp_path" in /*) try_py "$fp_path" ;; esac
  try_py "/usr/local/bin/python3"
  try_py "/opt/homebrew/bin/python3"
}
pin_check() {
  # The downloaded kit's sha256 (Python's own hashlib, as start.py) against PIN, in any letter case. Sets WHYKIT,
  # the one line saying so, when it does not match or cannot be read; the caller then deletes the download.
  pc_out="$("$PY" -I -c "import hashlib,sys;d=hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest();print(d,int(d==sys.argv[2].strip().lower()))" "$1" "$PIN" 2>/dev/null)" || pc_out=""
  pc_out="${pc_out%"$CR"}"
  case "$pc_out" in *" 1") return 0 ;; esac
  pc_got="${pc_out%% *}"
  pc_found="none"
  if [ "${#pc_got}" -eq 64 ]; then pc_found="$(first12 "$pc_got")"; fi
  pc_want="$(first12 "$PIN")"
  WHYKIT="The kit at the download address is not the one this launcher was made for (expected $pc_want, found $pc_found). It may be a newer kit, or it may have been changed. It was not used, and the download was removed. Ask whoever gave you the kit."
}

if ! mkdir -p -- "$KIT_HOME" 2>/dev/null; then
  stop 1 "the kit folder $KIT_HOME could not be made, so nothing was run" "send this window to whoever set up your assistant."
fi

say_n "Step 1 of 6: checking for Claude Code ... "
find_claude
if [ -n "$CFROM" ]; then
  say "found ($CFROM: $CLAUDE)"
elif [ -n "$NOINST" ]; then
  say "not found where the kit looks; $NOINST does not install it"
else
  say "not found"
  stop 1 "Claude Code was not found where the kit looks, and this launcher installs nothing on a Mac" "Claude Code for Terminal must be installed first (macOS 13 or newer). Paste this line from Anthropic's setup page into Terminal and press Return: curl -fsSL https://claude.ai/install.sh | bash (the page is https://code.claude.com/docs/en/setup). Or ask IT to install it. Then $AGAIN. If it stops here twice, send this window to whoever set up your assistant."
fi

say_n "Step 2 of 6: checking for Python ... "
find_py
if [ -n "$PY" ]; then
  say "found"
else
  say "no Python this kit can use"
  if [ -z "$REJECTED" ]; then say "   found: no Python at all"; fi
  while [ -n "$REJECTED" ]; do
    say "   found, not used: ${REJECTED%%|*}"
    REJECTED="${REJECTED#*|}"
  done
  stop 2 "this Mac has no Python 3.9 or newer that the kit can use, and this launcher installs nothing, so nothing was changed" "install Python 3.12 from python.org (its macOS installer), or ask IT to, then $AGAIN."
fi
if [ -z "$MODE" ]; then printf '%s\n' "$PY" > "$KIT_HOME/python.txt" 2>/dev/null || :; fi
PYDIR="${PY%/*}"
CURL="$(command -v curl 2>/dev/null)" || CURL=""
case "$CURL" in /*) ;; *) CURL="/usr/bin/curl" ;; esac

# Step 3, as in Assistant.cmd: the download gets a new file name each time; the zip puts itself into kits/<version>,
# a folder that did not exist a moment before, then switches kit.txt to it (kit_place.py). Self test and adopt never
# run a kit older than KIT_NEED, and never an older kit in place of the newest.
say_n "Step 3 of 6: getting the assistant kit ... "
RC3=""
WHYKIT=""
KITDIR=""
KV=""
KOK=""
QUIETKIT=""
ERRF="$KIT_HOME/dl-$TOK.txt"
case "$KIT_SOURCE" in
  PUT-KIT-ZIP-*) WHYKIT="This launcher has no download address." ;;
  *)
    if [ -f "$KIT_SOURCE/.claude-plugin/marketplace.json" ]; then
      "$PY" -I "$KIT_SOURCE/plugins/ml-seat-kit/scripts/kit_place.py" --kit-home "$KIT_HOME" --folder "$KIT_SOURCE" 2>/dev/null
      RC3="$?"
    else
      case "$KIT_SOURCE" in
        [Hh][Tt][Tt][Pp]://*) WHYKIT="$NOHTTP" ;;
        [Hh][Tt][Tt][Pp][Ss]://*)
          if [ -z "$PIN" ] && [ -z "$NOINST" ]; then
            QUIETKIT=1
          elif [ -z "$PIN" ]; then
            WHYKIT="$NOPIN"
          else
            DLZIP="$KIT_HOME/dl-$TOK.zip"
            if ! "$CURL" -fsSL --proto =https --proto-redir =https --retry 2 --retry-delay 1 --stderr "$ERRF" "$KIT_SOURCE" -o "$DLZIP"; then
              WHYKIT="The download did not work."
            fi
            if [ -z "$WHYKIT" ]; then pin_check "$DLZIP"; fi
            if [ -z "$WHYKIT" ]; then
              "$PY" -I "$DLZIP" --kit-home "$KIT_HOME" 2>/dev/null
              RC3="$?"
            fi
            rm -f -- "$DLZIP"
          fi
          ;;
        *)
          if [ -e "$KIT_SOURCE" ]; then
            "$PY" -I "$KIT_SOURCE" --kit-home "$KIT_HOME" 2>/dev/null
            RC3="$?"
          else
            WHYKIT="The kit file $KIT_SOURCE is not there."
          fi
          ;;
      esac
    fi
    ;;
esac
if [ -n "$WHYKIT" ]; then
  say "not done"
  say "   $WHYKIT"
  if [ -f "$ERRF" ]; then
    while IFS= read -r ln || [ -n "$ln" ]; do
      ln="${ln%"$CR"}"
      if [ -n "$ln" ]; then say "   $ln"; fi
    done < "$ERRF"
  fi
  say "   The kit folder is $KIT_HOME"
elif [ -n "$RC3" ] && [ "$RC3" != "0" ]; then
  # 3: the placer said why it could not. 4: it said the kit offered is older than the one in use, which it kept.
  case "$RC3" in
    3 | 4) ;;
    *) say "not done"; say "   The kit that was fetched could not put itself in place (a kit older than 0.1.4 cannot)." ;;
  esac
  say "   The kit folder is $KIT_HOME"
fi
rm -f -- "$ERRF"
ACTIVE=""
if [ -f "$KIT_HOME/kit.txt" ]; then IFS= read -r ACTIVE < "$KIT_HOME/kit.txt" || :; fi
ACTIVE="${ACTIVE%"$CR"}"
if name_ok "$ACTIVE" && [ -f "$KIT_HOME/kits/$ACTIVE/plugins/ml-seat-kit/scripts/seat_setup.py" ]; then
  KITDIR="$KIT_HOME/kits/$ACTIVE"
fi
if [ "$RC3" != "0" ] && [ ! -e "$KIT_HOME/kit.txt" ] && [ -f "$KIT_HOME/current/plugins/ml-seat-kit/scripts/seat_setup.py" ]; then
  KITDIR="$KIT_HOME/current"
fi
if [ -n "$KITDIR" ]; then
  KVOUT="$("$PY" -I -c "import json,re,sys;v=json.load(open(sys.argv[1],encoding='utf-8'))['version'];t=lambda s:[int(x) for x in re.findall('[0-9]+',s)[:3]];print(v,int(max(t(v),t(sys.argv[2]))==t(v)))" "$KITDIR/plugins/ml-seat-kit/.claude-plugin/plugin.json" "$KIT_NEED" 2>/dev/null)" || KVOUT=""
  KVOUT="${KVOUT%"$CR"}"
  case "$KVOUT" in *" "*) KV="${KVOUT%% *}"; KOK="${KVOUT#* }" ;; esac
fi
if [ -z "$KV" ]; then KV="unknown"; fi
if [ "$RC3" = "0" ] && [ -z "$KITDIR" ]; then
  stop 3 "the new kit was put in place but kit.txt does not name it, so nothing was run" "check that you are online, close any window or program using the kit folder named above, and run this again. If it stops here twice, send this window to whoever set up your assistant."
fi
if [ -n "$NOINST" ]; then
  TODO3="check that you are online, close any window or program using the kit folder named above, and run this again. If it stops here twice, send this window to whoever set up your assistant."
  if [ "$RC3" != "0" ] && [ -n "$KITDIR" ]; then
    stop 3 "could not get kit $KIT_NEED, and the kit already on this Mac ($KV) is never used for $NOINST, so nothing was run" "$TODO3"
  fi
  if [ "$RC3" != "0" ]; then stop 3 "could not get kit $KIT_NEED, so nothing was run" "$TODO3"; fi
  if [ "$KOK" != "1" ]; then
    stop 3 "the kit that was put in place is $KV, and $NOINST needs kit $KIT_NEED or newer, so nothing was run" "$TODO3"
  fi
else
  # A normal start uses the kit already here when no newer one comes: being offline must not stop the assistant.
  if [ -n "$QUIETKIT" ] && [ -z "$KITDIR" ]; then
    say "not done"
    say "   $NOPIN"
    say "   The kit folder is $KIT_HOME"
  fi
  if [ "$RC3" != "0" ] && [ -e "$KIT_HOME/kit.txt" ] && [ -z "$KITDIR" ]; then
    stop 3 "kit.txt names a kit folder that is not there" "check that you are online and $AGAIN. If it stops here twice, send this window to whoever set up your assistant."
  fi
  if [ -z "$KITDIR" ]; then
    stop 3 "could not get the assistant kit" "check that you are online and $AGAIN. If this file came by email or chat, ask the sender for a fresh copy."
  fi
  if [ -n "$QUIETKIT" ]; then
    say "using the kit already on this laptop"
    say "   $NOPINNOTE"
  elif [ "$RC3" != "0" ]; then
    say "   Using the kit already on this laptop."
  fi
fi
say "Kit in use: $KV ($KITDIR)"
SETUP="$KITDIR/plugins/ml-seat-kit/scripts/seat_setup.py"

if [ -n "$ADOPT" ]; then
  # Adopt never opens a session, never copies this file, never makes a shortcut. seat_setup.py does the rest.
  shift
  "$PY" -I "$SETUP" adopt --claude "$CLAUDE" --kit-home "$KIT_HOME" --seat-home "$SEATS" --launcher "$SELF" ${1+"$@"}
  RC="$?"
  pause_here
  exit "$RC"
fi
if [ -n "$SELFTEST" ]; then
  # Read only: runs the kit's self tests and prints what it found. No plugin call, no seat, no session.
  "$PY" -I "$SETUP" selftest --kit-home "$KIT_HOME"
  RC="$?"
  pause_here
  exit "$RC"
fi

# The kit folder keeps a copy of this file (start.py reads its address and kit hash from it, and the assistant names
# it in the line that opens it next time). Written beside it first, then moved over it, so a copy being read is
# never half written.
KH_REAL="$(cd -- "$KIT_HOME" 2>/dev/null && pwd -P)" || KH_REAL=""
if [ "$SELF" != "$KH_REAL/Assistant.command" ]; then
  if cp -- "$SELF" "$KIT_HOME/Assistant.command.new-$TOK" 2>/dev/null; then
    mv -f -- "$KIT_HOME/Assistant.command.new-$TOK" "$KIT_HOME/Assistant.command" 2>/dev/null || rm -f -- "$KIT_HOME/Assistant.command.new-$TOK"
  fi
fi
if [ -n "$ASK" ]; then set -- --ask; else set --; fi
"$PY" -I "$SETUP" --claude "$CLAUDE" --kit-home "$KIT_HOME" --seat-home "$SEATS" --desktop "${SEAT_DESKTOP-}" ${1+"$@"}
RC5="$?"
if [ "$RC5" != "0" ]; then
  pause_here
  exit 1
fi
SEAT_LINE=""
if [ -f "$KIT_HOME/last-seat.txt" ]; then IFS= read -r SEAT_LINE < "$KIT_HOME/last-seat.txt" || :; fi
SEAT_LINE="${SEAT_LINE%"$CR"}"
SEAT_NAME="${SEAT_LINE%%|*}"
SEAT_LEAF="${SEAT_LINE#*|}"
case "$SEAT_LINE" in *"|"*) ;; *) SEAT_LEAF="" ;; esac
case "$SEAT_LEAF" in '' | . | .. | */*) SEAT_LEAF="" ;; esac
SEAT_DIR="$SEATS/$SEAT_LEAF"
CLAUDEDIR="${CLAUDE%/*}"
PATH="$PYDIR:$CLAUDEDIR:$PATH"
export PATH
MCP_TIMEOUT="90000"
export MCP_TIMEOUT
say "Step 6 of 6: opening your assistant, $SEAT_NAME ..."
if [ "${SEAT_KIT_DRY_OPEN-}" = "1" ]; then
  printf '[dry run] would run in "%s": "%s" -n "%s" "%s"\n' "$SEAT_DIR" "$CLAUDE" "$SEAT_NAME" "$FIRST_PROMPT"
  exit 0
fi
if [ -z "$SEAT_LEAF" ] || ! cd -- "$SEAT_DIR" 2>/dev/null; then
  stop 6 "your assistant's folder is missing" "$AGAIN"
fi
"$CLAUDE" -n "$SEAT_NAME" "$FIRST_PROMPT"
RC6="$?"
case " $NORMAL_END " in *" $RC6 "*) exit 0 ;; esac
stop 6 "Claude Code ended with code $RC6, so your assistant is not open" "If you closed it yourself, this is expected: press Return. If it closed by itself, $AGAIN. If it closes again, send this window to whoever set up your assistant."
