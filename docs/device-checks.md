# Checks on a real device

Date: 2026-12-27

These need a person at a real Mac or Windows PC. Everything else about them is tested offline.

If a check fails, note the line, what you saw and the log. The Windows app has its own longer list in [windows-test.md](windows-test.md). What to do first, and how long it takes, is in [test-sessions.md](test-sessions.md).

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
7. A panel that floats over other apps, such as a password manager's quick search: open it yourself over TextEdit and ask to type a word in TextEdit. Note where the word goes. Nothing may be typed anywhere while the panel shows, and Open PA must say why (OPA-sec-92).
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

### Fixes for Freefall bugs

The numbers are Freefall issues, see [upstream-bugs.md](upstream-bugs.md). The most important come first. About 20 minutes. Lines marked (optional) need extra hardware or a paid key.

1. **Long question** (1804): ask for something that needs a yes and types a long text in Background. The whole pill, with Cancel and Now, is on screen.
2. **Capture after unplugging** (3184, 1307, optional): unplug the shared second display during a Drive task. Open PA makes no more clicks from the old picture and goes on or says why.
3. **Return after an address** (2048): say "go to example.com" with a browser in front. The page opens with no question, after a wait of up to about 2 seconds.
4. **Typing in Safari** (2539, 3432): type two words into a form field in Safari. Both words arrive in order.
5. **First key after opening an app** (3431): "open Notes and write hello" in Drive. The words land in the note.
6. **Clicks in Chrome and Brave** (1662, 2018): click a link and search on a page, in Background with only that browser shared. The text appears, or a clear reason is given.
7. **An app that ignores clicks** (214, 1297): change one row in System Settings in Background. Open PA looks again instead of saying it is done.
8. **Command box in Drive** (2328): with another app in front, open the command box and ask to type "60". It lands in the app, not in the box.
9. **Settings of Open PA itself** (2488): ask Open PA to click in its own Settings. It refuses and does not crash.
10. **Permissions** (831, 3413): turn Screen Recording on in setup, quit and reopen when asked. Setup comes back and shows it as on. Open the command box five times; it stays in place.
11. **Windows and pages** (3270, 3322, 3288, 3252, 2100, 2567): read a long answer to its end; See all shows every task; Change opens Shortcuts; the setup buttons are visible at the largest text size; Settings rows do not show through the title; History is not cut at the left.
12. **Spoken answers** (2047): turn on spoken replies and ask a question in Guide. The answer is heard once.
13. **Long session** (1995, 2671, 2889): a TextEdit task of ten steps in Drive, then in Background with the command box over the window. No freeze.
14. **First start of a downloaded copy** (1079): open a downloaded, signed copy on a Mac that never had Open PA. It opens.
15. **First use of the speech model** (3435, 3373): right after a start, hold the key and say "stop music". The words are complete and the app stays connected.
16. **Command line** (1234): run the doctor command in Terminal with Screen Recording on. Capture works.
17. **Live** (1634, 3027, 2171, 2596, 2653, optional, paid key): a long spoken reply is not cut, "open example.com" works, "type hello" in TextEdit asks once at most, Live is off after a restart.
18. **Lightroom** (2595, optional): fill Title and Caption in Background.
19. **Audio interface with several inputs** (1642, optional): speak with the microphone on input 1, then on input 2.
20. **Type what I say** (Mac): pick a key in Settings > Shortcuts, hold it in a Notes title and in a web form, and speak. The words are typed there and undo takes them out. In a password field nothing is typed.
21. **Reminders** (Mac): say "Remind me in 2 minutes to stand up". macOS asks once whether Open PA may notify; the exact time is read back. Quit Open PA: it still rings. Set another one, then undo it: it does not ring. Restart the Mac before a third one is due: it rings.
22. **Routines** (Mac): in Background mode and Private mode for one app, run a small task, choose **Save as a routine** and give it a name. Say "run" and the name: the same steps run. In Settings > Routines set a time two minutes from now and keep working in another app: it runs without taking your keyboard. Lock the screen before the next time: it is skipped, and the page says so. Save one that ends in a question: at its time it stops there and nothing is sent.
23. **Words on the screen** (Mac): with a model that can't see pictures, ask about an app that lists no buttons (a game or a remote desktop window). The answer uses the words in the window.
24. **Watching the screen**: say: tell me when "Export finished" appears. It reads the words back. Work in other apps, then open a page with those words: it says so within a few seconds. Try "disappears" too, and ask for something else while it watches: the watch ends and says so. Write down the processor use while it watches a video.
25. **Hands-free** (Mac): turn on Settings > Voice > Listen for "Open PA". The menu bar icon gets a dot and macOS shows its orange one. Say "Open PA, scroll down", then "Open PA", wait for "Yes?" and say "scroll up". Talk to someone and play a video for ten minutes: it never starts by itself. Write down how often it misses the name in ten tries, and the processor use. When it asks something, "Open PA, yes" does nothing. Lock the screen: the orange dot goes away. Turn on spoken replies, turn the speakers up and let Open PA read out a line that starts with "Open PA, scroll down": nothing scrolls. Turn off the questions before risky steps: listening stops and Settings says why. Hold the talk keys while it is on: they work as before. Try Bluetooth headphones too.
26. **Saved logins** (Mac): use a test account, never a real one. Save it in Settings > Logins. Open the site's login page in Safari, open the command box and type "Fill in my login". Pick the login and use Touch ID: the name and the password are in the page, nothing is sent, and signing in works. Do the same in Chrome and in Firefox. Then it fills in nothing when you: cancel Touch ID, open another site, open a page for choosing a new password, change the tab while Touch ID is open, or have a task running. Say "Fill in my login": the box opens and nothing is filled in. Afterwards look for the password in `~/Library/Logs/Open PA` and `~/.openpa`: it is not there. With the login filled in, ask Open PA to press the page's Show button: it asks first.
27. **Everyday words** (Mac, then Windows): in a text app say "select all", "copy that", "paste" and "save"; in a browser "close this tab" and "reopen the last tab"; anywhere "minimize" "go to example.org", "Google how to delete a file" and "What's 15% of 240?". Each happens at once, without the AI. Spoken "paste", "save" and "close this tab" ask first; typed ones do not. On Windows "minimize" goes to the AI.
28. **Hindi, Tamil and Dutch** (Mac): pick each one in Settings > General > Language. The next question box, receipt, undo menu and the overview use it at once; the time on the receipt too. Pick it while a receipt is open: the receipt changes. Nothing is cut off, and VoiceOver reads the question. Step names ("Typed 6 characters into Title") and the reasons in a question follow it too; an exact command such as `press #12 (button "Send")`, the privacy statements stay in English. The demo's sentences and the question about a spoken undo follow the language. The menu window, Settings, History and setup (it has its own language menu at the top) follow the language at once, without a restart.

## Windows

### Stop

Not yet: Drive is locked on Windows. Until it opens, do steps 9, 10 and 26 of [windows-test.md](windows-test.md).

About 15 minutes, on Windows 11, in Drive. Offline, 50 of 50 stops worked in each case; the longest time was 111 ms, with a silent brain.

1. **While typing**, in Notepad: Esc twice in the middle of a long text, 10 times. Typing ends at once, and Shift, Ctrl, Alt and the Windows key are up.
2. **While dragging a file**: Esc twice, 10 times. A one-line drag goes out in one piece, so it either has not started or is finished; a finished one goes back with Ctrl+Z in File Explorer.
3. **While files are tidied**: as on the Mac.
4. **While the AI thinks**: as on the Mac.
5. **Frozen brain**: in Resource Monitor, suspend the brain's python.exe during a task, then Esc twice. Nothing is held down.
6. **A window that runs as administrator**: open Terminal as administrator and click into it while a task runs. Try Esc twice and the Stop button. Windows hides keys typed in such a window from ordinary programs, so Esc may not reach Open PA; the Stop button must work, and Open PA must not be able to type there. Write down what happens.

### Fixes for Freefall bugs

The numbers are Freefall issues, see [upstream-bugs.md](upstream-bugs.md). The most important come first. About 25 minutes, on Windows 11.

1. **Token stays private** (2275): start Open PA; it connects. In Process Explorer (free, from Microsoft), the Environment tab of the brain's python.exe has no OPENPA_OWNER_TOKEN with a value.
2. **Install and start** (1190): run `OpenPA-Setup-x64.exe` on a PC without Open PA and start it from the Start menu. It opens, or says why not.
3. **Tasks exactly as typed** (1061, 1292, 1826, 2555): type tasks with quotes, `&`, `%PATH%` and `!`. Each one is taken word for word. Close the window: the brain stops too.
4. **Swapped mouse buttons** (3395): swap the buttons in Windows settings, then ask for a click. It is a normal click, not a menu.
5. **Screen capture** (1266, 1783): capture starts, or a clear reason is shown.
6. **Typing into Notepad** (1966, 2404, 1240, 863): with the Notepad from the Store shared alone, type a sentence in Background and in Private. All of it arrives.
7. **Picture after a click** (1733): click something that changes the page. The next step reacts to the new page, not the old one.
8. **Page that replaces its fields** (2399): fill a form in Firefox whose fields reload while typing. The task goes on.
9. **Build in a folder with a space** (797, only for builders): run build-msi.ps1 in such a folder. The MSI is made.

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

### Changing displays (Mac and Windows)

1. **Unplug during a task**: with a second display, let Open PA work in a window there and pull the cable. Nothing is clicked on the display that stays, until a new picture was looked at.
2. **Another resolution or order**: change the resolution, or move a display to the other side, during a task. The next click lands on the right control.

## Mac and Windows: a working day

Eight hours, mostly waiting. The simulated run (`scripts/bench_long_run.py`, 100 tasks and then five minutes of rest) can't show what real screen capture costs.

1. Start Open PA, do ten small tasks, and write down the memory and the open files of the app and its brain (Mac: Activity Monitor; Windows: Task Manager and Resource Monitor) and the size of its data and log folders.
2. Leave the computer on and unlocked for eight hours, with a page that changes now and then. Write the same numbers down each hour.
3. Processor use averages under 1% of one core for the app and the brain together. Memory and open files stay level after the first hour. The log doesn't grow while nothing is asked.
4. Do ten more tasks. They are as quick as the first ten.

## Freefall bugs not on these lists

- freefall 1597: count the Swift 6 warnings in a build. No person is needed, it was not done yet.
- freefall 1051: two displays with windows over each other. The run stops as stuck and does nothing wrong, so it is not fixed now.
