"""Undo words and sentence endings in the languages push to talk was measured
in (benchmarks/speech/README.md). Any other language is `None` here, and the
caller asks more readily instead of guessing."""

from __future__ import annotations

import difflib
import functools
import re
import unicodedata
from typing import NamedTuple

from .utterance import _norm


class Language(NamedTuple):
    undo: tuple[tuple[str, ...], ...]  # said for: that, the last one, everything
    both: tuple[str, ...]  # "cancel" while a task runs, "undo that" after it
    common: str  # short words that tell the language
    open_end: str  # a request never stops on one of these
    open_request: str  # a command still without its place, person or time


LANGUAGES = {
    "es": Language(
        (
            ("deshacer", "deshacer eso", "deshaz", "deshaz eso", "deshazlo", "deshazlo todo ahora"),
            ("deshaz lo último", "deshacer lo último", "deshaz la última acción"),
            ("deshaz todo", "deshacer todo", "deshazlo todo"),
        ),
        (),
        "el la los las un una de del al y que en con por para mi abre cierra pon busca envía mueve borra escribe crea baja",
        "el la los las un una de del al y o que en con por para mi tu su a sobre como llamado llamada",
        r"(?:mueve|mover) (?!.*\b(?:a|al|en|hacia)\b).+|(?:envia|manda|escribe) (?:un|el) (?:mensaje|correo)|pon un (?:temporizador|alarma)(?: de \S+)?",
    ),
    "fr": Language(
        (("défais ça", "défaire", "défais cela"), ("défais la dernière action",), ("défais tout",)),
        ("annule ça", "annule cela", "annule la dernière action", "annule tout"),
        "le la les un une des du de et sur avec pour dans mon ma mes ouvre ferme mets cherche envoie déplace supprime écris crée",
        "le la les un une des du de et ou que sur avec pour dans mon ma mes à au aux d l nommé appelé par",
        r"deplace (?!.*\b(?:sur|dans|vers|a|au|en)\b).+|(?:envoie|ecris) un (?:message|courriel|mail|e-mail)|mets un minuteur(?: de \S+)?",
    ),
    "de": Language(
        (
            ("rückgängig", "rückgängig machen", "mach das rückgängig", "mach es rückgängig"),
            ("mach das letzte rückgängig", "letzte aktion rückgängig machen"),
            ("mach alles rückgängig", "alles rückgängig machen"),
        ),
        (),
        "der die das den dem ein eine einen und mit auf für zu öffne schließ schließe such suche schick stell verschiebe lösche schreib erstelle mach",
        "der die den dem des ein eine einen einem und oder mit für von zum zur im am in meine meinen mein namens nach über",
        r"verschiebe (?!.*\b(?:auf|in|ins|nach|zu|zum)\b).+|(?:schick|schicke|schreib|schreibe) eine (?:nachricht|e-mail|mail)|stelle? einen \w+(?: auf \S+)?|(?:schicke?|stelle?|verschiebe|suche?) .+ (?:an|auf|nach|in)|such(?:e)? nach",
    ),
    "it": Language(
        (("annulla questo",), ("annulla l'ultima azione", "annulla l'ultimo"), ("annulla tutto",)),
        (),
        "il lo la gli le un una di del della dei e che con per su sulla mio mia apri chiudi cerca manda sposta imposta cancella scrivi crea",
        "il lo la gli le un una di del della dei delle e o che con per su sul sulla nel nella mio mia a al alla da dal",
        r"sposta (?!.*\b(?:su|sul|sulla|in|nel|nella|a|al|alla)\b).+|(?:manda|invia|scrivi) (?:un|una) (?:messaggio|mail|email)|imposta un \w+(?: di \S+)?",
    ),
    "pt": Language(
        (
            ("desfazer", "desfaça isso", "desfaz isso", "desfaça", "desfaz"),
            ("desfazer a última ação", "desfaça a última ação"),
            ("desfaz tudo", "desfaça tudo", "desfazer tudo"),
        ),
        (),
        "o os as um uma de do da dos das e que em com para no na meu minha abra feche envie mova apague escreva crie coloque procure abaixe",
        "o a os as um uma de do da dos das e ou que em com para pra por no na meu minha ao sobre chamado chamada",
        r"mova (?!.*\b(?:para|em|no|na)\b).+|(?:envie|envia|mande|escreva) (?:uma|um) (?:mensagem|email|e-mail)|coloque um (?:timer|temporizador|alarme)(?: de \S+)?",
    ),
    "nl": Language(
        (("ongedaan maken", "maak dat ongedaan", "maak het ongedaan"), (), ("maak alles ongedaan",)),
        (),
        "de het een en met naar van voor op mijn open sluit zoek stuur zet verplaats verwijder schrijf maak",
        "de het een en of met naar van voor mijn aan genaamd",
        r"verplaats (?!.*\b(?:naar|in|op)\b).+|(?:stuur|schrijf) een (?:bericht|mail|e-mail)|zet een (?:timer|wekker)(?: op \S+)?",
    ),
}
PHRASES = ("undo that", "undo the last one", "undo everything")
_ENGLISH = frozenset(
    "the my your this that these it is are was i i'll i'm you we and or of to for with from at on in into about open close turn send move "
    "delete find search play set create take make show tell write rename remind copy scroll put what what's which who when where how do does did everything".split()
)
_COMMON = {code: frozenset(_norm(lang.common).split()) for code, lang in LANGUAGES.items()}
_OPEN_END = {code: frozenset(_norm(lang.open_end).split()) for code, lang in LANGUAGES.items()}
_UNDO = {_norm(said): PHRASES[i] for lang in LANGUAGES.values() for i, group in enumerate(lang.undo) for said in group}
_BOTH = {
    _norm(said): PHRASES[2 if "tout" in said else 1 if "derni" in said else 0]
    for lang in LANGUAGES.values()
    for said in lang.both
}
# Misheard undo words still look like one. From ALIKE up only just after a task:
# "Faça isso" (do that) is this close to "Desfaça isso" (undo that).
ALIKE, VERY_ALIKE = 0.78, 0.9


@functools.lru_cache(maxsize=64)
def language(text: str) -> str | None:
    """The one language of LANGUAGES these words are in, "en", or None when
    that is not clear."""
    said = _norm(text).split()
    votes = {code: sum(w in known for w in said) for code, known in _COMMON.items()}
    votes["en"] = sum(w in _ENGLISH for w in said)
    first, second = sorted(votes.values(), reverse=True)[:2]
    return max(votes, key=votes.get) if first > second else None


def undo(text: str, just_done: bool = False) -> tuple[str, bool, bool] | None:
    """(the English phrase, sure, it also means cancel) for an undo said in
    another language; sure only when every word is right."""
    said = _norm(text)
    if phrase := _UNDO.get(said):
        return phrase, True, False
    if phrase := _BOTH.get(said):
        return phrase, True, True
    if not 5 <= len(said) <= 40 or language(text) == "en":
        return None
    best = max((*_UNDO, *_BOTH), key=lambda known: difflib.SequenceMatcher(None, said, known).ratio())
    if difflib.SequenceMatcher(None, said, best).ratio() < (ALIKE if just_done else VERY_ALIKE):
        return None
    return (_UNDO.get(best) or _BOTH[best]), False, best in _BOTH


def ends_open(text: str, code: str) -> bool:
    """`text`, in the language `code`, stops before the request is complete."""
    said = _norm(text)
    return said.split()[-1:] != [] and (
        said.split()[-1] in _OPEN_END[code] or re.fullmatch(LANGUAGES[code].open_request, said) is not None
    )


def covered(text: str, hint: str = "") -> bool:
    """English or a language of LANGUAGES: `hint` is the spoken-language
    setting ("" for any)."""
    if hint and hint != "en" and hint not in LANGUAGES:
        return False
    return not any(ch.isalpha() and ord(ch) > 0x24F for ch in unicodedata.normalize("NFC", text))
