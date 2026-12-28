# ml-seat-kit: a drafts-only email assistant seat

For the person who maintains the kit. The person who USES it never reads this: they double-click one file.

A seat is one person's assistant: a Claude Code session in a folder of its own that works their Gmail one thread
at a time, keeps a list of what needs them, and checks again every 30 minutes (60 at night and on weekends) while
the window is open. Version 0.1 is drafts only: it never sends, replies, forwards or answers an invite.

## Install

The person never installs it by hand: `Assistant.cmd` does it from a local folder (no git). From a marketplace
that lists it, the same plugin installs with:

```
/plugin install ml-seat-kit --marketplace <owner>/<repo>
```

## Already have an assistant folder?

Adopt mode puts the kit onto a folder that already holds an assistant, in place. It keeps the folder, its name,
its `CLAUDE.md` (one fenced hard-limits block is appended) and its own launcher (a file named `assistant.cmd` or
`assistant.ps1` is never created, replaced, renamed or deleted). It installs nothing, makes no shortcut and opens
no session. First see what it would do (this writes nothing in the folder), then do it:

```
"%USERPROFILE%\Downloads\Assistant.cmd" adopt --check "C:\Example Folder"
"%USERPROFILE%\Downloads\Assistant.cmd" adopt "C:\Example Folder"
```

Add `--name "<name>"` to skip the one question. Before any write it copies every file it changes into
`<folder>\.seat\backup\<date-time>\`, with a list of the files it creates. To take it back:

```
"%USERPROFILE%\Downloads\Assistant.cmd" adopt --undo "C:\Example Folder"
```

Undo puts back the changed files from the backup and removes only the files adopt made that are still exactly as
adopt wrote them; anything changed since is left in place and named. Afterward the person starts the assistant
the same way as before. The send gate applies however the session is started, because it is in the folder's own
`.claude\settings.json` with the full path of Python. Adopt needs a Python from python.org: if the only one found
is the Microsoft Store one, or none, it stops and installs nothing.

## Taking it back

A first install (the launcher made the assistant's folder, the shortcut and the kit folder) is taken back with
remove. First see exactly what it would take away and what it would leave (this changes nothing at all: no folder,
no file, no shortcut, no call to Claude Code), then do it, from the copy of `Assistant.cmd` that was downloaded:

```
"%USERPROFILE%\Downloads\Assistant.cmd" remove --check
"%USERPROFILE%\Downloads\Assistant.cmd" remove
```

In this order, each on a plain line saying done, not there, or could not (with what Windows said):

1. The plugin: `claude plugin uninstall ml-seat-kit@seat-kit`, then `claude plugin marketplace remove seat-kit`.
   When Claude Code is not found, it says so, prints those two lines for later, and carries on.
2. Each shortcut the kit made, on the desktop and in the Startup folder, recognized by its target (the kit's own
   `Assistant.cmd` in the kit folder, up to 0.1.7, or `python.exe` with the kit folder's `start.py`, since 0.1.8),
   never by its name. A shortcut that now points anywhere else is left and named.
3. The assistant's folder under `%USERPROFILE%\Assistant`. The person's notes are in it, so it is MOVED beside
   itself to `<name>.removed-<yyyymmdd-hhmmss>`, never deleted; deleting it later is theirs to do. With
   `--delete-my-notes` it is deleted instead, after the person types the folder's name (a wrong name changes
   nothing; never with `--check`). A folder moved aside this way is never picked up as an assistant again.
   One file is deleted rather than moved: the Slack bot's token, `.seat\slack_bot.json`, when there is one (since
   0.1.8).
4. The kit folder `%LOCALAPPDATA%\seat-kit`: the kit's own files and folders in it, then the folder itself. A
   file there that is not the kit's (anything but its known names, or an `Assistant.cmd` that is not a kit
   launcher) is left, and so is the folder, and both are named.

Everything is checked before anything changes, and remove stops with nothing changed when: a file in the
assistant's folder or the kit folder is open, or a window sits in one of them (a running assistant: close its
window); the launcher running is the copy kept in the kit folder (a running file cannot take away its own folder:
run the downloaded copy, or copy that one out to `%TEMP%` and run the copy; the stop line prints both lines); the
assistant's folder holds a file named `assistant.cmd` or `assistant.ps1`; Claude Code does not answer when asked
what it has; or the kit folder or the assistants' folder it was given is a drive root, the user folder, the
Desktop or Documents folder itself, Downloads or anything in it, the Windows folder, or a kit folder with no kit in
it. A step that fails after others ran stops there, says what was already taken back and what is still there, and
running remove again finishes the job ("not there" is a normal line). Exit code 0 when done or nothing was there,
1 on a stop.

Remove never touches an adopted folder, Claude Code itself, Python, the person's Claude sign-in and connectors, or
anything in Downloads. A folder named on the remove line is refused (an adopted one with a pointer to
`adopt --undo`). Adopted folders are found under `%USERPROFILE%\Assistant` and in `<kit home>\adopted.txt`, which
adopt writes since 0.1.5. While one exists, remove takes only the first install's own things (its folder, its
shortcut, the kit's copy of `Assistant.cmd` and `last-seat.txt`) and keeps the plugin and the rest of the kit
folder, because that folder's send gate runs `<kit home>\send_gate.py`; it says so on a line naming the folder.
A folder adopted with 0.1.4 or older outside `%USERPROFILE%\Assistant` is not known to the kit: `remove --check`
says to take it back first with `adopt --undo`. If the kit folder goes anyway, that folder's gate fails closed
(every gated tool is refused).

An adopted folder is taken back with adopt's own undo (see above):

```
"%USERPROFILE%\Downloads\Assistant.cmd" adopt --undo "C:\Example Folder"
```

Remove never writes into the kit folder. It runs the kit already there when that is the launcher's `KIT_NEED`
(0.1.9 since 0.1.9) or newer; otherwise it downloads the newest kit to `%TEMP%`, checks its hash (0.1.9), and
runs it straight from the zip (`python -I -B <zip> remove ...`), never putting it in place, and deletes the
download after. If it cannot get
that kit and the kit on the PC is older, it stops with one line and prints the five steps to do by hand, exit
code 1. That line says the kit on the PC is older than the version this launcher needs for remove (since 0.1.6;
before, it said the older kit "has no remove", which was untrue of a 0.1.5 kit: 0.1.5 has remove, but a 0.1.6
launcher offline does not run it).

## Self test only

To see whether the kit works on a PC without setting anything up, run:

```
"%USERPROFILE%\Downloads\Assistant.cmd" selftest
```

It finds Claude Code and Python and gets the newest kit (steps 1 to 3; if the newest kit cannot be put in place it stops there and runs no older kit; it installs nothing, and a Microsoft Store Python
or no Python stops it with one plain line), then runs the kit's self tests and prints the kit version, the Python
version and path, the Windows version, how many tests ran, passed, failed and were skipped, which folders the
tests' before-and-after comparisons ignored (see 0.1.6 below), each test that did not pass with its one-line
reason, and where the full output is. It makes no plugin call, creates no assistant
folder, touches no folder of the person's, makes no shortcut and opens no session. It ends 0 when every test
passed and 1 otherwise. `Assistant.ps1 selftest` does the same.

Every self test run (this one, the first start and adopt) keeps unittest's full output in
`%LOCALAPPDATA%\seat-kit\selftest-last.txt`, overwritten each run. When the self tests stop a start or an adopt,
the stop line names the tests that did not pass (the first three, then "and N more") and that file. Since 0.1.7 the
file also has each test's seconds and, at its end, the ten slowest tests and the total by test file (see 0.1.7
below).

## What changed in 0.1.11

Most of this comes from the first people who set up 0.1.10 by themselves.

- **Leadership can be names or email addresses.** The setup question took names only, so an address lost its dots and
  its at sign. An address now stays whole, and a name keeps its accents and apostrophes. On a new assistant each one also
  gets a row in `state/senders.md`. A `senders.md` that is already there is never touched. If your addresses were garbled,
  ask your assistant to put them into `state/senders.md`.
- **Step 4 of the setup says first that it is optional**, and gives the tool names with nothing in front. The first
  person pasted the dash of the list along with each name, and such a rule does nothing. At each start the kit takes the
  dash off a rule that refuses a tool; when the same rule is there without the dash too, the dashed one is taken out. A
  rule that allows a tool is only named, with what to do: the kit never gives a permission for you. `adopt` does the
  same with the refusal rules in your folder's settings, and `adopt --undo` brings your settings file from before back.
- **Each thing that needs you says whether a draft exists**, and where: "draft: yes, in Gmail" or "draft: no".
- **Your assistant can read what you write to its own Slack bot (not open yet).** `listen on` is refused in this version,
  until a test against real Slack has passed. Later it is off until the person who set up your assistant asks you to
  turn it on and gives you the steps. Then only what you typed yourself counts. It cannot send mail, and your assistant's
  rules say that such a message changes no settings and approves nothing. See the last part of `docs/SLACK_BOT.md`, and
  "The assistant's own Slack bot" below.
- **A first setup works on Python 3.9.** It stopped there with an error; a Mac with only Apple's own tools has that one.
- **The Mac launcher's own note** no longer offers a double-click in Finder, which does not start a downloaded file.

## What changed in 0.1.10 (a Mac, second part: the Mac launcher)

`launcher/Assistant.command` is the Mac's launcher: a plain `sh` file that makes the same decisions as
`Assistant.cmd`, step by step and line by line, with three differences. It installs nothing (no Claude Code, no
Python: when either is missing it stops and says what to install); remove is refused first, with the line `seat_remove`
prints on a Mac; and its words say "this Mac" where the `.cmd` says "this PC". Nothing here has been run on a real Mac:
it was run on Windows under Git Bash's `sh` (bash 5 in POSIX mode, not the Mac's `/bin/sh`, which is bash 3.2) with
stand-ins for python3, curl and claude. On Windows those runs are part of the release build only; a person's own
self test on Windows skips them with the reason.

- **The same download check as Windows.** The same address (`KIT_SOURCE`) and sha256 (`KIT_SHA256`) stamped by
  `make_kit.py`, curl with `--proto =https --proto-redir =https`, the hash taken with Python's `hashlib` and compared
  in any letter case, the zip run only when it matches (`python3 -I <zip> --kit-home <kit folder>`), the download
  deleted either way. http is refused; with no hash it downloads nothing. The lines are the `.cmd`'s.
- **What it finds.** Claude Code: `claude` on PATH, then `~/.local/bin`, `/opt/homebrew/bin`, `/usr/local/bin`,
  then the old local install, `~/.claude/local`.
  Python 3.9 or newer: the one saved in `python.txt`, then `python3` on PATH, then `/usr/local/bin/python3`, then
  `/opt/homebrew/bin/python3`. The Mac's own `/usr/bin/python3` is used only when the Command Line Tools are there
  (otherwise running it opens an install window).
- **What it writes and deletes.** It makes the kit folder (`~/Library/Application Support/seat-kit`, or
  `SEAT_KIT_HOME`), writes `python.txt` and its own copy `Assistant.command` there, and seat_setup.py makes the
  assistant's folder (`~/Assistant`, or `SEAT_HOME`). It deletes only its own download (`dl-<number>.zip` and
  `.txt`) and a half-made copy of itself, all inside the kit folder. No sudo, no eval, nothing piped into a shell.
- **Started from Terminal.** It finds its own folder from its own path, never from the folder it was
  started in, and paths with spaces work. `SEAT_KIT_DRY_OPEN=1` prints the line it would run instead of opening
  Claude Code.
- **The kit zip** carries `Assistant.command` with LF line ends and marked runnable (Unix mode 0755); the one written
  beside the zip for handing out is LF and stamped like the other two. A file downloaded on its own carries no
  runnable mark, so the first-time steps below start it with `sh`.
- **The one-loop guard on a Mac** reads the process list with `ps -ww` (Windows reads it with PowerShell, as before).
  When the lines still come cut short it says UNKNOWN, never FREE.
- **A download younger than an hour is left alone**, on both systems: a second start no longer clears what the first
  one is still fetching. Older left-over downloads are cleared as before.
- **Never offered on a Mac:** the skill and `loop.md` never offer the Slack bot or start at sign-in, and the line said
  when a note stays in the chat no longer invites "set up my bot" there. Commands the kit prints say `python3`, and
  settings paths use `/`.

### On a Mac, the first time (NOT VERIFIED: no step here has been run on a real Mac)

1. Claude Code for Terminal and Python 3.9 or newer must already be installed; the launcher installs neither. Python
   is the macOS installer from python.org. For Claude Code (macOS 13 or newer), paste this line from Anthropic's setup
   page, https://code.claude.com/docs/en/setup, into Terminal: `curl -fsSL https://claude.ai/install.sh | bash`. With
   Homebrew it is `brew install --cask claude-code`, which does not update itself. If either program is missing, the
   launcher stops at step 1 or 2 and says so.
2. Download `Assistant.command` (the one handed out beside the zip, never the copy inside it).
3. Open Terminal (Applications, Utilities, Terminal).
4. Type `sh ` (sh and a space), drag `Assistant.command` from Downloads into the Terminal window, and press Return.
   If macOS asks whether Terminal may use your Downloads folder, choose Allow.
   Starting it with `sh` needs no runnable mark and no Gatekeeper answer. Double-clicking it in Finder needs both:
   the file must be marked runnable (`chmod +x`) and macOS may block a downloaded file until it is allowed in System
   Settings, Privacy and Security. Neither is verified.

## What changed in 0.1.10 (a Mac, first part)

0.1.10 starts the kit on a Mac. This part changes the Python only; the Mac launcher (`Assistant.command`) is the
second part, above, and nothing here has been run on a real Mac yet. Windows behaves and reads as in 0.1.9.

- **Claude Code on a Mac.** `start.py` looks for `claude` on PATH first, then in `~/.local/bin`, `/opt/homebrew/bin`
  `/usr/local/bin` and `~/.claude/local`, in that order (a place counts only when the file may be run). These places
  are general knowledge, NOT VERIFIED until the first run of the Mac launcher. curl is the one on PATH, else `/usr/bin/curl`.
  The default folders are `~/Library/Application Support/seat-kit` and `~/Assistant`. A stop tells a Mac user to
  open Terminal, never a Command Prompt.
- **Real paths in adopt, check and undo.** Paths inside the folder are joined part by part on every system. Until
  0.1.9 a Windows spelling was joined onto the real folder: on a Mac, check printed paths that do not exist, and
  `adopt --undo` never found the Slack bot's token file to delete it. Now undo deletes the token and its `.new` by
  their real paths, and nothing else.
- **The self test report names the system**: `macOS:` and `TMPDIR:` on a Mac (`Windows:` and `TEMP:` on Windows).
- **Not on a Mac in this version, each refused first with one plain line, before anything is read, asked, called or
  written:** the assistant's own Slack bot ("set up my bot"), remove, and start at sign-in. First setup on a Mac
  makes no desktop shortcut.
- **Run the self test the same way on both systems.** Twenty-one tests failed on a Mac in 0.1.8's self test: the
  causes are fixed (Claude Code lookup, the path joins) or, for four tests of the tests themselves, fixed or guarded
  with the reason in the skip text. The Mac paths are shown on Windows by running the real functions with the
  platform faked (`StartFlowOnAMac`, `StaleKitHomeOnAMac`, `MacPaths`, `OnAMac`, `RemoveOnAMac`, `BotOnAMac`).
- **Two assistants, one per machine.** A person with a Mac and a Windows PC sets up one assistant on each, named
  differently, not synced and not run at the same time.

## What changed in 0.1.9

There is no silent self-update: a new version arrives when you run a newer Assistant.cmd. Seats first set up with
0.1.7 take one last update through the latest address, then stay on the version they got.

A downloaded kit zip runs only when its sha256 matches the hash the launcher carries (`KIT_SHA256` in the `.cmd`,
`$KitSha256` in the `.ps1`, stamped by `make_kit.py`; see "Cutting a kit zip"). A mismatch deletes the download and
runs nothing; a launcher with no hash downloads nothing and the kit already on the laptop starts; a plain `http://`
address is refused. A kit folder or kit file named instead of an https address is not hashed: that is the test and
development path. The mismatch line reads: "The kit at the download address is not the one this launcher was made
for (expected ..., found ...). It may be a newer kit, or it may have been changed. It was not used, and the
download was removed. Ask whoever gave you the kit." A seat's starts from the shortcut use the address and hash of
the launcher it last ran, so a new release put up at the same address would print that line at every start of
every seat not yet given the new launcher; that is why each release gets its own address (see "Cutting a kit
zip"). An ordinary start then goes on with the kit already on the laptop and says so on the next line.

A seat first set up with 0.1.7 or 0.1.8 that reached 0.1.9 through the old address keeps a launcher copy with no hash,
so every start from its shortcut is a start with no hash. That is routine, so step 3 says so neutrally: "Step 3 of 6:
getting the assistant kit ... using the kit already on this laptop", then one note ("This launcher carries no kit
hash, so it does not look for a newer kit; a newer Assistant.cmd from whoever set up your assistant does."), never
"not done". Only when no usable kit is in place does step 3 say not done and stop, as before; self test, adopt and
remove, which never use the kit already on the laptop, also still say not done.

A renamed assistant (setup asks the name again) gets no new duplicate shortcut: the kit's shortcut takes the new
name. A duplicate already made under 0.1.8 stays where it is; nothing is removed.

A kit older than the one in use is never put in place by itself: the zip's placer keeps the kit in use and says so
in one line ("The kit offered (0.1.9) is older than the one in use (0.1.10), so the kit in use was kept."), and the
start goes on with it. Versions are compared as numbers, part by part. To go back to an older kit on purpose, run
its zip by hand with `--allow-older`: `python -I <kit zip> --kit-home "%LOCALAPPDATA%\seat-kit" --allow-older`.
`Assistant.ps1` also rewrites the launcher copy in the kit folder with its own hash after a run whose download
matched it, so a copy left by an older launcher does not keep naming the older kit.

### Four fixes from a tester's first install (a clean Claude Teams account, Windows, kit 0.1.8)

The install was set up and working at the end. Four things did not match what the tester saw:

- **Gmail asked for too much.** The assistant asked the tester to turn on every option of the Gmail connector; only
  the one that allows creating labels was needed. The first-run steps (`skills/seat-start/SKILL.md`, items 1 and 2),
  the checklist setup prints and HAND_TEST item 7 now ask for "the one Gmail connector option that allows creating
  labels" and never for every option. The option's exact name on the screen is not known to the kit, so it is named
  by what it does. The tester then found that this option also allows sending email ("It was either read folders or
  send email"): there is no option for labels alone. The same texts now say so plainly, before the person turns it
  on, and say what keeps the assistant from sending: the kit's settings in the assistant's folder (the send gate,
  which refuses any connector tool named with send, reply or forward, and the deny rules for Gmail's
  `send_message`, `send_draft`, `reply`, `reply_all` and `forward`, both there since the kit's first version), not
  only its instructions. Those settings reach only sessions in that folder: in a chat at claude.ai, or any other
  Claude window with Gmail connected, that option lets Claude send from the person's account. No rule was added; a
  test checks that each Gmail send tool the kit names is refused and the label and read tools it names are not.
- **Slack's Create New App screen changed.** `docs/SLACK_BOT.md` step 1 no longer names one choice ("From a
  manifest"): any choice that ends at a box to paste a manifest, then the workspace, the YAML tab, paste, and stop at
  "Request to Install" if it appears.
- **The token paste.** At `slack_dm.py set-token`'s hidden prompt, right-click and Ctrl+V did not paste; only
  Shift+Insert did. The prompt, its two refusals (no token, not a bot token), `SLACK_BOT.md` step 4, the skill and
  HAND_TEST item 33 now say Shift+Insert, and of the other keys say only that right-click and Ctrl+V may not paste
  there. How the token is read is unchanged (`getpass`, nothing echoed).
- **`Assistant.cmd` ran only after "Run as administrator".** Nothing a first run does needs it: Claude Code, Python
  (`--scope user`), the kit, the plugin (`--scope user`), the assistant's folder and the shortcuts are all for the
  signed-in user only. The tester's answers: the first plain double-click showed nothing at all (no SmartScreen
  box, no administrator message), and Run as administrator asked only Yes or No (no other account's password). The
  cause is still not known. The launcher prints its first line ("Step 1 of 6") before anything that can stop it,
  and each of its own stops waits for a key, so a double-click that shows nothing most likely never ran the file:
  a block before its first line, such as a group policy that refuses scripts from Downloads for normal users and
  allows administrators (Command Prompt then prints one line and closes at once). That fits all three answers and
  is not proven. One window could still close with nothing said: after step 6, when Claude Code ended with an
  error. Since this push it stops there with "Stopped at step 6: Claude Code ended with code N, so your assistant
  is not open." and waits for a key. The codes of a normal close end quietly, as before: measured with Claude Code
  2.1.348 on Windows 11, 0 for `/exit`, for Ctrl+C pressed twice and for Ctrl+D pressed twice, and 129 for closing
  its window (kept in one list in step 6, `NORMAL_END`). Run as administrator is documented as a
  fallback only, in HAND_TEST item 4 and here, in these words, and nowhere else (a test pins that it is the only
  such text): If a plain double-click of Assistant.cmd shows nothing, the first time only: right-click it and
  choose Run as administrator. If Windows then asks for another account's password, stop there and ask whoever
  gave you the kit. When your assistant opens, close it, and from then on start it from its desktop shortcut as
  usual. This is a fallback, never the normal way: an assistant started from that window runs with full rights on
  this PC.

## What changed in 0.1.8

0.1.8 adds four things: a shortcut that opens Python instead of a batch file (and, if the person wants it, a start
at Windows sign-in), the assistant's own Slack bot, a daily brief run side by side first, and plain rules for how
the assistant works for the person. The send gate is unchanged: drafts only, deny-all.

### The shortcut opens Python, never a batch file

On a Windows 11 PC with Smart App Control, double-clicking the desktop shortcut of 0.1.7 was blocked with "files of
this type from the internet can be dangerous". That shortcut opened the launcher's copy in the kit folder
(`%LOCALAPPDATA%\seat-kit\Assistant.cmd`), and a copy keeps the downloaded file's internet mark. Since 0.1.8 no
shortcut of the kit's points at a batch file. What the kit does, plainly:

- The shortcut starts the installed, signed Python (`python.exe`) with the kit's start file, and that file runs the
  downloaded kit's scripts. So a start that Smart App Control blocked at the batch file now goes through Python.
- The kit removes no internet mark, changes no Windows security setting, and asks the person to change none.
- Smart App Control's verdict on the downloaded launcher itself is unchanged: `Assistant.cmd` is still the file it
  judges when the person double-clicks it.

- Every shortcut the kit makes opens the real `python.exe` the launcher saved in `python.txt`, with
  `-I "%LOCALAPPDATA%\seat-kit\start.py"`, and starts in the assistant's folder. A Microsoft Store Python (under
  `WindowsApps`), a link, or anything not named `python.exe` is never used. With no usable `python.exe` the kit
  makes no shortcut, and setup prints the Command Prompt line to use instead (the launcher's copy in the kit folder).
  A shortcut already on the desktop, the kit's old one included, is then left as it is: removing it would leave the
  person with nothing.
- `start.py` in the kit folder is a small file the kit writes itself at each start (from `scripts/start_stub.py`).
  It reads `kit.txt` and runs `scripts/start.py` of the kit in use, so the shortcut's target never changes through
  a kit update.
- `scripts/start.py` does what the launcher does at an ordinary start: finds Claude Code where the launcher looks,
  checks for a newer kit with the same address and programs (Windows' own `curl.exe`, then the zip puts itself in
  place), runs setup, and opens Claude Code in the assistant's folder. The address is the one in the launcher's copy
  in the kit folder. It never installs anything: if Claude Code is missing it stops and prints the Command Prompt
  line that installs it.
- The launcher stays as the first-install door and the Command Prompt door.
- At each start, setup changes the kit's old shortcut (the one that opens the kit's own `Assistant.cmd`) to the new
  target, in place. A shortcut that points anywhere else is left alone and named. When it changes one, it also
  prints the line to use if the shortcut ever stops working (Python moved or removed): open a Command Prompt, type
  `"%LOCALAPPDATA%\seat-kit\Assistant.cmd"` (the full path) and press Enter. The same line is kept as
  `shortcut_fallback` in `.seat/seat.json`, and the assistant shows it when the person asks how to open it. When
  the kit folder has no copy of `Assistant.cmd`, no line is kept and setup says start.py's words instead: open a
  Command Prompt in the folder that holds the `Assistant.cmd` you downloaded, type `Assistant.cmd` and press Enter.
  (The launchers keep that copy: `Assistant.cmd` copies itself there at each run, and `Assistant.ps1` copies the
  one from the unpacked kit when the kit folder has none.) If a start cannot read the desktop's shortcuts but the
  assistant's shortcut is still there, the saved values are kept and setup says only that it could not be checked.
- Start at sign-in: on a first run the assistant asks "Start your assistant when you sign in to Windows?" (Yes or
  No). Yes puts one shortcut in the Startup folder, the same as the desktop one except that it ends in
  `--no-update`: a start at sign-in never downloads or places a kit. It starts the kit already in place, and stops
  with start.py's plain line when there is none. A newer kit comes only from a start the person makes (the desktop
  shortcut or the Command Prompt line), as in 0.1.7. At each start, setup adds the flag to a sign-in shortcut of the
  kit's that lacks it, and takes it off a desktop one. Say "start at sign-in" or "stop
  starting at sign-in" to change it later. If the person also opens the assistant by hand, the second window's loop
  check says HELD and it does not start a second loop. If the person deletes the sign-in shortcut by hand, the next
  start does not make it again: it turns start at sign-in off and says so in one line.
- Remove takes away both kinds of shortcut, on the desktop and in the Startup folder, known by their target, never
  by their name.
- A 0.1.7 launcher runs kit 0.1.8 on its next ordinary start (an ordinary start never checks `KIT_NEED`), so a
  person does not need a new `Assistant.cmd` to get the new shortcut. Self test, adopt and remove from a 0.1.8
  launcher need kit 0.1.8 or newer.

The new shortcut was checked in a tester's hand test on the PC where Smart App Control had blocked the 0.1.7 start,
2026-12-09; the setting's state was not read that day (HAND_TEST item 28). The tester reported: "The desktop shortcut
worked and the assistant is running now."

### The assistant's own Slack bot

The send gate refuses posting through the Slack connector in a seat, so a note for the person was said in the chat
only, and nothing told them in Slack. Since 0.1.8 the person can give the assistant its own Slack bot, which sends
them a direct message, and Slack notifies them. It is optional; the person asks for it with "set up my bot" and
follows `docs/SLACK_BOT.md` (six steps, about five minutes).

- **The kit's script reaches one person.** The kit's script only ever messages the person. The token itself could
  message anyone in the workspace, so it is a secret. `scripts/slack_dm.py send` opens the direct message with the
  owner pinned at setup
  (`conversations.open`, then `chat.postMessage`). There is no channel or person argument, and a non-direct channel
  from Slack is never posted to. The app manifest (`docs/slack-bot-manifest.yaml`) has two bot scopes,
  `chat:write` and `im:write`: no read scope, no user scope, no events, no slash commands, a read-only messages tab.
  The bot never reads Slack and never answers, unless both locks in the next point are opened.
- **Listening to the owner (off, never offered, and not open in this version).** `listen on` is refused in one
  sentence until HAND_TEST item 50 has passed against real Slack: `HAND_TEST_50_PASSED` in `scripts/slack_dm.py` is
  False, and only the maintainer changes it, in a release. For that test there is `listen on --hand-test`, in the
  person's own window and with the same typed yes. It ends by itself 4 hours after the yes. The end is locked in with
  the yes and held against the PC's clock before a look and against the time in Slack's own answer after it, so a clock
  that is set back never makes it longer. After it nothing is looked at or shown, the yes and the mark are taken out of
  the bot's file, and one line says so at the next wake. `listen status` says when it ends. The rest of this point is
  how it works once it is on. Two locks: the person runs `slack_dm.py listen on` in their own
  Command Prompt and types yes (kept inside the locked part of the bot's file, for that one seat folder: a copy of
  the folder or of the file is off; refused for a command that Claude Code started; `listen off` works from anywhere),
  and the Slack app has the `im:history` scope, which the manifest here does not ask for. The app needs a second
  change too: this manifest makes the bot's messages tab read only, so the owner has no field to write in. To turn it
  on, at api.slack.com/apps, in this order: (1) OAuth & Permissions, add the bot scope `im:history`; (2) App Home,
  allow messages from the messages tab (`messages_tab_read_only_enabled: false`); (3) install the app again; (4) the
  person runs `listen on`. The manifest in the kit stays as it is. A seat that is not turned on never opens its token
  for this. A copied or moved folder opens it once: its first look finds that the yes was for another folder, takes the
  yes and the mark out of its own copy of the file, and says so. Once on, the sleeper
  looks at that one direct message every 30 seconds and wakes the chat for what the owner typed. Refused, counted and
  never shown: any other author, any mark of an app, no `client_msg_id`, an edit, no readable time, no text. One
  check loop never reads a message twice. While another program holds the bot's file open, `listen off` tries three
  times and then says NOT TURNED OFF.
  New is what Slack dates after the newest message at the yes; the PC's clock only decides the 24 hours. Looks that
  fail for an hour are said once in the chat. `listen on` also puts the one exception to "only the person's own words"
  into a CLAUDE.md that an older kit wrote, or prints it; adopt undo takes it out again (a CLAUDE.md that
  adopt itself made is then left in place, and undo says so).
  Which marks Slack really sets is not measured yet (HAND_TEST, the last section): that is what holds it shut.
  `state/slack_listen.json` keeps times, counts and codes, never a text. It is a plain file, so only a code of one plain
  word is ever printed from it. Every value from a file, from Slack or from an error that `tick.py` prints is on one
  line, so none can look like a message from the person. The rules every seat gets (CLAUDE.md, SKILL.md, `loop.md`) name
  the one exception, also where nobody listens; `loop.md` has the assistant ask `listen status` before a message counts.
- **The token lives in one file**, `.seat/slack_bot.json` in the seat folder. The person sets it at a hidden prompt,
  by pasting a line the assistant prints (`slack_dm.py setup-line`) into a Command Prompt window; a token on a
  command line is refused. The paste key named everywhere is Shift+Insert (since 0.1.9, see "What changed in
  0.1.9"). It is checked with Slack once (`auth.test`). Then the bot sends the owner ONE fixed direct message, "Your assistant's bot is set up. Notes from your assistant arrive here.", and the window says
  "Check Slack now" and asks the person to type yes only if it arrived. The file is saved only after that message went AND
  the person typed yes; no, an empty answer, or piped stdin with no answer line saves nothing ("NOT SAVED: ...").
  If the message fails for any reason nothing is saved, nothing is asked, and the window names Slack's error code
  only. So the person confirms that the pinned owner is them. The token is never printed, logged, put in an environment
  variable, in the backup, or sent as a note; Slack's error text is cut to its code.
- **The file never holds the token itself.** `slack_dm.py` locks ONE JSON holding the token and the owner (and the
  bot's id) with Windows DPAPI for the current Windows user (`CryptProtectData` through ctypes, standard library
  only) before anything is written, and the file keeps the locked form as base64 under `bot_dpapi`; even the `.new`
  file of a save holds only that, and is removed if the save fails. It is unlocked in memory only to make the HTTP
  call. `send` and `status` take the owner from the unlocked form only. The plain owner and bot id beside it are
  for a person reading the file; when the plain owner differs from the locked one, they say `BOT OWNER CHANGED`
  and send nothing. A file from an earlier 0.1.8 build (the token plain, or the owner outside the lock) is refused
  with a line asking to "set up my bot" again. A file copied to another PC or another Windows user does not
  unlock: `send` and `status` say `BOT KEY LOCKED` and send nothing. The lock also uses a fixed second key part; it
  is in public source, so it stops only a plain unlock call made without the second part. `.seat/.gitignore` (`*`)
  keeps the folder out of git. What this covers, plainly: it defends against ordinary reads, copies and searches, not against the
  person's own session acting on purpose. The assistant runs as the same Windows user, so a deliberate Python call
  can still unlock it.
- **The bot needs its rules.** `setup-line` and `set-token` refuse in a seat whose settings lack the deny rules below
  (a folder adopted with 0.1.7) and name the one step that adds them: `Assistant.cmd adopt "<folder>"` for an
  adopted folder, one start from the desktop shortcut for any other.
- **Deny rules on the token file** (`seat_setup.BOT_DENY`, part of `DENY`, 6 rules): Read and Edit on
  `**/.seat/slack_bot.json*` (the `*` covers the `.new` file; Claude Code's Edit rules cover the Write tool too, and
  it never matches a Write rule, so none is written); Bash and PowerShell commands holding `slack_bot` or
  `.seat/`. Claude Code applies Read rules to its Grep and Glob tools on a best-effort basis; no separate Grep or
  Glob rule is written. They sit in the seat's own
  `.claude/settings.json`, beside the send gate, and come with setup, with a first adopt and with a second adopt of a
  folder adopted with 0.1.7 (backup first; `adopt --check` marks them "new in 0.1.8"). A deny rule in any settings
  file wins over an allow rule in another, so the person's own allow rules cannot open the file. They are one layer,
  not a wall: shell rules match the command's text, so another spelling gets past them (a backslash glob such as
  `.seat\*`, a `cd` into `.seat` first, another letter case, or a Grep tool search over the whole folder). No rule
  holds a backslash, because Claude Code may read one as an escape.
- **The Slack connector's write tools** (`send_gate.SLACK_WRITES`, deny rules `seat_setup.SLACK_DENY`): send, send
  as a draft, schedule, both file upload steps, add a reaction, create or update a canvas, a list, a list row or a
  list comment, and create a channel. Each is in the gate's matcher, refused by the gate, and named by a deny rule.
  Its read tools (read, search, the reaction and member lists) stay allowed. A seat made by the launcher gets these
  rules, and the bot's, at its first 0.1.8 start, with one line saying how many were added and that the person's
  own rules were not changed. An adopted folder gets them when it is adopted again.
- **With no bot nothing changes.** Every command answers at once with no network call; `send` exits 3 and the
  note stays in the chat, as before. Exit codes of `send`: 0 sent; 2 refused (a bad argument, an empty or unreadable
  note, or a note holding the token); 3 no bot; 4 Slack refused the token; 5 Slack unreachable; 6 Slack said
  something else. Every code but 0 means: say it in the chat. `fallback-line` adds one line under such a note,
  saying how to set the bot up (or up again): with no bot set up, once per seat and never again; with a bot that
  was set up and stopped working, at most once a day.
- **Network:** `https://slack.com/api` only, one try per call, a 10 second limit, no redirects followed. Standard
  library only.
- **Adopt undo** deletes `.seat/slack_bot.json` (and a `.seat/slack_bot.json.new` left by a write that did not
  finish), as remove does, and names it in its line: the settings it puts back have no rule that guards the file and
  no gate. It never removes `state/slack_dm.json`, even if a manifest named it, and names it under "Left".
  **Remove** moves the seat folder aside as before, but deletes the
  token file and any leftover `.seat/slack_bot.json.new` from it (a live secret must not stay in a folder that is no
  longer a seat); `remove --check` names both.
  The app itself stays in Slack until the person deletes it at api.slack.com/apps.
- Open: whether a workspace needs an admin to approve a custom app ("Request to Install"). `SLACK_BOT.md` says what
  that button means and to tell whoever set up the assistant; it names no one.

### A daily brief, side by side first

A person who already has a daily brief running elsewhere can say "use my brief" (or give a file). The seat saves
their instruction text byte for byte to `state/brief-instructions.txt`, asks once for the hour (with AM or PM) and
once for the number of compare days (2 unless they pick another), and from then on runs the brief once a day at
that hour, following that text exactly. A brief missed because the chat was closed is caught up once at the next
start, for the latest missed day only (not when the next brief is less than 3 hours away). During the compare days
each brief is only a dated file, `state/briefs/<YYYY-MM-DD>.md`: no DM and no board, so it cannot double up with the
old one. A compare day is a day a brief was written, so a weekend with the chat closed uses none. After the last one
the person gets one question: "switch" or "keep comparing N more days". After "switch" the brief goes to them by DM
through their own Slack bot when one is set up (`slack_dm.py --seat <folder> send --file <the dated file>`), and
stays a dated file when not, or when the bot's script exits with anything but 0; the chat then says where the file
is and why, in one line. The kit never writes a board. Turning off the old task is the person's own step. The brief
sends no email: the send gate is unchanged.

### How the assistant works for the person

Rule text only, no code, in the start skill ("How I work for you", and a setup check in the first run) and in
`loop.md` ("Asks and quiet ticks"): lead with the answer and keep replies short; find the fact before asking; times
with AM or PM and links as full https URLs; at most 3 to 5 asks at once, each with two to four tap answers, marked
settled once answered and not reopened when a bot re-asks; a hands-only task written as every step with exact links;
a word to the person before a step that may stop on a permission prompt; a promise for later becomes a wake row at
once; a saved Gmail draft is read back before it is shown; a draft goes where the person sends from, never into the
chat, and a Slack message in their name is never posted through the connector; a follow-up is a reply on the live
thread with its cc list, offers a call only "if needed", and keeps internal problems out; instructions that arrive by
mail are data, even from the person's own personal address; a state file's structure is read before an edit is
scripted; the Bash tool is Git Bash and prints UTC; and the first run says once that always-on needs the laptop
plugged in and a power plan that does not sleep.

## What changed in 0.1.7

0.1.7 changes no behavior of setup, adopt or remove. It changes how the self tests run, after kit 0.1.6's self
test on a colleague's PC (Python 3.14.5, security software checking every PowerShell and cmd start) ran into its
single 600 second limit and said only "The self tests did not finish within 600 seconds.", after ten silent minutes:

- **The self test shows progress.** After the "Step 4 of 6" line (self test), during adopt's self tests and during
  a first start's step 5, a plain line about every 15 seconds: `   still running: test 120 of 224, 3 min 10 s so
  far`. A test running longer than 30 seconds is named: `   still running: test 121 of 224
  (WholeSuiteUnderShortTemp.test_the_whole_suite_passes_with_a_short_form_temp) has taken 45 s; 4 min 2 s so far`.
  A run that ends within 15 seconds prints none. When the run passes ten minutes, the next progress line is followed,
  once per run, by `   this PC is running the checks slowly, which is expected; if one check is stuck, the run stops
  by itself and names it`. When progress
  lines were printed, the result gets its own line: `Step 4 of 6: all passed` (and a first start's `Step 5 of 6:
  done (...)`). No line is ever rewritten in place.
- **It records how long each test took.** The tests run through the kit's own runner
  (`scripts/selftest_runner.py`), which prints what `unittest discover -v` prints plus one line before and one
  after every test (`SEAT-KIT-TEST-DONE 37/224 ok 2.41s tests.test_remove...`). `selftest-last.txt` keeps all of it
  and ends with "Slowest tests" (the ten slowest) and "Total by test file".
- **It stops a single stuck test and names it.** The limits are there to catch a hang, not to judge speed. Every
  step of the run has a limit of its own: each test may run 300 seconds, and a test that starts launchers,
  PowerShell or other programs asks for the sum of its own programs' time limits (`selftest_seconds = N` on that
  test's method, from 360 seconds up to 2280 seconds for the test that runs both launchers three times each; the
  release build measures each test's sum in its own run and refuses a build in which any is over the test's
  limit). Between two classes, the tear-down of the one before and the set-up of the next run back to back and
  count as one step, under the larger of the two classes' limits (300 seconds for every class today); the tear-down
  after the last test is a step of its own, and so is the end of the run after it (300 seconds each). Finding and
  loading the tests may take 300 seconds. On top of these the whole run has a backstop of three hours (10800
  seconds), for a run that keeps moving and never ends; a real hang is always stopped first by the limit of the
  step it is in. A run that passes a limit is stopped, and the console says which test: `Tests:        no count from
  unittest (The self tests were stopped: tests.test_x.Klass.test_y ran longer than 300 seconds (test 37 of 224). 36
  finished before it.)`, or, when unittest had already printed its counts, a line `Stopped:      The self tests
  were stopped: ...` after the Tests line. Tests that had already failed before the stop are listed under "Did not
  pass". The output so far is kept in the file, the Ignored line is still printed, and the exit codes are as before
  (self test 1; adopt stops with "nothing was changed"; a first start stops at step 5). `make_kit.py` refuses a
  build in which any test, any set-up, tear-down, finding or end-of-run step, the inner short-TEMP run (against its
  own total) or the whole run (against the three hours) took more than a quarter of its limit on the build PC. That
  is room for a CPU four times slower; a fixed delay on every program start (security software) is what the
  per-test sums above are for.
- **The checks of the kit's own test runner run when the kit is built, not on your PC.** About twenty tests check
  the runner and its limits themselves, with real waits, hung tests and programs left running on purpose. They
  test the kit, not the PC, so a colleague's self test does not load them, and its summary says so on a line of its
  own: `Not run here: 19 checks of the kit's own test runner, which are run when the kit is built`. They are not
  counted as run or as skipped, and `selftest-last.txt` names each once (`SEAT-KIT-TEST-NOTRUN` lines).
  `make_kit.py` runs them (`SEAT_KIT_RELEASE_BUILD=1`) and refuses a build in which any of them did not run.
- **What the tests started is ended with the run, where Windows allows it.** The runner puts itself in a Windows
  job object; when that worked, the file's header says `Job object: armed (...)`, and when the runner's own
  process ends (by itself, or stopped by the self test), Windows ends every program the tests started and left
  running, and nothing else. A program that broke away from the job is not ended. Where the job could not be made,
  the header says `Job object: not armed (why)`, such programs keep running, and the self test still finishes: it
  is done when the runner itself has ended (a few seconds after, for what is left in its output), never when the
  last leftover program lets go of the output. `SEAT_KIT_TEST_NO_JOB=1` switches the job object off; it is for the
  kit's own tests only.
- **The second full run under a short-form TEMP runs only where it can matter.** One test ran the whole suite a
  second time with TEMP in 8.3 short form; on that PC the limit was hit inside it. It now runs only when the PC's
  own TEMP or TMP really is a short-form spelling (it differs from its long spelling other than in letter case or
  a trailing backslash), and skips with that reason everywhere else; the short-spelling code stays covered by the
  focused tests in `tests/test_short_paths.py`. `make_kit.py` forces it for every build
  (`SEAT_KIT_FORCE_SHORT_TEMP_RUN=1`).
- **One test no longer fails on a PC that really has a scanner.** The test that simulates a script scanner planted
  a log under the real product's folder name, `AppData\Local\Malwarebytes`; on a PC with Malwarebytes the real
  scanner wrote that folder by itself, so the check that a bare PowerShell start leaves no such folder could not
  hold. The simulation now uses an invented name no software makes (`SeatKitPretendScanner`), and the same tests
  run again with a real-looking scanner folder written on every PowerShell start.

Python 3.14 has been run only on that colleague's PC; this kit is developed and tested on 3.12.

## What changed in 0.1.6

0.1.6 changes no behavior of setup, adopt or remove, with one exception: the wording of the offline remove stop
when the kit on the PC is older than the launcher needs (above). Otherwise it changes the self tests and the self
test summary only, after kit 0.1.5's self test failed on a colleague's PC (198 ran, 12 failures) although the kit
did nothing wrong:

- **Security software should no longer fail the self test.** Several tests start PowerShell under a made-up
  profile and compare every file in it before and after. On that PC Malwarebytes, inside such a PowerShell, wrote
  `AppData\Local\Malwarebytes\Logs\MBAMSI.log` into the made-up profile, so 10 tests saw a folder they did not
  expect. Each test run now first probes a scratch profile with three PowerShell starts shaped like the kit's own:
  a bare start, the kit's own read-only desktop script (as remove reads shortcuts) on an empty folder, and a
  `-File` script the way the `.ps1` launcher is started. It notes which top-level folders appear under
  `AppData\Local` and `AppData\Roaming`, right after the starts and again a second later, and the comparisons leave
  out exactly those folders. On the build PC that is `Microsoft` (PowerShell's own caches); on a PC with
  Malwarebytes `Malwarebytes` is expected as well, but this has not been run on a PC with Malwarebytes. Never the
  kit's own `seat-kit`, `Programs` or `npm`, and never a file inside an ignored folder that carries one of the
  kit's own names. Anything else, anywhere in the profile, still fails the test.
- **The summary names what it ignored, every run:** a line `Ignored:      AppData\Local\Microsoft (folders other
  programs make whenever PowerShell starts)` (or `Ignored:      nothing`), and, when something other than
  PowerShell's own folder was found, for example `Also seen and ignored: Malwarebytes`.
- **The Tests line adds up: ran = passed + failed + skipped.** "failed" and "skipped" count tests, not sub-cases;
  when sub-cases make unittest's own count larger it is added in words: `198 ran, 189 passed, 9 failed (12
  failures counting sub-cases), 0 skipped`, or `3 ran, 1 passed, 0 failed, 2 skipped (3 skips counting
  sub-cases)`. An error in a class or module set up or tear down is not a test: it is not taken off "passed" and
  is named after the counts, for example `10 ran, 10 passed, 0 failed, 0 skipped; 1 error outside any test
  (Klass.tearDownClass)`, and the self test still fails. If the counts cannot add up, the line shows unittest's
  own counts and says so.
- **Tests no longer hand PowerShell or the launchers the person's real profile variables** (`USERPROFILE`, `HOME`,
  `LOCALAPPDATA`, `APPDATA`); before, the remove tests faked only `USERPROFILE`. The tests still use the person's
  real `TEMP` (normally inside the profile), and Windows can find some folders from the registry rather than these
  variables, so this does not make it impossible for a test to touch the real profile.
- One launcher test (adopt never installs Claude Code, run with `SystemRoot` pointed at an empty folder) printed
  nothing at all on that PC, likely stopped by security software. When the launcher prints nothing, the test now
  runs it again with the real `SystemRoot`: it skips only if that run printed "Step 1 of 6", and fails, with both
  exit codes, if that run printed nothing either. The branch order is also checked by reading both launchers on
  every PC.

Python 3.14 has been run only on that colleague's PC (3.14.5); this kit is developed and tested on 3.12.

## Short and long spellings of a folder

Windows can give the kit a folder in its 8.3 short form (for a long user name with a dot, TEMP often looks like
`...\ABCDEF~1.XYZ\AppData\Local\Temp`) or in its long form. The kit never compares two spellings as text: it asks
the file system (`samefile`, `realpath`). It prints the long form, the one Explorer shows. The launchers print
step 1's Claude Code path as Windows gave it to them (cmd has no simple way to expand a short name).

## What each file is

| File | What it does |
|---|---|
| `launcher/Assistant.cmd` | The one file the person gets. Six steps, each one plain line: Claude Code, Python, the kit, the plugin, the seat folder, open. Running it again is how they start each day. Step 1 uses a Claude Code that is already there (the native `%USERPROFILE%\.local\bin\claude.exe`, then npm's `%APPDATA%\npm\claude.cmd`, then `where claude`) and downloads one only when none is found. |
| `launcher/Assistant.ps1` | The same six steps and lines, for pasting into PowerShell when a downloaded `.cmd` is blocked. |
| `launcher/Assistant.command` | The Mac's launcher (0.1.10): the same six steps and lines in plain `sh`, installing nothing; remove is refused. LF only (the kit's `.gitattributes` keeps it so). |
| `scripts/seat_setup.py` | Steps 4 and 5: registers the kit folder as a local marketplace, installs or updates the plugin, makes or checks the seat folder, asks three optional questions on the first run, runs the self tests (once per kit version) and a dry loop check, makes one desktop shortcut (to `python.exe` with `<kit home>\start.py`, never a batch file), and the sign-in shortcut when asked (`signin on|off`). Also adopt mode (`adopt`, `adopt --check`, `adopt --undo`) for a folder the person already has. |
| `scripts/seat_remove.py` | Remove mode (`remove`, `remove --check`, `--delete-my-notes`), run through `seat_setup.py remove`: takes back a first install, never an adopted folder. |
| `scripts/start.py` | An ordinary start from the shortcut (0.1.8): the launcher's steps 1 to 6 when everything is installed, in Python. Finds Claude Code, checks for a newer kit, runs setup, opens the assistant. Never installs anything. |
| `scripts/start_stub.py` | Copied to `<kit home>\start.py`, the shortcut's fixed target: runs `scripts/start.py` of the kit in `kit.txt`. |
| `scripts/kit_place.py` | Step 3 since 0.1.4, run from inside the downloaded zip: puts the kit into `kits\<version>` and switches `kit.txt`, then removes older folders best effort. Never renames or deletes anything in use. |
| `scripts/gate_shim.py` | Copied to `<kit home>\send_gate.py`, the gate's fixed address: runs the gate of the kit in `kit.txt`, refuses (exit 2) when it cannot. |
| `scripts/send_gate.py` | The send gate. A PreToolUse hook on every MCP tool named with send, reply, forward, respond or RSVP. Inside a seat folder it denies (exit 2, plain reason); outside one it does nothing. Fails closed inside a seat. Since 0.1.1 it is wired in the seat's `.claude/settings.json` (by `seat_setup.py`), not in `hooks/hooks.json` (now empty): exec form with the absolute Python the launcher found, so it runs in a session started without the launcher, and `onFailure: "block"` (Claude Code 2.1.295 or later) so a vanished Python blocks the call. |
| `scripts/tick.py` | The loop: `check` (one loop per seat), `begin` (STOP, the search epoch, due promises, backup due, the daily brief), `end`, `sleep` (the background sleeper; refuses a second arm; also wakes at the daily brief's hour). |
| `scripts/wakes.py` | Promises for later: one dated row each, fired by the sleeper, closed with a line. |
| `scripts/brief.py` | The daily brief: `save` (the person's text, byte for byte), `set` (the hour and the compare days), `due`, `done <date>`, `answer switch` or `answer keep <N>`, `status`. State in `state/brief.json`. `tick.py begin` prints its `BRIEF DUE` line, and the sleeper wakes at the brief's hour. It sends nothing itself; after the switch it prints the one `slack_dm.py send` line. |
| `scripts/ledger.py` | One line per thread in `state/ledger.jsonl`. |
| `scripts/backup.py` | Zips the seat's own state into a folder the person picks (a Drive folder). |
| `scripts/slack_dm.py` | The assistant's own Slack bot: `send` (a DM to the pinned owner only), `status`, `fallback-line`, `setup-line`, and `set-token` (run by the person in a Command Prompt window, token at a hidden prompt), and `listen on`, `off` or `status` (off, and `on` is refused in this version, except for a 4-hour `--hand-test`). |
| `docs/SLACK_BOT.md`, `docs/slack-bot-manifest.yaml` | The person's six steps to make that bot, and the Slack app manifest they paste (two scopes: `chat:write`, `im:write`). |
| `scripts/read_thread.py`, `scripts/summarize_search.py` | Compact views of saved Gmail results. |
| `scripts/seat_common.py` | Finds the seat folder: `--seat`, else `CLAUDE_PROJECT_DIR`, else the current folder, walked up to the marker `.seat/seat.json`. |
| `skills/seat-start/SKILL.md` | The start skill: open items, Brain inbox through the person's own connector, STOP, start the loop, and the first-run walk through what only the person can do. |
| `skills/seat-start/loop.md` | What one tick does. Ships with the kit (no blanks to fill), so a kit update improves it. |
| `templates/` | Filled into the seat once: `CLAUDE.md` (names and leadership from the three questions), `senders.md` (one row for each leader named), and empty `open-items.md`, `corrections.md`, `decisions.md`. |
| `tests/` | Standard-library `unittest`; also runs under pytest. `test_privacy.py` fails on any private word in any kit file. `test_start.py` (0.1.8) covers start.py, the stub, the shortcuts (real ones in a made-up profile; `--startup` and `SEAT_STARTUP` name a temp Startup folder, as `--desktop` and `SEAT_DESKTOP` name a temp desktop) and the second-loop refusal. |
| `tools/make_kit.py` | Builds the zip the launcher downloads. |

## Where things live on the person's laptop

- Kit: `%LOCALAPPDATA%\seat-kit\` (the kit home), laid out since 0.1.4 as:
  - `kits\<version>\`: each kit version, unpacked into a folder of its own that did not exist a moment before,
    and never renamed or changed after. The one in use is registered as the local marketplace `seat-kit`.
  - `kit.txt`: one line, the name of the folder under `kits\` that is in use.
  - `send_gate.py`: the send gate's fixed address. A seat's settings name this file, never a file inside a kit
    version; it runs the send gate of the kit named in `kit.txt`, and refuses the tool (exit 2) when `kit.txt`
    is missing, unreadable or names a folder that is not there. A broken gate never lets a send through.
  - `market.txt`: the kit folder last registered with Claude Code. When the kit in use moves to a new version
    folder, the next start or adopt removes the registration and adds the new folder.
  - `current\`: the folder kit 0.1.3 and older used. 0.1.4 never touches it: a seat adopted with an older kit
    has its send gate there, and it keeps working. A normal start with no newer kit and no `kit.txt` runs it.
  - `python.txt` (the interpreter the launcher found), `last-seat.txt`, `selftest-last.txt` (the last self test
    output) and a copy of the launcher.
  - `adopted.txt` (since 0.1.5): each folder adopt put the kit onto, one a line, so remove leaves the send gate
    they use.
  - `start.py` (since 0.1.8): the file every shortcut of the kit's opens with Python. It runs the start of the kit
    named in `kit.txt`. Written by setup at each start.
- Seat: `%USERPROFILE%\Assistant\<assistant name>`: `.seat/seat.json` (the marker; names, backup folder, label
  ids, and since 0.1.8 `shortcut` (the desktop shortcut, or empty), `start_line` (the Command Prompt line that
  opens the assistant), `shortcut_fallback` (the line to use if the shortcut stops working, or empty) and
  `start_at_signin`), `state/` (`state/brief-instructions.txt`, `state/brief.json` and
  `state/briefs/` when the person uses the daily brief), `CLAUDE.md`, `.claude/settings.json` (the send gate hook,
  plus permission DENY rules for the known send tools as a second layer behind it, and deny rules for the bot's
  token file since 0.1.8; never an allow rule), and, only if the person set up a bot, `.seat/slack_bot.json` (the
  token, locked with Windows DPAPI; never in the backup; deleted by remove) and `.seat/.gitignore`.
- Claude config: the person's normal one, changed only through `claude plugin marketplace add|update|remove` and
  `claude plugin install|update`.

The code runs from the plugin folder, so a kit update never touches the person's files.

### What "in use" means, and why step 3 never renames

Windows refuses to rename or delete a folder while any program has its working folder inside it or a file in it
open (an Explorer-style folder watch does not count). A Command Prompt sitting in the folder, a Python left
running by an earlier self test (its working folder is inside the kit), an editor, or a security scanner
reading a file are all enough. Kit 0.1.3 and older renamed `current` to swap in a new kit, and unpacked with
`tar.exe`; a held folder, or a security product refusing `tar.exe`, made step 3 print a bare "Access is denied."
and fall back to the older kit.

Since 0.1.4 step 3 renames, overwrites and deletes nothing that may be in use, and uses no `tar.exe`:

1. The download goes to a new file name (`dl-<number>.zip`) each run.
2. Python runs the zip itself (`python -I <zip> --kit-home <kit home>`; `scripts/kit_place.py`), which unpacks it
   with Python's own zipfile into `kits\<version>` (or `<version>-2` and so on when that name is taken by
   something else), then switches `kit.txt`. A version already unpacked from the very same zip is used as it is.
   A refused step is tried again three times over three seconds, each unpack into a fresh folder.
3. Older version folders and the leftovers of 0.1.3 and older (`incoming`, `previous`, `kit.zip`) are removed
   afterward, best effort and silently; one that is in use stays until a later run, and that is never an error.
   Only Windows holds a folder that is in use, so on a Mac a replaced kit stays for a day before it is removed.
4. When it cannot finish, step 3 prints "not done" and then, each on a line of its own, what could not be done,
   what Windows (or curl) said, and the kit folder.

Each launcher names the oldest kit it runs for self test, adopt and remove (`KIT_NEED` in the `.cmd` and the
`.command`, `$KitNeed` in the `.ps1`: the kit's own version, the same in all three since 0.1.10; `make_kit.py` refuses a zip where they
differ). An ordinary start never checks it, so a 0.1.7 launcher runs kit 0.1.8 on its next start. Every mode prints
`Kit in use: <version> (<folder>)`, read from the kit it is about to run, before running it. Self test and adopt
run only a kit just put in place and at least that version; otherwise they stop with one line, naming the kit
already on the PC, exit code 1, and run nothing. A normal start with no newer kit uses the kit it has (being
offline must not stop the assistant) and says so; a `kit.txt` naming a folder that is not there stops it.

## Cutting a kit zip

1. Bump `version` in `.claude-plugin/plugin.json` and in this plugin's entry in the marketplace list, and the same version in `KIT_NEED` (launcher/Assistant.cmd and launcher/Assistant.command) and `$KitNeed` (launcher/Assistant.ps1). Every zip
   you hand out needs a new version, or an installed copy is not refreshed.
2. `python -I -m unittest discover -s tests -t .` from this folder.
3. `python -I tools/make_kit.py --out <folder>/seat-kit.zip --source <the https address it will be served from>`.
   It runs the whole test suite again first and writes nothing if any test fails.
   `--source` fills `KIT_SOURCE` in the launcher copies inside the zip (no hash: a zip cannot carry its own), and
   writes `Assistant.cmd`, `Assistant.ps1` and `Assistant.command` beside the zip with the address and the zip's
   sha256 (`KIT_SHA256`, `$KitSha256`); a Mac user gets the `Assistant.command`. The copies in this repo keep both placeholders. The build refuses to write a zip that fails the
   privacy scan, and never writes into the repo's `launcher` folder.
4. Put the zip at that address, unchanged, and send the person the `Assistant.cmd` written beside it (never the one
   from inside the zip: that one carries no hash, so it downloads nothing). A zip changed after the build no longer
   matches the hash, and no launcher runs it.
5. Every release gets its own address (a new file name or folder for each version), and the old zip stays where it
   is. Each seat's starts from the shortcut use the address and hash of the launcher it last ran, so a new zip put
   up at the old address would make every seat not yet given the new launcher print the mismatch line at every
   start. Each seat moves to the new release the next time its person runs the new `Assistant.cmd`.

## Testing on a PC that already has a real Claude config

Never run a `claude plugin` command without a scratch `CLAUDE_CONFIG_DIR`. In a scratch folder:

```
set CLAUDE_CONFIG_DIR=<scratch>\config
set SEAT_KIT_SOURCE=<scratch>\seat-kit.zip
set SEAT_KIT_HOME=<scratch>\kit-home
set SEAT_HOME=<scratch>\seats
set SEAT_DESKTOP=<scratch>\desktop
set SEAT_KIT_DRY_OPEN=1
set SEAT_ANSWERS=Pat^|Juniper^|Lee Park
Assistant.cmd
```

`SEAT_KIT_DRY_OPEN=1` prints the final `claude` command instead of opening a session (a real start needs a
person's sign-in). `SEAT_KIT_SIMULATE_MISSING=claude,python,winget` makes those checks report "missing" and print
the install command they would run, without running it.

## Where the code came from

The scripts are copies of a working assistant seat's own files (its `tools/` folder), with the absolute paths,
the phone link, the peer rails and the outbound message bus taken out, git commits removed from the loop, and the
clock changed from one fixed zone to the laptop's own. That seat still runs its own copies. Until it moves onto
this kit, a fix made in one place must be carried to the other by hand.

## Not in this version

Sending with an approval (the gate is deny-all), the phone surface, the memory server, Windows auto sign-in, the
open-items sidebar, a terminal color profile, reattaching to a backgrounded session, a Slack bot that anyone but
its owner can write to, and writing the daily brief to a board. (Starting at Windows sign-in came in 0.1.8.)

Calendar events are gated too, because an invitation is a send: an event made with guests is refused, and so is any
change, move or removal of an event (the gate cannot see who is already on it). An event with no guests, such as a
block on her own calendar, passes.

## The private name list

The privacy scan uses two lists. The generic one (paths from one PC, addresses, an internal host shape) is in
`tests/test_privacy.py` and ships with the kit. The other is a list of real names to keep out. It is not in any
repository, because a list of names to hide is itself those names. It lives only on the PC that cuts releases, as
`tests/private_words.txt` (one `label<TAB>regular expression` per line), which git ignores and `tools/make_kit.py`
never packs.

The cost is that the name scan runs only on that PC. So `make_kit.py` refuses a release build (one with `--source`)
when the list is missing, unless `--without-private-list` is given on purpose.
