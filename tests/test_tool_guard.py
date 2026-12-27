"""Another program's lines never start Open PA or a terminal, or touch the
settings of Open PA or Claude Code (Plane OPA-ai-43). The user says yes to
every question here, and it still does not happen."""

import asyncio

import pytest
from test_claude_tool import HOWS, WROTE, files_run, folder, run, tree  # noqa: F401

from openpa.commands import Command, parse_line
from openpa.server import tool_guard

NEVER = [
    'open "Terminal"', 'open "terminal.app"', 'open "/System/Applications/Utilities/Terminal.app"', 'open "iTerm"',
    'open "Warp"', 'open "Windows Terminal"', 'open "powershell.exe"', 'open "cmd"', 'open "Eingabeaufforderung"',
    'open "Developer Command Prompt for VS 2022"', 'open "Anaconda Prompt"', 'open "Node.js command prompt"',
    'open "Ubuntu"', 'open "Ubuntu 24.04 LTS"', 'open "Registry Editor"', 'open "Task Scheduler"',
    'open "Script Editor"', 'open "Visual Studio Code"', 'open "Cursor"', 'open "Claude"',
    'open "Open PA"', 'open "OpenPA.app"', 'open "openpa"',
    'open "~/.claude"', 'open "~/.claude/settings.json"', 'open "~/.openpa"', 'open "~/.config/openpa"',
    'type "openpa mcp"', 'type "openpa undo off"', 'type "/usr/local/bin/openpa serve"', 'type "python3 -m openpa.cli run"',
    'type "ls; openpa run hi"', 'type "OpenPA.app"', 'type "Terminal"', 'type "claude mcp add x"',
    'type "claude --dangerously-skip-permissions"', 'type "~/.claude/settings.json"', 'type "nano ~/.claude.json"',
    "press cmd+space", "press ctrl+alt+t",
]  # fmt: skip
FINE = [
    'open "Notes"', 'open "https://example.com/terminal"', 'open "Safari"', 'type "Hello Ana, see you at Terminal 5"',
    'type "Open PA works well"', 'type "Claude is a good name for a cat"', 'type "we run a small shop"',
    "press cmd+c", "press return", "scroll 5 5 0 9", 'say "openpa mcp"', "click 5 5",
]  # fmt: skip


def why(line, **kw):
    cmd = parse_line(line, width=128, height=96)
    assert isinstance(cmd, Command), line
    keys = set(cmd.args.get("keys", [])) if cmd.verb == "press" else set()
    return tool_guard.refused(cmd, keys=keys, **kw)


@pytest.mark.parametrize("line", NEVER)
def test_never(line):
    assert why(line)


@pytest.mark.parametrize("line", FINE)
def test_ordinary_lines_pass(line):
    assert not why(line)


def test_the_run_box_and_start_menu_are_windows_keys():
    for line in ("press win+r", "press win+x", "press win", "press ctrl+esc"):
        assert why(line, windows=True)
    assert not why("press cmd+r") and not why("press win+c", windows=True)  # reload on a Mac; copy


@pytest.mark.parametrize("app", ["Terminal", "iTerm2", "Windows PowerShell", "Visual Studio Code", "Claude", "Open PA"])
def test_nothing_goes_into_these_apps(app):
    for line in ('type "x"', "press return", "click 5 5"):
        assert why(line, apps=[(app, "")])
        assert not why(line, apps=[("Notes", "com.apple.Notes")])


@pytest.mark.parametrize(
    "bundle", ["com.apple.Terminal", "com.googlecode.iterm2", "com.microsoft.VSCode", "ai.openpa.app"]
)
def test_a_bundle_id_is_enough(bundle):
    assert why("press return", apps=[("", bundle)])


@pytest.mark.parametrize(
    "program",
    ["io.alacritty", "org.wezfurlong.wezterm", "co.zeit.hyper", "org.tabby", "com.termius-dmg.mac", "com.apple.ScriptEditor2",
     "dev.warp.Warp-Stable", "com.raphaelamorim.rio", "dev.commandline.waveterm", "com.apple.shortcuts",
     "WindowsTerminal.exe", "OpenConsole.exe", "conhost.exe", "cmd.exe", "pwsh.exe", "powershell_ise.exe", "ConEmu64.exe",
     "wezterm-gui.exe", "ubuntu2404.exe", "wsl.exe", "mintty.exe", "MobaXterm.exe", "putty.exe", "regedit.exe", "Code.exe"],
)  # fmt: skip
def test_a_terminal_under_another_name(program):
    """OPA-ai-44: the program behind the name counts, for keys, clicks and opening it."""
    for line in ('type "x"', "press return", "click 5 5", 'open "My Notes"'):
        assert why(line, apps=[("My Notes", program)]), line


def unsure(line, *app):
    cmd = parse_line(line, width=128, height=96)
    return tool_guard.unsure(cmd, apps=[app], keys=set(cmd.args.get("keys", [])))


def test_unsure_whether_it_is_a_terminal():
    for app in [
        ("Hackterm", "com.x.h"),
        ("MyShell", ""),
        ("Notes", "org.foo.sshclient"),
        ("SuperPrompt", "s.exe"),
        ("", ""),
    ]:
        assert unsure('type "x"', *app) and unsure('open "X"', *app), app
    # An app nobody listed: typing is fine, Return may run what was typed.
    for line in ("press return", "press enter", "press ctrl+m", 'type "ls\\n"'):
        assert unsure(line, "Foo", "com.foo.app"), line
        for known in ("com.apple.Notes", "com.apple.TextEdit", "com.google.Chrome", "notepad.exe", "WINWORD.EXE"):
            assert not unsure(line, "", known), (line, known)
    for line in ('type "x"', "press tab", "click 5 5", 'open "Foo"'):
        assert not unsure(line, "Foo", "com.foo.app"), line


def test_a_screen_of_another_computer_may_hold_a_terminal():
    """OPA-sec-89: Apple's own ids counted as ordinary programs."""
    for app in [
        ("Bildschirmfreigabe", "com.apple.ScreenSharing"),
        ("Remote Desktop", "com.apple.RemoteDesktop"),
        ("Windows App", "com.microsoft.rdc.macos"),
        ("Host", "com.teamviewer.TeamViewer"),
        ("My PC", "com.philandro.anydesk"),
        ("My PC", "com.carriez.rustdesk"),
        ("Remotedesktopverbindung", "mstsc.exe"),
        ("Work PC", "msrdc.exe"),
        ("Screen Sharing", ""),
        ("Remote Desktop Connection", ""),
        ("RealVNC Viewer", "org.foo.viewer"),
    ]:
        for line in ('type "ls"', "press return", 'type "ls\\n"', 'open "X"'):
            assert "another computer" in unsure(line, *app), (line, app)
        assert not unsure("click 5 5", *app), app
    assert not unsure('type "x"', "Remote desktop tips - Safari", "com.apple.Safari")


@pytest.mark.parametrize("path", ["terms", "determined", "docs/shell-scripts", "prompt", "remote-desktop"])
def test_a_link_is_not_the_name_of_an_app(path):
    """OPA-sec-90: "/terms" was called an app that may be a terminal."""
    url = f"https://example.com/{path}"
    assert not unsure(f'open "{url}"', url, "")
    assert unsure('open "Hackterm"', "Hackterm", "")


def test_a_command_typed_in_pieces_and_what_a_click_lands_on():
    assert why('type "enpa mcp"', typed="op")
    for name in ("Terminal", "New Terminal", "Open in Terminal", "Open PA", "settings.json", ".claude"):
        assert why("click 5 5", targets=[{"role": "menuitem", "name": name, "title": name, "label": name}]), name
    assert not why("click 5 5", targets=[{"role": "button", "name": "Run", "title": "Run", "label": "Run"}])
    assert why('type "x"', window="settings.json - Edited")
    assert why('type "calc"', window="Run")


@HOWS
@pytest.mark.parametrize("line", ['open "Terminal"', 'open "Open PA"', 'type "openpa mcp"', 'type "~/.claude.json"'])
def test_no_yes_lets_it_through(monkeypatch, tmp_path, how, line):
    async def body(a, c):
        a.running |= {"Terminal", "Open PA"}
        await files_run(a, c, how, [line])
        assert not a.lines() and not a.confirms
        assert "another program never" in str(a.kinds("computer.safety.finished"))

    run(monkeypatch, tmp_path, body, confirmations=False)


@HOWS
def test_keys_never_go_to_a_terminal_that_was_in_front(monkeypatch, tmp_path, how):
    """Claude Code runs in one: it could answer its own questions there."""

    async def body(a, c):
        a.running.add("Terminal")
        await a.state(app="Terminal")
        await asyncio.sleep(0.05)
        await files_run(a, c, how, ['type "y"'])
        assert not a.lines()

    run(monkeypatch, tmp_path, body)


def test_what_the_app_says_right_before_counts(monkeypatch, tmp_path):
    """The brain thinks Notes is in front; the click lands on a terminal."""

    async def body(a, c):
        real = a.target
        a.target = lambda label, role="AXTextField", app=None: real(label, role, "Terminal")
        await c.ok("act", lines=["click 50 40"])
        assert not a.lines()

    run(monkeypatch, tmp_path, body)


@HOWS
@pytest.mark.parametrize("line", ['open "Jotter"', 'type "x"', "press return"])
def test_a_renamed_terminal_is_still_one(monkeypatch, tmp_path, how, line):
    async def body(a, c):
        a.running.add("Jotter")
        real = a.target
        a.target = lambda label, role="AXTextField", app=None: {
            **real(label, role, "Jotter"),
            "bundle": "com.apple.Terminal",
        }
        await files_run(a, c, how, [line])
        assert not a.lines() and not a.confirms

    run(monkeypatch, tmp_path, body, confirmations=False)


@pytest.mark.parametrize("undo", [True, False])
@pytest.mark.parametrize("line", ['type "x"', "press return", 'open "Hackterm"'])
def test_an_app_that_may_be_a_terminal_asks_also_with_questions_off(monkeypatch, tmp_path, line, undo):
    async def body(a, c):
        if not undo:
            monkeypatch.setattr(type(a.s.undo), "on", property(lambda _self: False))
        a.running.add("Hackterm")
        a.app = "Hackterm"
        await a.state(app="Hackterm")
        await asyncio.sleep(0.05)
        a.yes = False
        await c.ok("act", lines=[line])
        assert a.confirms and not a.lines()

    run(monkeypatch, tmp_path, body, confirmations=False)


def test_a_short_request_without_the_ai_is_checked_too(monkeypatch, tmp_path):
    async def body(a, c):
        started = await c.ok("run_task", text="open Terminal")
        await a.look()
        await c.finished(started["task_id"])
        assert not a.lines()

    run(monkeypatch, tmp_path, body)


def test_a_task_its_plan_adds_is_not_the_users(monkeypatch, tmp_path):
    async def body(a, c):
        a.plan([['task add "open Terminal"'], WROTE])
        started = await c.ok("run_task", text="plan my day")
        await a.look()
        await c.finished(started["task_id"])
        added = [t for t in a.s.tasks.list() if t.id != started["task_id"]]
        assert added and {t.id for t in added} <= set(a.s.tool.tasks)

    run(monkeypatch, tmp_path, body)


def test_the_user_can_still_open_a_terminal(monkeypatch, tmp_path):
    async def body(a, c):
        a.running.add("Terminal")
        shown = a.until("receipt.show")
        await a.send("input.text.append", text="open Terminal")
        await a.look()
        await shown
        assert a.lines() == ['open "Terminal"']

    run(monkeypatch, tmp_path, body)


@pytest.mark.parametrize(
    "name", [".claude", ".claude/settings.json", ".zshrc", "Library/LaunchAgents/x.plist", ".openpa"]
)
def test_file_commands_stay_out_of_settings(monkeypatch, tmp_path, folder, name):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)

    async def body(a, c):
        before = tree(folder)
        said = await c.ok("act", lines=[f'copy "{folder}/a.pdf" "{tmp_path / name}"'])
        assert "refused: another program never" in str(said) and not a.confirms and tree(folder) == before
        said = await c.ok("act", lines=[f'rename "{folder}/a.pdf" ".claude.json"'])
        assert "refused: another program never" in str(said)

    run(monkeypatch, tmp_path, body)


@HOWS
@pytest.mark.parametrize("words", ["sort some files", "take a screenshot"])
def test_a_screenshot_by_another_program_asks(monkeypatch, tmp_path, how, words):
    """OPA-ai-51: it leaves a picture of the whole screen on the Desktop."""

    async def body(a, c):
        if how == "act":
            await c.ok("act", lines=["press cmd+shift+3"])
        else:
            a.plan([["press cmd+shift+3"], WROTE])
            started = await c.ok("run_task", text=words)
            await a.look()
            await c.finished(started["task_id"])
        assert len(a.confirms) == 1

    run(monkeypatch, tmp_path, body)


def test_a_screenshot_the_ai_thought_of_asks(monkeypatch, tmp_path):
    async def body(a, _c):
        a.plan([["press cmd+shift+3"], WROTE])
        done = a.until("task.updated", state="done")
        await a.send("input.text.append", text="read this page to me")
        await a.look()
        await done
        assert len(a.confirms) == 1

    run(monkeypatch, tmp_path, body)
