# Your assistant's own Slack bot (optional, about five minutes)

Your assistant is not allowed to post in Slack as you, so its notes stay in its own window. With its own bot, your
assistant also sends them to you as a direct message, and Slack notifies you. The kit's script only ever messages
you. The token itself could message anyone in your workspace, so it is a secret. The bot cannot read your Slack, and
it does not answer if you write to it, unless this was turned on for you (the last part of this page).

1. Open api.slack.com/apps and click Create New App. Slack renames the choices on that screen from time to time, so
   pick any choice that ends at a box where you paste an app manifest. Pick your workspace when it asks, then
   choose the YAML tab. Ask your assistant to "show the bot manifest", change
   "My Assistant" in it to your assistant's name, paste it into that box, then Create. If "Request to Install"
   appears at any point, stop there and read step 2.
2. Click Install to Workspace, then Allow. If the button says "Request to Install" instead, your workspace lets
   only an admin approve new apps. Clicking it sends the request to your Slack admins. Tell the person who set up
   your assistant, and wait for the approval before you go on. Nothing breaks while you wait: your assistant keeps
   working in its window as before.
3. Open OAuth & Permissions and copy the Bot User OAuth Token (it starts with xoxb-).
4. Say "set up my bot" to your assistant, in its window, however you start it (the desktop shortcut, or your own
   launcher if your folder was adopted). It gives you one line: open a Command Prompt (Windows key, type cmd,
   Enter), paste the line with Shift+Insert (hold Shift and press Insert; on some laptops the key reads Ins), press
   Enter, then paste the token the same way, with Shift+Insert, when it asks. Right-click and Ctrl+V may not paste
   at that prompt. The token stays hidden, so you see nothing while you paste; press Enter after Shift+Insert.
   Then the bot sends you one message in Slack: "Your assistant's bot is set up. Notes from your assistant arrive
   here." Check Slack now. If it arrived, type yes in the window and press Enter: only then is the bot saved. If it
   did not arrive, just press Enter: nothing is saved, and you say "set up my bot" again. If Slack would not take
   that message, nothing is saved, and the window says what Slack said.
5. Never paste the token into the chat with your assistant. If you do by mistake, open OAuth & Permissions, click
   Revoke Tokens, install the app again, and use the new token in the Command Prompt window only.
6. The bot only notifies you by direct message. You cannot message the bot and get an answer, unless this was turned
   on for you (the last part of this page): talk to your assistant in its own window.

Where the token is kept: in one file in your assistant's folder, `.seat\slack_bot.json`, locked by Windows so it
only opens for your Windows user on this PC. Who the bot may message (you) is locked in with it. Your assistant is told never to open it, and its settings refuse the
usual ways to read it: one layer of protection, not a wall. It defends against ordinary reads, copies and searches,
not against your own session acting on purpose, so keep the token out of the chat. Removing the assistant deletes that file, and so does undoing adopt. To stop the bot for good, delete the
app at api.slack.com/apps.

## Writing to your assistant through its bot (off)

The kit can also let your assistant read what you write to its bot, and act on it while its window is open. This is
off, and your assistant does not offer it. In this version it cannot be turned on yet, except for a test of 4 hours by
the people who make the kit. Later it starts only when the person who set up your assistant asks you to turn
it on, and gives you the steps. Until then the bot cannot read anything. When it is on, only what you typed yourself
counts, and never a message from anybody else or from an app. Such a message cannot send mail, change settings or
approve anything: that stays in your assistant's window. Setting up your bot again turns it off. It is on
only in the folder where you turned it on: a copy of that folder, or the folder after a move, is off. To end it at any
time, say "stop listening to my messages".

Write a new message, not a reply in a thread, and do not edit it. If no "On it" comes within a minute while the window
is open, send it again. After your assistant's folder was put back from a backup, it may act once more on a message
from the last 24 hours.
