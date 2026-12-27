# Checks on a real device

Date: 2026-12-27

These need a person at a real Mac or Windows PC. Everything else about them is tested offline.

If a check fails, note the line, what you saw and the log. The Windows app has its own longer list in [windows-test.md](windows-test.md).

## Mac

### Installing the app

About 10 minutes, on a Mac account that never had Open PA.

1. **First open**: download `OpenPA.dmg` with a browser and follow [install-mac.md](install-mac.md) word for word. Every message and button is there under that name, and Open PA opens at the end. Note the macOS version and any difference.
2. **Works on its own**: without Python or any developer tool on that account, ask for one harmless thing. The brain starts and answers.

### Apps Open PA never touches

About 5 minutes. In Settings, Privacy, add Notes to the list and open a note.

1. Share the whole screen and ask: `type hello in Notes`. It refuses and says the app is on your list. The note stays empty. Do it in Background and in Drive.
2. Ask: `open Notes`. It refuses.
3. Ask what it sees. It doesn't describe the note, and Notes is black in the picture (with **Let the model see Open PA** off or on).
4. Put Notes in front and ask for a click in its menu bar. It refuses.
5. Do steps 1 and 3 with Keychain Access, which was never added. The same happens.
6. With Notes on the list and in front, open its **File > Export as PDF...** dialog yourself. Ask what the dialog says and ask for a click on **Cancel**. The dialog is black in the picture and the click is refused. The same dialog of an app that is not on the list works. Do it once with your Mac set to another language.
7. A panel that floats over other apps, such as a password manager's quick search: open it yourself over TextEdit and ask to type a word in TextEdit. Note where the word goes. It must not be the panel (OPA-sec-92, not covered yet).
8. Take Notes off the list. Step 1 works again.

### Saving a receipt

On a receipt press **Save as file...**. The panel says what the file will hold. Save it, and open it: it says what the card says. Press Cancel once: no file is made.

### A new version

Only after the first release. Turn on **Tell me when there is a new version** in Settings, Startup, in an older version.

1. Within a minute the menu shows one line with a link. The link opens that release on GitHub in your browser. Nothing is downloaded.
2. Press **Later**, quit and open it again. The line stays away.
3. Without the setting, a network monitor shows no connection to GitHub all day.

### Permissions after an update

About 15 minutes. You need two versions of the app, built with `make dmg`, the second one after any small change.

1. Install the first version. Allow Screen & System Audio Recording, Accessibility and Microphone, and save a test key in Settings.
2. Run `codesign -d -r- "/Applications/OpenPA.app"` and keep the line with `designated`.
3. Quit Open PA. Put the second version in its place and open it. Run the command again.
4. For each of the three permissions, write down: is the switch on in System Settings, does Open PA say it has access, and does it really work (a picture of the screen, a click, a spoken word)?
5. Does macOS ask for the login password before Open PA reads the saved key?
6. If a switch is on and Open PA has no access: remove Open PA from that list with the minus button, open it and allow it again. Does that fix it?
7. Do steps 1 to 5 again with two builds from `make app`, which signs with a certificate made on this Mac. Do the permissions stay?

**What is known.** macOS stores a permission together with a rule about who signed the app, and checks each new version against it. Apple [explains this](https://developer.apple.com/documentation/technotes/tn3127-inside-code-signing-requirements) with the microphone as its example, and says the rule of an app signed without a certificate fits that one version only. Our own build shows it: its rule is one fixed `cdhash`. So such a version should be asked again after every update.

**What is not proven.** Apple does not describe the exact behaviour for Screen Recording, Accessibility and the Keychain, or whether an old switch stays visible as on. Nobody has tried it with Open PA on macOS 27. An Apple certificate should keep the permissions, because its rule names the developer and not the version; that is not tried either.

### Stop

About 15 minutes, in Drive, with nothing important open. Offline, 50 of 50 stops worked in each case; the longest time to the last input was 59 ms.

1. **While typing**: ask for a long text in TextEdit and press Esc twice in the middle, 10 times. Typing ends at once. Then type yourself: no key is stuck, small letters stay small.
2. **While dragging a file**: ask to drag a file from one Finder window to another and press Esc twice while it moves, 10 times. The file stays where it was.
3. **While files are tidied**: tidy a folder of copies with 200 files and press Stop, 5 times. It ends after the file it is at, and undo puts everything back.
4. **While the AI thinks**: press Stop right after asking, 10 times. Nothing happens afterwards.
5. **Frozen brain**: in Terminal, `pkill -STOP -f "openpa.cli serve"` while a task runs, then press Esc twice. Nothing is held down. `pkill -CONT -f "openpa.cli serve"` wakes it again.
6. **With your own hands**: move the mouse during a drag. Open PA lets go and pauses.

## Windows

### Stop

About 15 minutes, on Windows 11, in Drive. Offline, 50 of 50 stops worked in each case; the longest time was 111 ms, with a silent brain.

1. **While typing**, in Notepad: Esc twice in the middle of a long text, 10 times. Typing ends at once, and Shift, Ctrl, Alt and the Windows key are up.
2. **While dragging a file**: Esc twice, 10 times. A one-line drag goes out in one piece, so it either has not started or is finished; a finished one goes back with Ctrl+Z in File Explorer.
3. **While files are tidied**: as on the Mac.
4. **While the AI thinks**: as on the Mac.
5. **Frozen brain**: in Resource Monitor, suspend the brain's python.exe during a task, then Esc twice. Nothing is held down.
6. **A window that runs as administrator**: open Terminal as administrator and click into it while a task runs. Try Esc twice and the Stop button. Windows hides keys typed in such a window from ordinary programs, so Esc may not reach Open PA; the Stop button must work, and Open PA must not be able to type there. Write down what happens.

## Mac and Windows: button lists and the locked screen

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
