# Test on a real Windows PC

The Windows app compiles and its tests pass, but it has never run on Windows.
This list is what only a real PC can show. One session takes about 90 minutes.

**You need:** Windows 11 (Windows 10 too, if you have it), a microphone, and
your own free OpenRouter key. For steps 27 and 28 also Codex and Ollama, if you use them.

**How:** do the steps in order. Write **OK** or what you saw instead. For anything
wrong, note the step number and take a photo with your phone. Stop at once if
the app acts in a window you did not name.

## A. Build and install (20 min)

| # | Do this | Expected |
| --- | --- | --- |
| 1 | In PowerShell 7, in the repository: `pwsh clients/app/packaging/build-windows.ps1 -HostPython python` | It ends with `built (not published)` and a folder with an `.msi`, an `.exe` and `SHA256SUMS` |
| 2 | Run the `.exe` installer | Windows warns that the publisher is unknown (it is not signed). It installs without errors |
| 3 | Start Open PA from the Start menu | A tray icon and the ask bar. No console window flashes |
| 4 | Start it a second time | No second icon. The first one's bar comes to the front |
| 5 | In Task Manager, end `Open PA` while it runs. Wait 5 seconds | No `python.exe` of Open PA is left. Start it again: it works |

## B. First run and your AI (15 min)

| # | Do this | Expected |
| --- | --- | --- |
| 6 | Go through the first-run guide without a key | "Pick your agent" shows the AI list with none allowed. "What is sent" can't be skipped. Nothing is sent before you accept it |
| 7 | Look at the bar | It says no AI is set up or ready, with a button to set one up. "scroll down" still works |
| 8 | Open Settings, Models, OpenRouter. Paste `not-a-key`, press Check and save | It says why the key does not work. It is not saved |
| 9 | Paste your real key, press Check and save | "Key saved in Windows Credential Manager". The field is empty again |
| 10 | Open Windows Credential Manager, Windows Credentials | One entry for Open PA. No key in `%APPDATA%` or `%LOCALAPPDATA%`: search those folders for the first 12 characters of your key |
| 11 | Read "Who receives it", press Allow | A few seconds later the row says "Ready" and "In use" |
| 12 | Press Stop allowing, then ask for something in Dry run | It does not start. The bar asks for your yes again. Allow it once more |
| 13 | Move a row with the arrow buttons, and with Alt and an arrow key | The order changes and stays after a restart of the app |
| 14 | Turn OpenAI on without a limit | It says to set a limit first and never becomes "In use" |

## C. Tasks and undo (25 min)

Open **WordPad or an old Notepad**, a **web page with a form**, and **Windows 11 Notepad**.

| # | Do this | Expected |
| --- | --- | --- |
| 15 | Dry run: "click the File menu" | The steps are listed. Nothing in any window changes |
| 16 | Tray menu: Try undo with sample files | Files are moved and put back. The receipt says so |
| 17 | Background, one app (the browser with the form): "type Hello in the first field" | The field gets the text. The window in front stays in front and your mouse does not move |
| 18 | Look at the receipt | It is at a corner, all text fits, and typing in your own window still works. It names the AI and what was sent |
| 19 | Press Undo last | The field has its old text. The receipt says undone |
| 20 | Repeat 17, change the field yourself, press Undo last | Your text stays. The receipt shows both versions |
| 21 | Repeat 17 in Windows 11 Notepad | It asks first, or says it can't be undone. It never offers an undo that fails |
| 22 | Ask it to tick a box in the form, then undo it. Do the same with a drop-down list | Both go back |
| 23 | Ask it to press Send or Submit on a test form | A card names the button and the window. A click in the first second does nothing. Cancel: nothing is sent |
| 24 | Repeat 17 with the browser fully covered by another window | It works, or says why not. The covering window is not touched |
| 25 | End `Open PA` in Task Manager in the middle of a task, start it again | A card says "This task was cut off", with Undo and Keep. Undo works |
| 26 | While a task runs press Esc twice; then again with an administrator window in front | The first stops at once. The second may not (Windows hides those keys): Stop works |

## D. Other AIs (10 min, only what you have)

| # | Do this | Expected |
| --- | --- | --- |
| 27 | Settings, Models, ChatGPT plan, Check again, before and after `codex login` | It says what is missing, then that you are signed in. No terminal window appears |
| 28 | Settings, Models, Ollama, with Ollama closed, then open | It tells you to get or open it; then it lists your models. A download asks first and shows its size. Cancel works |

## E. Voice (10 min)

The installer has no on-device speech yet (OPA-win-13), so step 29 is expected to
fail today. Skip 30 to 34 then, unless you run a Whisper server on this PC.

| # | Do this | Expected |
| --- | --- | --- |
| 29 | Settings, Voice: download a model | Today: "The brain's speech runtime is not installed." After the fix: progress, then Ready |
| 30 | Hold Ctrl+Space in another app, say "open the File menu", let go | The bar shows "Heard" with your words, then it runs |
| 31 | Let go in the middle of a word | "This was cut short, so nothing ran." The words wait in the box. Enter runs them |
| 32 | Mumble | "Not sure this is what you said". Nothing runs |
| 33 | Press Edit on heard words, fix one, press Enter | Only the fixed request runs |
| 34 | Unplug the microphone while you hold the keys | It says so. The app keeps working after you plug it in again |

## F. Looks and access (10 min)

| # | Do this | Expected |
| --- | --- | --- |
| 35 | Set the display to 150 %, then use a second screen with another scale | Bar, receipt and pointer are sharp and in the right place |
| 36 | Take a screenshot while the receipt shows (Windows+Shift+S) | The receipt is not in the picture |
| 37 | Turn on Narrator (Ctrl+Windows+Enter). Go through the AI list, a receipt and the card of step 23 with Tab only | Every button and state is spoken. The card is announced by itself |
| 38 | Settings, General, Nederlands | All text is Dutch |
| 39 | Settings, General: turn on Launch at login, sign out and in | Open PA starts once |
| 40 | Uninstall it | The app and its Python are gone. Your keys stay in Credential Manager until you remove them there |

Drive mode (the real mouse and keyboard) stays locked and is not part of this test.
