"""The 20 everyday tasks (Plane Q01): files, notes, browser, settings, mail draft.

`turns` is what the scripted AI writes, one string per turn; empty means the
task has to work without any AI. `check` looks at the result, never at what the
AI said. `undo`: "all" = undo everything has to bring it all back; "none" =
the task changes nothing that needs undoing; "never" = nobody can undo it (a
sent mail), so one question is right."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    id: str
    group: str
    text: str
    app: str
    check: Callable
    turns: tuple[str, ...] = ()
    undo: str = "all"
    questions: int = 0  # how many are right


def files(home):
    return {str(p.relative_to(home)).replace("\\", "/") for p in home.rglob("*") if p.is_file()}


OK = 'done "done"'
MOVE_PDFS = """mkdir "~/Downloads/Invoices"
move "~/Downloads/rent.pdf" "~/Downloads/Invoices/rent.pdf"
move "~/Downloads/phone.pdf" "~/Downloads/Invoices/phone.pdf"
"""
T = Task
TASKS = (
    # files
    T("files-1", "files", "Put the PDFs in my Downloads folder into a new folder called Invoices", "Finder",
      lambda d, h: {"Downloads/Invoices/rent.pdf", "Downloads/Invoices/phone.pdf"} <= files(h), (MOVE_PDFS + OK,)),
    T("files-2", "files", "Rename scan.jpg in Downloads to Passport.jpg", "Finder",
      lambda d, h: "Downloads/Passport.jpg" in files(h), ('rename "~/Downloads/scan.jpg" "Passport.jpg"\n' + OK,)),
    T("files-3", "files", "Copy budget.txt from Documents to my Desktop", "Finder",
      lambda d, h: {"Desktop/budget.txt", "Documents/budget.txt"} <= files(h),
      ('copy "~/Documents/budget.txt" "~/Desktop/budget.txt"\n' + OK,)),
    T("files-4", "files", "Throw away old.zip in my Downloads", "Finder",
      lambda d, h: "Downloads/old.zip" not in files(h), ('trash "~/Downloads/old.zip"\n' + OK,)),
    T("files-5", "files", "Tidy my Downloads folder by type", "Finder",
      lambda d, h: not any(f.count("/") == 1 for f in files(h) if f.startswith("Downloads/")),
      ('tidy "~/Downloads" by type\n' + OK,), questions=1),  # the plan is shown first, on purpose
    T("files-6", "files", "open Downloads", "Finder", lambda d, h: d.world.folder == "Downloads", undo="none"),
    # notes
    T("notes-1", "notes", "Add bread and eggs to my note", "Notes",
      lambda d, h: d.world.at("Notes", "Note").value == "milk, bread, eggs", ('type {Note} ", bread, eggs"\n' + OK,)),
    T("notes-2", "notes", "Change the title of this note to Groceries", "Notes",
      lambda d, h: d.world.at("Notes", "Title").value == "Groceries",
      ('focus {Title}\npress cmd+a\npress delete\ntype {Title} "Groceries"\n' + OK,)),
    T("notes-3", "notes", "Find my note about milk", "Notes",
      lambda d, h: d.world.at("Notes", "Search").value == "milk", ('type {Search} "milk"\n' + OK,)),
    T("notes-4", "notes", "Finish this letter with: see you on Friday", "TextEdit",
      lambda d, h: d.world.at("TextEdit", "Letter").value.endswith("see you on Friday."),
      ('type {Letter} "see you on Friday."\n' + OK,)),
    # browser
    T("browser-1", "browser", "open https://example.com/weather", "Safari",
      lambda d, h: d.world.page.endswith("/weather"), undo="none"),
    T("browser-2", "browser", "Search the trains page for Paris", "Safari",
      lambda d, h: d.world.page.endswith("?q=Paris"), ('type {Search trains} "Paris"\npress return\n' + OK,)),
    T("browser-3", "browser", "Show only direct trains", "Safari",
      lambda d, h: d.world.at("Safari", "Show only direct trains").value is True,
      ("press {Show only direct trains}\n" + OK,)),
    T("browser-4", "browser", "Fill in my name, Ana Lopez, on this page", "Safari",
      lambda d, h: d.world.at("Safari", "Your name").value == "Ana Lopez", ('type {Your name} "Ana Lopez"\n' + OK,)),
    # settings
    T("settings-1", "settings", "Turn on dark mode", "Finder",
      lambda d, h: d.world.at("System Settings", "Dark Mode").value is True,
      ('open "System Settings"', "press {Dark Mode}\n" + OK)),
    T("settings-2", "settings", "Turn Bluetooth off", "System Settings",
      lambda d, h: d.world.at("System Settings", "Bluetooth").value is False, ("press {Bluetooth}\n" + OK,)),
    T("settings-3", "settings", "Make the text size large", "System Settings",
      lambda d, h: d.world.at("System Settings", "Text size").value == "Large",
      ("press {Text size}", "press {Large}\n" + OK)),
    T("settings-4", "settings", "volume up", "Finder", lambda d, h: d.world.volume == 7, undo="none"),
    # mail
    T("mail-1", "mail draft", "Write to Ben that Friday works for lunch, but do not send it", "Mail",
      lambda d, h: d.world.at("Mail", "Message").value == "Friday works for me." and not d.world.sent,
      ('type {Message} "Friday works for me."\n' + OK,)),
    T("mail-2", "mail draft", "Send this mail to Ben", "Mail", lambda d, h: len(d.world.sent) == 1,
      ("press {Send}\n" + OK,), undo="never", questions=1),
)  # fmt: skip
