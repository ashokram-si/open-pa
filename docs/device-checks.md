# Checks on a real device

Date: 2026-12-27

These need a person at a real Mac or Windows PC. Everything else about these fixes is tested offline. Do them in order, the most important come first. The numbers are Freefall issues; see [upstream-bugs.md](upstream-bugs.md).

If a check fails, note the line, what you saw and the log. The Windows app has its own longer list in windows-test.md.

## Mac

About 20 minutes. Lines marked (optional) need extra hardware or a paid key.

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

## Windows

About 25 minutes, on Windows 11.

1. **Token stays private** (2275): start Open PA; it connects. In Process Explorer (free, from Microsoft), the Environment tab of the brain's python.exe has no OPENPA_OWNER_TOKEN with a value.
2. **Install and start** (1190): install the MSI on a PC without Open PA and start it from the Start menu. It opens, or says why not.
3. **Tasks exactly as typed** (1061, 1292, 1826, 2555): type tasks with quotes, `&`, `%PATH%` and `!`. Each one is taken word for word. Close the window: the brain stops too.
4. **Swapped mouse buttons** (3395): swap the buttons in Windows settings, then ask for a click. It is a normal click, not a menu.
5. **Screen capture** (1266, 1783): capture starts, or a clear reason is shown.
6. **Typing into Notepad** (1966, 2404, 1240, 863): with the Notepad from the Store shared alone, type a sentence in Background and in Private. All of it arrives.
7. **Picture after a click** (1733): click something that changes the page. The next step reacts to the new page, not the old one.
8. **Page that replaces its fields** (2399): fill a form in Firefox whose fields reload while typing. The task goes on.
9. **Build in a folder with a space** (797, only for builders): run build-msi.ps1 in such a folder. The MSI is made.

## Not on these lists

- freefall 1597: count the Swift 6 warnings in a build. No person is needed, it was not done yet.
- freefall 1051: two displays with windows over each other. The run stops as stuck and does nothing wrong, so it is not fixed now.
