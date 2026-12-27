# Checks on a real device

These need a person at a real Mac or Windows PC. Everything else about these points is tested offline. If a check fails, note the line, what you saw and the log.

## Button lists and the locked screen

About 20 minutes. Use a test page or note without private text. The Activity window (Mac) or the task's lines (Windows) show what Open PA read.

### What Open PA reads from the app in front (Mac, screen sharing on)

1. **Safari and Chrome**: open a long page in each and ask "what can I press here?". The answer names only what you see, nothing from below the fold or from another tab.
2. **Mail**: open a message with a second Mail window behind it. Nothing from the window behind is named.
3. **A full-screen app**: put Safari in full screen and ask again. It names what you see, and nothing from the other Space.
4. **An open menu**: open the File menu of TextEdit and ask "press Duplicate". The menu item is found; text under the menu is not named.
5. **A cover** (OPA-sec-83): with a full-screen break timer or privacy cover on top, ask what is on the screen. Nothing under the cover is named. With a see-through overlay tool instead, buttons are still found.

### Locking and switching user (Mac and Windows)

Do each once with the lock (Control-Command-Q, or Windows key-L) and once by switching to another user account.

1. **During a task**: ask for something with several steps and lock halfway. After a minute unlock. Nothing went on meanwhile, the task says "Paused", and it goes on only after Continue, with a new look at the screen first.
2. **While it types a long text** (Mac Drive): lock halfway. No letter lands in the password field of the lock screen.
3. **While it asks a question**: lock, wait, unlock and press Continue. The question comes again; nothing was done without your answer.
4. **Stop**: after unlocking press Stop instead. The task ends, the receipt lists what was done, and Undo works.
5. **A list of tasks**: ask for two things and lock during the first. The second does not start before Continue.
6. **During Live** (Mac): lock while Live is on. The microphone light goes off, and Live is still off after unlocking.
7. **Command line**: lock during a task of `openpa-client`. It stops.
8. **Quitting an app by undo** (Mac): let Open PA open TextEdit, then undo. TextEdit quits, and macOS shows no question about controlling other apps.
