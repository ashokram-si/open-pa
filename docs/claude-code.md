# Use Open PA from Claude Code

If you pay for Claude and use Claude Code, you can let Claude work in the apps on your computer through Open PA. You ask Claude. Claude asks Open PA. Open PA does it, keeps a receipt, and can undo it.

Open PA never sees your Claude login, and never starts Claude.

## Before you start

- Open PA is installed, and you have opened it once and finished its setup.
- Claude Code is installed, and you can start it with `claude`.

## Set it up on a Mac

1. Open the Terminal app.
2. Copy this line, paste it in, and press Return:

   ```bash
   claude mcp add --scope user openpa -- /Applications/OpenPA.app/Contents/Resources/brain/python/bin/python3 -I -B -m openpa.cli mcp
   ```

   If Open PA is not in your Applications folder, change the first part of the path.
3. Check it:

   ```bash
   claude mcp list
   ```

   You should see `openpa` in the list.

## Set it up on Windows

1. Open the folder where Open PA is installed, then `brain`, then `python`. Hold Shift, right-click `python.exe` and choose **Copy as path**.
2. Open PowerShell. Type the line below, but put the path you copied in place of `"PATH"`. Keep the quotes.

   ```powershell
   claude mcp add --scope user openpa -- "PATH" -I -B -m openpa.cli mcp
   ```
3. Check it with `claude mcp list`.

These lines change your own Claude Code settings, so you run them yourself. Open PA never does.

## Try it

1. Open the Open PA app and leave it open.
2. Start Claude Code and ask: *Use Open PA to tidy my Downloads folder by type.*
3. Open PA asks if this program may use it. Read the question, then **click** the yes button. A spoken yes is not enough here.
4. Open PA shows which files it would move. Say yes or no.
5. The receipt appears. To put everything back, say "undo everything" to Open PA, or ask Claude to undo it. If Claude asks, you get one more question first.

## What Claude can and can't do

| Claude can | Claude can't |
|---|---|
| See your screen, after your yes | See it before your yes |
| Ask for a task, or send single steps | Say yes for you |
| Read the receipts of its own work | See what you asked Open PA yourself |
| Ask to undo its own work | Undo anything without your yes, or turn undo off |
| Move files, after your click for each one | Open Open PA, a terminal or a code editor, or type into one |
| Stop its own work | Stop, see or undo your work, or that of another program |
| Get the list of buttons and fields on your screen, and name one by its number | Use a number from an older list: Open PA refuses it |
| Ask what the screen shows | Change the mode, the limits, the AI or any other setting |

Sending, paying, deleting and buttons Open PA doesn't know always ask you, as they do when you ask Open PA yourself. Restarting, locking or logging out is refused when only Claude asked for it.

An Open PA app that keeps no way back lets no other program in.

Your yes counts for the Claude Code you started, until you close it or Open PA restarts. If you say no, no program is asked about again until then.

## Where your screen goes

- **Pictures Claude asks for**, and the names of the buttons and fields in them, go to Anthropic, under your Claude plan.
- **Single steps**, such as tidying a folder, are written by Claude. They need no other AI.
- **Whole tasks** are planned by the AI you picked in Open PA, so pictures go to that one too. Its daily limits count.

The receipt names who got what.

## Good to know

- The name in the question is what the program calls itself. Open PA can't prove it. Say yes only if you just asked for it. Another program that uses the same name later is asked about again.
- Claude Code can also run commands of its own, outside Open PA. Those are not in the receipt and Open PA can't undo them. Claude Code has its own questions for that.
- If you also give Claude another tool that moves your mouse, that tool could click Open PA's questions. Don't use both at once.

## If it doesn't work

| You see | Do this |
|---|---|
| "Open PA isn't running" | Open the app. If you set another port in its settings, add `--env OPENPA_PORT=` and that number right after `mcp add`. |
| "asking the user whether this program may use it" | Look at Open PA's question on the screen and answer it, then ask Claude again. |
| "The user did not allow other programs" | You said no earlier. Quit Open PA and open it again to be asked again. |
| "busy" | Open PA is doing something else. Wait, or press Stop. |
| "another program never opens a terminal or types into one" | That is on purpose. Claude has to open the app it wants to use first, and it can't be a terminal. |
| `Failed to connect` in `claude mcp list` | The path is wrong. Remove it with the line below, then add it again. |

## Take it away again

```bash
claude mcp remove --scope user openpa
```
