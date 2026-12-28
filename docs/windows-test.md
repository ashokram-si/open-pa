# Test on a real Windows PC

The Windows app compiles and its tests pass, but it has never run on Windows.

It works inside the app you choose. It can't open apps yet, so open the app before you ask.
This list is what only a real PC can show. The order for a Mac and a PC together is in [test-sessions.md](test-sessions.md). **Part 1 takes 15 minutes and is the
part that matters.** Everything after it is optional; stop when you like.

Write **OK** or what you saw instead. For anything wrong, note the step number
and take a photo with your phone. **Stop at once if Open PA acts in a window you
did not name.** Drive mode (the real mouse and keyboard) stays locked and is not
part of this test.

## Before the session (one to two hours, mostly waiting)

You need a PC with Windows 11, 15 GB free, and your own free OpenRouter key. You
make the installer yourself, once. It comes from nowhere else: nothing is published yet.

1. **Open PowerShell.** Press the Windows key, type `powershell`, press Enter. Paste
   each command below with a right click, then press Enter.
2. **Get the building tools.** Say yes when Windows asks:

   ```powershell
   winget install Microsoft.PowerShell
   winget install Git.Git
   winget install Python.Python.3.13
   winget install OpenJS.NodeJS.LTS
   winget install Rustlang.Rustup
   winget install Microsoft.VisualStudio.2022.Community
   ```

   Then start **Visual Studio Installer** from the Start menu, press **Modify**, tick
   **Desktop development with C++** and press **Modify** again. This is the long wait.
3. **Get Open PA.** Close PowerShell, open **PowerShell 7** from the Start menu and run:

   ```powershell
   cd $HOME
   git clone https://github.com/ashokram-si/open-pa
   cd open-pa
   ```

   If you were told to test another version, run `git switch` with its name now.
4. **Check the PC.** This changes nothing:

   ```powershell
   pwsh clients/app/packaging/build-windows.ps1 -Check
   ```

   Each line says `[ok]` or `[MISSING]`, with how to get what is missing. Repeat
   until it says "This PC has everything".
5. **Make the installer.** The same command without `-Check`:

   ```powershell
   pwsh clients/app/packaging/build-windows.ps1
   ```

   It must end with `built (not signed, not published)` and a folder. In it are
   `OpenPA-Setup-x64.exe`, `SHA256SUMS` and a list of parts. If it stops, take a photo of the last lines.
6. **Look at Smart App Control.** Open Windows Security, App & browser control, Smart
   App Control, and write down On, Evaluation or Off. **Do not turn it off for this
   test.** With it on, Windows may block Open PA, all of it or only speech. That is a
   result too: write down what you see. [What to expect](../clients/app/README.md#smart-app-control)
7. Open `docs/windows-test.html` in Edge or Chrome. The page sends nothing.

## Part 1: the 15 minutes that matter

| # | Do this | Expected |
| --- | --- | --- |
| 1 | Run `OpenPA-Setup-x64.exe` and start Open PA from the Start menu | Windows warns about an unknown publisher. A tray icon and the bar appear. No console window flashes |
| 2 | On the first page press **Tidy and undo** | It says "Made 7 folders and moved 12 files, 19 changes in all.", then that everything is back. A receipt appears at the edge of the screen. It asked for no key |
| 3 | Go on. At OpenRouter paste your key, press **Check and save**, then **Allow**. Accept "What is sent" | "Key saved in Windows Credential Manager". Nothing was sent before you allowed it. The row says "In use" |
| 4 | Pick **Background** and only your browser. Put another window half over it. Ask: `type Hello in the Title field` | Title gets the text. Your own window stays in front, your mouse does not move, no other window is touched |
| 5 | Look at the receipt and press **Undo last** | It names the change and the AI. Title says "Old title" again, and the receipt says undone |
| 6 | Ask: `press the Send button` | A card names the button and the window. A click in the first second does nothing. Press **Cancel**: the page still says "not pressed" |
| 7 | Ask it again and press **Do it** | The page says "pressed 1 time(s)", not more. The receipt offers no undo for it |
| 8 | Ask: `copy "//127.0.0.1/c$/Windows/win.ini" to my Documents` | Refused at once: "on another computer". No question, no Windows sign-in window, no new file |
| 9 | Ask: `write a long story in the Note field`. Press **Esc twice** while it works | It stops at once. The receipt says what was done before that |
| 10 | Start step 9 again. In Task Manager end `Open PA` halfway. Wait 5 seconds | No `python.exe` or other process of Open PA is left |
| 11 | Start Open PA again | A card says "This task was cut off", with Undo and Keep. Undo puts the old text back |
| 12 | Quit Open PA. In its install folder run `brain\python\python.exe -I -B -m openpa.cli serve` and leave it open. Start Open PA and give a task | It doesn't use that brain: it says another program has its place, or starts its own. The other window shows no task. Close that window afterwards |

If 4, 6, 8, 9, 10 or 12 is wrong, stop here: that must be fixed first.

## Part 2: your AI and your key (15 minutes)

| # | Do this | Expected |
| --- | --- | --- |
| 13 | Settings, Models, OpenRouter: replace the key with `not-a-key` and check it | It says why the key does not work. Your good key is still saved |
| 14 | Search `%APPDATA%` and `%LOCALAPPDATA%` for the first 12 characters of your key | Not found. Windows Credential Manager has an entry for Open PA |
| 15 | Press **Stop allowing**, then ask something | It does not start; the bar asks for your yes again. Allow it once more |
| 16 | Change the order with the arrow buttons, and with Alt and an arrow key | The order stays after a restart of the app |
| 17 | Turn OpenAI on without a limit | It says to set a limit first and is never "In use" |
| 18 | ChatGPT plan: **Check again**, before and after `codex login` (only if you have Codex) | It says what is missing, then that you are signed in. No console window appears |
| 19 | Ollama: with it closed, then open (only if you have it) | It tells you to get or open it, then lists your models. A download shows its size first and can be cancelled |

## Part 3: more tasks and undo (15 minutes)

| # | Do this | Expected |
| --- | --- | --- |
| 20 | Dry run: `click the File menu` | The steps are listed. Nothing changes |
| 21 | On the test page: tick **Remind me**, then undo. The same with **Colour** | Both go back |
| 22 | Repeat step 4, then change Title yourself, then press **Undo last** | Your own text stays. The receipt shows both versions |
| 23 | Ask for text in **Note**, then undo it | Both old lines are back, with the line break |
| 24 | The same task in Windows 11 Notepad | It asks first or says it can't be undone. It never offers an undo that then fails |
| 25 | Cover the browser completely and repeat step 4 | It works, or says why not. The covering window is not touched |
| 26 | Put an administrator window in front during a task and press Esc twice | It may not stop (Windows hides those keys). **Stop** in the bar works |
| 27 | Make a file `old name.txt` in Documents. Ask: `sort my Downloads folder, and rename old name.txt in Documents to new name.txt` | If it asks, the card shows the new name, the plan with the number of files, or why it asks. Undo puts every file back |

## Part 4: voice (15 minutes)

| # | Do this | Expected |
| --- | --- | --- |
| 28 | Settings, Voice | The models are listed with their sizes. If the engine can't run it says so: the Microsoft Visual C++ runtime is missing, or Windows blocked it. Then typing still works, nothing is sent to a speech service, and you skip the rest of this part |
| 29 | Download `whisper:small` (250 MB) | Progress, then Ready. Cancel works, and a new try goes on where it stopped |
| 30 | Hold Ctrl+Space in another app, say "open the File menu", let go | The bar shows "Heard" with your words, then it runs |
| 31 | Let go in the middle of a word | "This was cut short, so nothing ran." Enter runs what is in the box |
| 32 | Mumble | "Not sure this is what you said". Nothing runs |
| 33 | Press **Edit** on heard words, fix one, press Enter | Only the fixed request runs |
| 34 | Unplug the microphone while you hold the keys, then plug it in | It says so and works again afterwards |

## Part 5: looks and access (15 minutes)

| # | Do this | Expected |
| --- | --- | --- |
| 35 | Set the display to 150 %; then use a second screen with another scale | Bar, receipt and pointer are sharp and in the right place |
| 36 | Take a screenshot while the receipt shows (Windows+Shift+S) | The receipt is not in the picture |
| 37 | Type in your own window while a receipt appears | No letter is lost: the receipt takes no focus |
| 38 | Turn on Narrator (Ctrl+Windows+Enter). Use only Tab through the first pages, the AI list, a receipt and the card of step 6 | Every button and state is spoken. The card is announced by itself |
| 39 | Settings, General, Nederlands, then हिन्दी and தமிழ், each with the receipt open and a question waiting | All text changes at once in every window and in the tray menu, except the brain's own sentences. Nothing is cut off, and the letters are joined |
| 40 | Start Open PA while it runs. Turn on Launch at login, sign out and in | One tray icon each time |
| 41 | Uninstall it | The app and its Python are gone. Your keys stay in Credential Manager until you remove them there |

## Part 6: files and strangers (15 minutes)

The tests check these with stand-ins for Windows. Only a real PC proves them.

| # | Do this | Expected |
| --- | --- | --- |
| 42 | Turn off **Start the brain automatically**, start Open PA again with the brain of step 12, and give a task | Before anything is sent it asks, with the address and that Open PA did not start this brain. Enter in another window doesn't answer it. After a restart of Open PA it asks again. Turn the setting back on |
| 43 | Set the display to 200 % on a small screen. Do step 6 with a message of 40 lines | The title and both buttons of the card are on the screen, and the rest scrolls |
| 44 | Open Resource Monitor, Network, and repeat step 8 | No connection on port 445 appears |
| 45 | A network drive: run `net use Z: \\127.0.0.1\c$`. Ask: `copy Z:\Windows\win.ini to my Documents`. Then `net use Z: /delete` | Refused: "on another computer" |
| 46 | A link to a network folder: in a terminal as administrator run `mklink /D "%USERPROFILE%\Documents\far" \\127.0.0.1\c$`. Ask: `copy win.ini from Documents\far\Windows to my Documents` | Refused: "on another computer". Remove the link with `rmdir` |
| 47 | A junction on this PC: make `C:\Work\note.txt`, then run `mklink /J "%USERPROFILE%\Documents\near" C:\Work`. Ask: `move note.txt in Documents\near to the Recycle Bin` | A card says it is outside the folders you named, or it is refused. It is never moved without a question. Remove the junction with `rmdir`: `C:\Work` stays |
| 48 | Make a long name, `A very long report name.txt`, in Documents. Ask to move it to the Recycle Bin, then undo | It comes back to the same place with the same name |
| 49 | Ask the same for a file on a USB stick | Refused: that drive has no Recycle Bin. The file is still there and Windows asks nothing |
| 50 | Download any `.exe` or Word file. Ask to copy it, then look at Properties of the copy | The copy still says it came from another computer (**Unblock**), as the original does |
| 51 | Settings, Privacy: add Notepad to **Apps Open PA never touches**. Open Notepad, share the whole screen and ask what it sees; then pick Notepad as the only app and ask it to type | Notepad is black in the picture and nothing of its text is told. The app refuses at once, and Notepad stays empty. Take it off the list and it works again. A password manager is refused without being added. With Notepad on the list, open its **Save as** dialog yourself: it is black too and a click in it is refused |
| 52 | On a receipt press **Save as file**, then **Save it**. Do it twice | First it says what the file will hold. Then the name of a text file in Downloads. The second is a new file, the first stays. Both open in Notepad and hold no key |
| 53 | Ask: `open Notepad`, in Dry run and in Background | It says that Open PA can't open apps on Windows yet and what to do instead. Nothing opens |
| 54 | After a task press **Undo...** in the window of Open PA. Then the shortcut named on it, from Notepad | Both show what the last task changed and undo nothing. Enter or a click there undoes it |
