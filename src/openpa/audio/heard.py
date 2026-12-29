"""What to do with a push-to-talk transcript: run it, or ask first.

  control(text, ...)    the short commands people rely on ("undo that",
                        "cancel", "stop"), also when the recognizer wrote a
                        word that only sounds like one ("Undue that.")
  likely_command(...)   the short command ("type hello world") that these words
                        only sound like: always a question
  judge(...)            "run", "cut" (the sentence stops in the middle) or
                        "unsure" (the recognizer was not sure of a word)
  clipped(pcm, rate)    the recording ends in the middle of a sound

An undo always asks before it changes anything (server/undoing.py said_no).

A "cut" or "unsure" transcript is never acted on: the app shows it, ready to
edit, and Return runs it. A sound-alike that is also ordinary English ("I'll
do that") is asked about, never taken for an undo.

The lists come from measured mishearings of generated speech
(benchmarks/speech/README.md), not from guesses.
"""

from __future__ import annotations

import re
from ..lazy_re import lazy
from collections.abc import Sequence
from dataclasses import dataclass

from .. import instant
from . import spoken_words
from .utterance import _norm, is_stop
from .vad import rms_dbfs

# The least sure word of a transcript below this is asked about. Both engines
# report it on the same 0 to 1 scale; see benchmarks/speech/README.md for how many right and
# wrong transcripts each value would stop.
UNSURE = 0.4
# The same in a language whose sentence endings Open PA does not know. Not
# measured: it only asks more often there.
UNSURE_ELSEWHERE = 0.6
# For words that would be typed as they were heard, with no model to notice a
# wrong one ("Type pillow world").
UNSURE_TYPED = 0.5

# Whole utterances that mean nothing else in English, so they can be corrected.
_UNDO_SOUNDS = r"(?:un ?do|an ?do|on ?do|en ?do|ando|undue|undew|done do|unto|hundo)"
_THAT = r"(?:that|dat|this)"
_IT = r"(?:it|is|eat)"
_LAST = r"(?:the )?last(?: one)?"
_ALL = r"(?:every ?thing|all)"
_UNDO = (
    (lazy(rf"^{_UNDO_SOUNDS}$"), "undo"),
    (lazy(rf"^{_UNDO_SOUNDS} {_THAT}$"), "undo that"),
    (lazy(rf"^{_UNDO_SOUNDS} {_IT}$"), "undo it"),
    (lazy(rf"^{_UNDO_SOUNDS} {_LAST}$"), "undo the last one"),
    (lazy(rf"^{_UNDO_SOUNDS} {_ALL}$"), "undo everything"),
    # Longer, and heard far more often (benchmarks/speech/README.md): what the app teaches.
    (lazy(rf"^(?:{_UNDO_SOUNDS}|roll(?:ed)? ?back|reverse) (?:the|my) last task$"), "undo the last task"),
)
_WHOLE = {"undo everything", "undo the last task"}
# The same misheard, or its keys let go too early.
_MAYBE_TASK = lazy(
    r"^(?:roll(?:ed)? ?back|reverse)(?: to)?(?: (?:the|a|my))? last (?:tasks?|test|app)$"
    r"|^(?:roll(?:ed)? ?back|reverse)(?: (?:the|my))?(?: last)?$"
)
_CERTAIN = (
    (lazy(r"^(?:cancel|cansel|cancell|cancelled|cabsol|council|pancil|cancil|kansel)$"), "cancel"),
    (lazy(r"^(?:cansel|council|cabsol|cancil|pancil) that$"), "cancel that"),
    (lazy(r"^show (?:me )?(?:the |my )?(?:receipts?|received?|reseat|recede)$"), "show receipt"),
)
_WHAT = rf"(?P<what>{_THAT}|{_IT}|{_LAST}|{_ALL})"
# How an undo is misheard when nobody would ask for the words themselves: ask.
_MAYBE_UNDO = lazy(
    r"^(?:(?:oh|uh) )?(?:(?:i'll|i will|i'm|i|and|an|until|unto|under) (?:just )?(?:do|doing|due|you|new|knew)(?: it)?"
    rf"|(?:i )?knew|a new|a little|until|unto|under|new) {_WHAT}$"
    r"|^(?:oh |uh )?(?:i'll |i |and |an )(?:do|knew)$|^(?:un|and|an) ?(?:do|new|due)$"
)
# These are also requests or answers, so they are one only just after a task.
_MAYBE_JUST_DONE = lazy(
    rf"^(?:(?:oh|uh) )?(?:do|don't do|i don't do|another|and|no) {_WHAT}$|^(?:i|a|an|and|until|i don't do|{_IT} is)$"
)
# "And do that": the same sounds, and people say it. A recognizer that wrote
# this makes another one's "undo" a question.
_AND_DO = lazy(rf"^(?:and|until|unto) (?:(?:do|you) )?{_WHAT}$")
_MAYBE_CANCEL = lazy(r"^(?:capsule|cancer|pencil|candle|cattle|cadle|castle|counsel|tensile)(?: that)?$")


@dataclass(frozen=True)
class Control:
    text: str  # what was probably said
    sure: bool  # False: ask before acting on it


def _undo(what: str | None) -> str:
    if not what:
        return "undo"
    if "last" in what:
        return "undo the last one"
    if what == "all" or what.startswith("every"):
        return "undo everything"
    return "undo it" if re.fullmatch(_IT, what) else "undo that"


def heard_undo(texts: Sequence[str]) -> bool:
    """One of these transcripts is an undo by itself."""
    return any(pattern.match(_norm(t)) for t in texts for pattern, _ in _UNDO)


def control(text: str, busy: bool = False, also: Sequence[str] = (), just_done: bool = False) -> Control | None:
    """The control phrase this transcript stands for; None for anything else.

    `busy`: a task runs. A likely "cancel" then stops it without a question,
    because stopping is always safe. `also`: what other recognizers on this
    computer wrote for the same recording. `just_done`: a task has just
    finished, so an undo is likely."""
    said = _norm(text)
    others = [o for o in map(_norm, also) if o]
    for pattern, phrase in _CERTAIN:
        if pattern.match(said):
            return Control(phrase, True)
    if is_stop(text) or (busy and any(is_stop(o) for o in also)):
        return Control("cancel", True)
    if _MAYBE_CANCEL.match(said):
        return Control("cancel", busy)
    if busy and re.match(r"^don't do (?:that|it)$", said):
        return Control("cancel", True)  # said of what it is doing right now
    if foreign := spoken_words.undo(text, just_done):
        phrase, sure, cancels = foreign
        return Control("cancel", True) if cancels and busy else Control(phrase, sure)

    heard = [phrase for o in (said, *others) for pattern, phrase in _UNDO if pattern.match(o)]
    own = next((phrase for pattern, phrase in _UNDO if pattern.match(said)), None)
    maybe = _MAYBE_UNDO.match(said) or (_MAYBE_JUST_DONE.match(said) if just_done else None)
    if heard and (own or maybe):
        # Everything is more than one step: every recognizer that heard an undo has to say so.
        phrase = own or heard[0]
        whole = {h in _WHOLE for h in heard} | ({_undo(maybe["what"]) in _WHOLE} if maybe else set())
        # The app tells its first recognizer to expect these phrases, so it also
        # writes them for other sentences. Another one, told nothing, has to agree.
        agreed = not others or heard_undo(others)
        return Control(phrase, agreed and len(whole) == 1 and not any(_AND_DO.match(o) for o in (said, *others)))
    if heard:
        return Control(heard[0], False)
    if maybe:
        return Control(_undo(maybe["what"]), False)
    return Control("undo the last task", False) if _MAYBE_TASK.match(said) else None


# How "type" and the shortest commands are misheard, where the words make no
# request of their own. "Hi", "time", "like" and "please" are too common for this.
_SOUNDS_LIKE = (
    (
        lazy(
            r"^(?:(?:please|fleece) )?(?:tight|tite|tipe?|tipo|taipe|kype|hype|thai|tai|ty|tie|todd|tide|tired) (?!(?:is|was|has|will|can|did|said)\b)(.+)$"
        ),
        "type",
    ),
    (lazy(r"^(?:(?:please|place|praise|present) )?return$"), "press return"),
    (lazy(r"^(?:presenter|present(?: her)?|press cent(?:er|re)|prisoner)$"), "press enter"),
    (lazy(r"^(?:press|rest) (?:time|tap|tag|term|10|ten)$"), "press tab"),
    (lazy(r"^(?:presse|praise) escape$"), "press escape"),
    (lazy(r"^next (?:time|tap|tag)$"), "next tab"),
    (lazy(r"^(?:face|phase|fades?|paint) down$"), "page down"),
    (lazy(r"^value up$"), "volume up"),
)


def likely_command(text: str, also: Sequence[str] = ()) -> str | None:
    """The instant command that `text` only sounds like, or that another
    recognizer heard; None when `text` is one itself, or like none. Only ever
    to ask about: nobody knows that it was said."""
    if instant.match(text):
        return None
    for other in also:
        if instant.match(other):
            return other
    if spoken_words.language(text) not in (None, "en"):
        return None
    said = _norm(text)
    for pattern, phrase in _SOUNDS_LIKE:
        if m := pattern.match(said):
            if phrase != "type":
                return phrase
            words = text.split()[-len(m[1].split()) :]  # with their own capitals
            phrase = f"type {' '.join(words)}"
            return phrase if instant.match(phrase) else None
    return None


# A request never ends in one of these: something was still to come.
_OPEN_END = frozenset(
    "the a an and or but my your our their its his every called named titled saying because than".split()
)
# These end a question ("who is this from") but not a command.
_OPEN_END_COMMAND = frozenset("to for with from of at into onto as if about between".split())
_QUESTION = lazy(r"^(?:what|who|where|when|which|why|how|whose|is|are|was|were|do|does|did|can|could)\b")


# A command that still needs its object, place or content.
_OPEN_REQUEST = lazy(
    r"^(?:please )?(?:"
    r"(?:open|close|search for|find|move|drag|rename|delete|remove|create|write|turn(?: on| off)?|take|put|set|send|remind me|tell|add|change|"
    r"make|print|share|forward|reply that)"
    r"|(?:move|drag) (?!.*\b(?:to|in|into|onto|on|up|down|left|right|back|forward|here|there|out|under|over|after|before|above|"
    r"below|off|away|next)\b).+"
    r"|rename (?!.*\b(?:to|as)\b).+"
    r"|remind me (?!.*\b(?:to|about|that|of)\b).+"
    r"|(?:send|write|draft|compose|forward) (?:me |him |her |them )?(?:an? |the |this )?(?:new )?(?:message|email|mail|text|note)"
    r"|set (?:a|an|the|my) (?:timer|alarm)(?: (?:for|at) \S+)?(?<!minute)(?<!minutes)(?<!hour)(?<!seconds)(?<!noon)(?<!midnight)(?<!\d[ap]m)"
    r"|turn (?:the|my) \w+|turn (?:on|off) (?:the )?(?:dark|light|night|airplane|low|do not)"
    r")$"
)
# "the third", with no thing named, and a second command that has only begun.
_OPEN_WORDS = lazy(
    r"\b(?:the|my) (?:next|previous|first|second|third|fourth|fifth|new|other)$"
    r"|\b(?:to|and) (?:call|email|text|message|send|open|close|buy|turn|turn on|turn off|move|delete|put|make|create|write|tell)$"
    r"|\b(?:i|we|you|it|they|he|she|that) (?:will|would|can|could|should)(?: be| not)?$|\b(?:i'll|i'm|i am|we'll|we're)$"
    r"|\bthat (?:i|we|you|he|she|they)$|^open ?p ?a$"  # the name alone
)


def unfinished(text: str) -> bool:
    """The words stop where a sentence cannot end, or a command has no object.
    Knows English and the languages in spoken_words.py."""
    stripped = text.strip()
    if stripped.endswith(("...", "…", "-", "–", ",")):
        return True
    code = spoken_words.language(text)
    if code not in (None, "en"):
        return spoken_words.ends_open(text, code)
    said = _norm(text)
    words = said.split()
    if len(words) < 2:
        return bool(words) and (words[0] in (_OPEN_END | _OPEN_END_COMMAND) or _OPEN_REQUEST.match(said) is not None)
    if words[-1] in _OPEN_END:
        return True
    if stripped.endswith("?") or _QUESTION.match(said):
        return False
    return words[-1] in _OPEN_END_COMMAND or bool(_OPEN_REQUEST.match(said) or _OPEN_WORDS.search(said))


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
# Only a greeting: it asks for nothing. Often "Type good morning team" without
# its first word, and an AI then guessed an app, typed it and pressed return.
_GREETING = lazy(
    r"^(?:(?:hello|hi|hey|good (?:morning|afternoon|evening|night)|hallo|goede?(?:morgen|middag|navond)|namaste|vanakkam)"
    r"(?: \w+)?)$"
)
_GREETING_WORDS = frozenset(map(_norm, ("नमस्ते", "வணக்கம்")))  # as _norm leaves them, without marks


def judge(
    text: str,
    confidence: float | None = None,
    cut_off: bool = False,
    language: str = "",
    also: Sequence[str] = (),
) -> str:
    """ "run", "cut" or "unsure" for a cleaned, non-empty transcript. `also`:
    as for control(); one of them often keeps the last "with" or "of"."""
    if is_stop(text):
        return "run"  # a stop is never questioned
    if cut_off or any(unfinished(t) for t in (text, *also)):
        return "cut"
    least = UNSURE if spoken_words.covered(text, language) else UNSURE_ELSEWHERE
    if (command := instant.match(text)) and command.kind == "type":
        least = max(least, UNSURE_TYPED)
    if command is None and (_GREETING.match(_norm(text)) or _norm(text) in _GREETING_WORDS):
        return "unsure"
    if _norm(text) in _NOTHING_SAID or (confidence is not None and confidence < least):
        return "unsure"
    return "run"
