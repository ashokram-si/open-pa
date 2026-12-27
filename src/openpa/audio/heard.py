"""What to do with a push-to-talk transcript: run it, or ask first.

  control(text, busy)   the short commands people rely on ("undo that",
                        "cancel", "stop"), also when the recognizer wrote a
                        word that only sounds like one ("And do that.")
  judge(...)            "run", "cut" (the sentence stops in the middle) or
                        "unsure" (the recognizer was not sure of a word)
  clipped(pcm, rate)    the recording ends in the middle of a sound

A "cut" or "unsure" transcript is never acted on: the app shows it, ready to
edit, and Return runs it. A sound-alike that is also ordinary English ("I'll
do that") is asked about, never taken for an undo.

The lists come from measured mishearings of generated speech
(benchmarks/speech/README.md), not from guesses.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .utterance import _norm, is_stop
from .vad import rms_dbfs

# The least sure word of a transcript below this is asked about. Both engines
# report it on the same 0 to 1 scale; see benchmarks/speech/README.md for how many right and
# wrong transcripts each value would stop.
UNSURE = 0.4

# Whole utterances that mean nothing else in English, so they can be corrected.
_UNDO_SOUNDS = r"(?:un ?do|and ?do|an ?do|on ?do|en ?do|ando|undue|undew|done do|unto|hundo)"
_CERTAIN = (
    (re.compile(rf"^{_UNDO_SOUNDS}$"), "undo"),
    (re.compile(rf"^{_UNDO_SOUNDS} (?:that|dat|this)$"), "undo that"),
    (re.compile(rf"^{_UNDO_SOUNDS} (?:it|is|eat)$"), "undo it"),
    (re.compile(rf"^{_UNDO_SOUNDS} (?:the )?last(?: one)?$"), "undo the last one"),
    (re.compile(rf"^{_UNDO_SOUNDS} (?:every ?thing|all)$"), "undo everything"),
    (re.compile(r"^(?:cancel|cansel|cancell|cancelled|cabsol|council|pancil|cancil|kansel)$"), "cancel"),
    (re.compile(r"^(?:cansel|council|cabsol|cancil|pancil) that$"), "cancel that"),
    (re.compile(r"^show (?:me )?(?:the |my )?(?:receipts?|received?|reseat|recede)$"), "show receipt"),
)
# Sounds like an undo, but is something people say: ask.
_MAYBE_UNDO = re.compile(
    r"^(?:oh )?(?:i|i'll|i will|i knew|a new|a new lad|do|don't do|uh do|under|and|new) ?"
    r"(?:do |it ){0,2}(?P<what>that|it|(?:the )?last(?: one)?|every ?thing)$"
    r"|^(?:i'll |oh |i )do(?: it)?$|^i knew it$"
)
_MAYBE_CANCEL = re.compile(r"^(?:capsule|cancer|pencil|candle|cattle|cadle|castle|counsel|tensile)(?: that)?$")


@dataclass(frozen=True)
class Control:
    text: str  # what was probably said
    sure: bool  # False: ask before acting on it


def control(text: str, busy: bool = False) -> Control | None:
    """The control phrase this transcript stands for; None for anything else.
    `busy`: a task runs. A likely "cancel" then stops it without a question,
    because stopping is always safe."""
    said = _norm(text)
    for pattern, phrase in _CERTAIN:
        if pattern.match(said):
            return Control(phrase, True)
    if _MAYBE_CANCEL.match(said):
        return Control("cancel", busy)
    if busy and re.match(r"^don't do (?:that|it)$", said):
        return Control("cancel", True)  # said of what it is doing right now
    if m := _MAYBE_UNDO.match(said):
        what = m.group("what")
        if not what:
            return Control("undo", False)
        what = "the last one" if "last" in what else "everything" if what.startswith("every") else what
        return Control(f"undo {what}", False)
    return None


# A request never ends in one of these: something was still to come.
_OPEN_END = frozenset(
    "the a an and or but my your our their its his every called named titled saying because than".split()
)
# These end a question ("who is this from") but not a command.
_OPEN_END_COMMAND = frozenset("to for with from of at into onto as if".split())
_QUESTION = re.compile(r"^(?:what|who|where|when|which|why|how|whose|is|are|was|were|do|does|did|can|could)\b")


def unfinished(text: str) -> bool:
    """English only: the words stop where a sentence cannot end."""
    stripped = text.strip()
    if stripped.endswith(("...", "…", "-", "–", ",")):
        return True
    words = _norm(text).split()
    if len(words) < 2:
        return bool(words) and words[0] in (_OPEN_END | _OPEN_END_COMMAND)
    last = words[-1]
    if last in _OPEN_END:
        return True
    return last in _OPEN_END_COMMAND and not stripped.endswith("?") and not _QUESTION.match(" ".join(words))


CLIP_WINDOW_S = 0.03
# The last moment is this close to the loud parts of the recording: a voice
# that has finished a word has already dropped much further.
CLIP_WITHIN_DB = 6.0


def clipped(pcm: bytes, rate: int) -> bool:
    """True when the voice was still at full strength as the key came up."""
    step = max(2, int(rate * CLIP_WINDOW_S) * 2)
    levels = [rms_dbfs(pcm[i : i + step]) for i in range(0, len(pcm) - step + 1, step)]
    if len(levels) < 10:
        return False
    loud = sorted(levels)[int(0.9 * (len(levels) - 1))]
    last = rms_dbfs(pcm[-step:])
    return loud > -45.0 and last >= loud - CLIP_WITHIN_DB


# All that was heard of a short command, never one by itself.
_NOTHING_SAID = frozenset("i oh uh um ah eh hm hmm".split())


def judge(text: str, confidence: float | None = None, cut_off: bool = False) -> str:
    """ "run", "cut" or "unsure" for a cleaned, non-empty transcript."""
    if is_stop(text):
        return "run"  # a stop is never questioned
    if unfinished(text) or cut_off:
        return "cut"
    if _norm(text) in _NOTHING_SAID or (confidence is not None and confidence < UNSURE):
        return "unsure"
    return "run"
