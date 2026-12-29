"""File commands from the planner, run by the brain (commands.FILE_VERBS).

Fixed set: mkdir, move, rename, copy, trash, tidy. Only inside folders the
user named, or said yes to; nothing is read, overwritten or deleted for good
(undo/files.py). Every change is in the journal, so the task's undo covers it.
"""

from __future__ import annotations

import asyncio
import os
import threading
import uuid
from contextlib import suppress
from pathlib import Path

from ..commands import quote
from ..undo import journal as j
from ..undo import tidy
from ..undo.approval import HANDS, fingerprint
from ..undo.files import ELSEWHERE, FileActions, Refused, identity
from ..undo.osfile import elsewhere
from ..undo.receipt import one_line
from ..undo.said import part, said
from . import tool_guard

ACTION = {
    "mkdir": "Create a folder",
    "move": "Move",
    "rename": "Rename",
    "copy": "Copy",
    "trash": "Move to the Trash",
    "tidy": "Tidy a folder",
}


def _short(path: str) -> str:
    full, home = str(Path(path).expanduser()), str(Path.home())
    return "~" + full[len(home) :] if full.startswith(home + os.sep) else full


def _paths(verb: str, args: dict) -> list[str]:
    return [args["path"]] + ([args["to"]] if verb in ("move", "copy") else [])


def _root(boundary, path: str, folder: bool) -> Path:
    """The named folder that holds `path`; its own folder when none does."""
    p = Path(path).expanduser()
    real = Path(os.path.realpath(p))
    for f in boundary.folders:
        if elsewhere(f):
            continue
        top = Path(os.path.realpath(f))
        if real == top or real.is_relative_to(top):
            return top
    return real if folder else real.parent


def _state(paths: list[str]) -> list:
    return [identity(Path(p).expanduser()) for p in paths]


def _plan_print(todo: tidy.Plan) -> list:
    return [[str(a), str(b), identity(a)] for a, b in todo.moves] + [str(p) for p in todo.new_folders]


async def run(brain, cmd) -> tuple[bool, str]:
    """Run one file command. Returns (did it run, a sentence for the planner)."""
    s = brain.executor.s
    undo, verb, args = s.undo, cmd.verb.removeprefix("file."), cmd.args
    if not undo.on or not brain.cfg.files or brain.cfg.dry_run or brain.cfg.guide:
        return False, "file commands are not available here"
    if undo.journal is None or undo.key is None:
        return False, "the undo history can't be saved now, so files are left alone. Tell the user with say"
    paths = _paths(verb, args)
    # Before anything looks at them: a look is enough for Windows to sign in there.
    if await asyncio.to_thread(lambda: any(map(elsewhere, paths))):
        return False, ELSEWHERE
    if brain.outside_task:
        names = [str(Path(paths[0]).expanduser().parent / args["to"])] if verb == "rename" else []
        for p in [*paths, *names]:
            if why := tool_guard.path_refused(p):
                return False, f"refused: {tool_guard.WHO} {why}"
    outside = [(p, undo.boundary.folder(p)) for p in paths]
    ask = [why for _, why in outside if why] + [undo.maybe] * bool(undo.maybe)
    todo = None
    try:
        roots = {_root(undo.boundary, p, verb == "tidy") for p in paths}
        actions = await asyncio.to_thread(FileActions, undo.journal, roots)
        if verb == "tidy":
            folder = Path(os.path.realpath(Path(args["path"]).expanduser()))
            todo = await asyncio.to_thread(tidy.plan, folder, args["by"])
            if not todo.moves:
                return True, todo.as_text()
    except Refused as e:
        return False, str(e)
    except OSError as e:
        return False, f"the system could not do that ({type(e).__name__})"

    def now() -> str:
        there = _state(paths) if todo is None else _plan_print(tidy.plan(todo.folder, args["by"]))
        return fingerprint([verb, args], paths, args.get("to", ""), there)

    # A rule, not a result of the limits: another program's file command always
    # asks, whatever folder was named or allowed, the mode, or the settings.
    other = brain.outside_task
    by = None
    if other or ask or todo is not None:
        shown = await asyncio.to_thread(now)
        summary = todo.as_text() if todo else f"{ACTION[verb]}: {' to '.join(_short(p) for p in paths)}"
        if verb == "rename":
            summary += f" to {args['to']}"
        by = await _ask(brain, undo, verb, args, summary, ask, shown, paths, now, by_hand=other)
        if by is None and brain._stopping():
            return False, "stopped"  # nobody said no: the question was withdrawn
        if by is None:
            brain.killswitch.trigger("not done: the user did not say yes")
            return False, "the user said no"
        for p, why in outside:
            if why:
                if verb in ("mkdir", "tidy"):  # a yes to one file or folder covers no other, nor what is in it
                    undo.widen("folder", p)
    if brain._stopping():
        return False, "stopped"
    return await _work(brain, undo, actions, verb, args, todo)


async def _ask(brain, undo, verb, args, summary, why, shown, paths, now, by_hand=False) -> str | None:
    """The user's yes to exactly this, still true when it returns.
    `by_hand`: only a click or a key counts, never a voice."""
    s, key = brain.executor.s, uuid.uuid4().hex
    names = [args["to"]] if verb == "rename" else []
    plan = [summary] if verb == "tidy" else []
    parts = [part(x) for x in (said(f"ask.file.{verb}", ACTION[verb]), *why)]
    await s.label("Waiting for you")
    yes = await s.request(
        key,
        "confirm.request",
        60,
        confirm_id=key,
        cmd_id=s.cmd_id,
        summary=one_line(" ".join([summary, *why]), 4000),
        countdown_s=60,
        action_class=j.UNDOABLE,
        # A card may show only these: with the reasons, the new name and the plan.
        action=". ".join(p["text"] for p in parts),
        parts=parts,
        target=one_line(" to ".join([*(_short(p) for p in paths), *names]), 4000),
        content=one_line(" ".join(plan), 4000),
    )
    await s.label("Working")
    by = undo.confirm_by.pop(key, None) or "voice"
    if yes is True and by_hand and by not in HANDS:
        await s.emit("error", code="needs_click", message="Please click the button. A spoken yes is not enough here.")
        return None
    if yes is not True or not undo.approvals.grant(key, shown, j.UNDOABLE, by):
        return None
    if not undo.approvals.use(key, await asyncio.to_thread(now)):
        await s.emit("error", code="changed", message="The files changed while I was asking, so nothing was done.")
        return None
    return by


async def _work(brain, undo, actions, verb, args, todo) -> tuple[bool, str]:
    halt, task = threading.Event(), undo.key
    path = args["path"]

    def work() -> tuple[bool, str]:
        try:
            match verb:
                case "mkdir":
                    actions.create_folder(task, path)
                case "move":
                    actions.move(task, path, args["to"])
                case "rename":
                    actions.rename(task, path, args["to"])
                case "copy":
                    actions.copy(task, path, args["to"])
                case "trash":
                    actions.trash(task, path)
                case "tidy":
                    moved, problems = tidy.run(actions, task, todo, stopped=halt.is_set)
                    text = f"moved {moved} of {len(todo.moves)} files"
                    if problems:
                        text += f". Not moved: {'; '.join(problems[:5])}"
                    return True, text
        except Refused as e:
            return False, str(e)
        except Exception as e:  # noqa: BLE001 - the journal says what is known; the planner must not repeat it
            return False, f"it may have run ({type(e).__name__}). Do not repeat it; look first"
        return True, "ok"

    job = asyncio.ensure_future(asyncio.to_thread(work))
    watch = asyncio.ensure_future(_halt_on_stop(brain, halt))
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        # A stop: the file being moved is finished, no other is started.
        # A second stop must not end this wait: an undo would run past that file.
        halt.set()
        while not job.done():
            with suppress(asyncio.CancelledError):
                await asyncio.wait([job])
        raise
    finally:
        watch.cancel()


async def _halt_on_stop(brain, halt: threading.Event) -> None:
    while not brain._stopping():
        await asyncio.sleep(0.05)
    halt.set()


def feedback(cmd, ran: bool, text: str) -> str:
    verb, args = cmd.verb.removeprefix("file."), cmd.args
    line = f"{verb} {quote(args['path'])}" + (f" {quote(args['to'])}" if "to" in args else "")
    return f"{line}: {text}" if ran else f"{line} did not run: {text}"
