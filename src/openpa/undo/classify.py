"""Can this action be undone? Decided here, by fixed rules, never by the AI.

The model's opinion can only make a class stricter. Anything the rules do not
know is UNSURE, and UNSURE asks. Treating unknown tools as changing things
follows NOCA `executor.py` (Apache-2.0).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..draw import ALL_DRAW_VERBS
from .journal import FINAL, NO_EFFECT, UNDOABLE, UNSURE

ORDER = [NO_EFFECT, UNDOABLE, UNSURE, FINAL]

LOOK = {
    "move", "scroll", "wait", "inspect", "say", "done", "task", "note", "focus", "el_focus",
    "point", "point_at", "el_point", "ink",
} | ALL_DRAW_VERBS  # fmt: skip
FILES = {"mkdir", "move", "rename", "copy", "trash"}

# Reaches other people, moves money or removes something for good.
FINAL_WORDS = re.compile(
    r"(?<![a-z])(send|sent|reply|reply all|forward|post|tweet|publish|share|submit|pay|buy|purchase|"
    r"order|checkout|check out|subscribe|unsubscribe|donate|transfer|withdraw|deposit|book|reserve|"
    r"delete|erase|remove|discard|empty|wipe|reset|format|uninstall|destroy|revoke|deactivate|"
    r"sign|agree|accept|authori[sz]e|approve|confirm|grant|allow|invite|call|dial|apply|"
    r"log ?out|sign ?out|shut ?down|restart|merge|deploy|release|place order|don.t save)(?![a-z])",
    re.I,
)
# Changes something, though maybe not for good. A link with one of these asks:
# a page can put any action behind a link.
ACT_WORDS = re.compile(
    r"(?<![a-z])(re-?send|unsend|follow|unfollow|like|unlike|vote|upvote|downvote|join|leave|block|unblock|report|"
    r"archive|install|update|upgrade|downgrade|download|upload|enable|disable|turn (?:on|off)|activate|rate|renew|"
    r"cancel|mark|save|import|export|connect|disconnect|link|unlink|add|move|clear|start|stop|run|create|"
    r"edit|change|set|switch|sign ?in|sign ?up|log ?in|register|continue|proceed|yes|ok|claim|redeem|bid|offer|"
    r"trash|bin|spam|mute|snooze|schedule|undo|redo|retry)(?!\w)",
    re.I,
)
# Send, delete, buy, confirm and the like in other languages. No list is ever
# complete: a button that no rule here knows needs a click too (needs_hand).
FOREIGN_FINAL = re.compile(
    # German, French, Spanish, Portuguese, Italian, Dutch, Polish, Turkish
    r"(?<!\w)(senden|antworten|löschen|entfernen|kaufen|bezahlen|bestellen|teilen|bestätigen|abonnieren|kündigen|"
    r"envoyer|répondre|supprimer|effacer|acheter|payer|commander|partager|publier|confirmer|valider|s.abonner|"
    r"enviar|responder|eliminar|borrar|comprar|pagar|pedir|compartir|publicar|confirmar|aceptar|suscribir\w*|"
    r"excluir|apagar|compartilhar|partilhar|aceitar|assinar|remover|"
    r"invia|rispondi|elimina|cancella|acquista|compra|paga|ordina|condividi|pubblica|conferma|accetta|rimuovi|"
    r"verzenden|versturen|verwijderen|wissen|kopen|betalen|bestellen|delen|bevestigen|akkoord|"
    r"wyślij|odpowiedz|usuń|kup|zapłać|zamów|udostępnij|potwierdź|"
    r"gönder|yanıtla|sil|kaldır|satın al|öde|paylaş|onayla|"
    # Russian, Ukrainian
    r"отправить|ответить|удалить|стереть|купить|оплатить|заказать|поделиться|опубликовать|подтвердить|"
    r"надіслати|видалити|купити|оплатити)(?!\w)",
    re.I,
)
# The same in languages that write these words in plain letters. Only at the
# start of a short label; the ones that are also names only as the whole label.
PLAIN_FINAL = re.compile(
    # Swedish, Danish, Norwegian
    r"(?:(?:skicka|svara|radera|ta bort|betala|publicera|avboka|beställ|godkänn|bekräfta|köp|avsluta konto|"
    r"slett?|publiser|bekreft|bestill?|fjern|bekræft|offentliggør|køb|kjøp|godkjenn|godkend|send inn|"
    # Finnish, Czech, Slovak, Indonesian, Romanian, Hungarian, Greek
    r"poista|maksa|vahvista|julkaise|hyväksy|lähetä|"
    r"odeslat|odoslať|smazat|koupit|zaplatit|potvrdit|hapus|trimite|[sșş]terge|küldés|törlés|fizetés|"
    r"αποστολ[ήη]|διαγραφ[ήη]|αγορ[άα]|πληρωμ[ήη])(?: \S+){0,3}|"
    r"dela|boka|betal|osta|tilaa|kirim|bayar|beli|pl[aă]te[sșş]te)(?: nu| nå| nyt)?",
    re.I,
)
# Scripts written without spaces, or with endings joined on: matched anywhere.
ACT_PARTS = re.compile(
    "送信|返信|削除|消去|購入|支払|注文|共有|投稿|公開|確認|同意|登録|発送|发送|發送|回复|回覆|删除|刪除|移除|购买|購買|支付|付款|"
    "下单|下單|分享|发布|發布|确认|確認|同意|订阅|訂閱|보내기|전송|답장|삭제|구매|결제|주문|공유|게시|확인|동의|구독|"
    "भेज|हटा|मिटा|खरीद|भुगतान|साझा|पुष्टि|அனுப்ப|நீக்க|வாங்க|செலுத்த|பகிர|உறுதி|పంప|తొలగించ|కొన|ಕಳುಹ|ಅಳಿಸ|അയയ്ക്ക|ഇല്ലാതാക്ക|পাঠান|মুছ|কিন|"
    "إرسال|أرسل|حذف|شراء|دفع|مشاركة|نشر|تأكيد|موافق|ارسال|خرید|پرداخت|שלח|מחק|קנה|שלם|שתף|פרסם|אישור|"
    "ส่ง|ลบ|ซื้อ|ชำระ|แชร์|ยืนยัน|gửi|xóa|mua|thanh toán|chia sẻ",
    re.I,
)
# On a switch: other people see it at once.
TELLS_OTHERS = re.compile(
    r"(?:(?:un)?follow(?:ing)?|(?:un|dis)?liked?|(?:up|down)?voted?|join(?:ed)?|react|rsvp|"
    r"senden|teilen|folgen|envoyer|partager|enviar|compartir|compartilhar|invia|condividi|отправить|поделиться)(?!\w)",
    re.I,
)
VIEW_THINGS = (
    r"(?:the )?(?:(?:navigation |main |side ?|tool|status|tab )?(?:menu|bar|panel|sidebar|toolbar|drawer)|navigation|full ?screen|"
    r"preview|details|outline|table of contents|search|link|image|folder|file|page|tab|in (?:a )?new (?:tab|window))"
)
# Buttons that only change what is shown.
SHOW_WORDS = re.compile(
    r"^(back|forward|next|previous|prev|search|find|open|show|hide|view|more|less|expand|collapse|"
    r"cancel|refresh|reload|home|menu|sidebar|zoom (in|out)|filter|sort|details|help|"
    r"(show|hide|view) [\w ]{1,30}|(open|toggle) " + VIEW_THINGS + r"|new tab|page \d+|go (back|forward)|"
    r"play|pause|mute|unmute)$",
    re.I,
)
SHOW_ROLES = {"tab", "row", "cell", "outlinerow", "disclosuretriangle", "treeitem", "listitem",
              "menubaritem", "scrollbar", "statictext", "heading"}  # fmt: skip
CONTENT_ROLES = {"row", "cell", "outlinerow", "treeitem"}  # picking one opens or selects it
PAGE_ROLES = {"statictext", "heading", "listitem"}
VALUE_ROLES = {"checkbox", "switch", "toggle", "radiobutton", "radio", "popupbutton", "combobox",
               "slider", "incrementor", "stepper", "togglebutton"}  # fmt: skip
TEXT_ROLES = {"textfield", "textarea", "searchfield", "combobox", "field", "document", "edit"}
BREAKS = frozenset("\n\r\x03\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029")  # typed, each is Return (gate.LINE_BREAKS)
MOUSE = {"mouse", "all"}
QUIET_KEYS = {"up", "down", "left", "right", "tab", "escape", "pageup", "pagedown", "home", "end"}
MOVE_KEYS = {"up", "down", "left", "right", "pageup", "pagedown", "home", "end"}
MODS = {"cmd", "control", "option", "shift", "win"}
# Send in Mail and Outlook; empty the Trash and delete for good in Finder.
FINAL_CHORDS = {
    frozenset(x.split("+")) for x in ("cmd+shift+d", "option+s", "cmd+shift+delete", "cmd+option+delete",
                                      "cmd+option+shift+delete")
}  # fmt: skip
# Volume and music: nothing that was there changes.
SYSTEM_KEYS = {"volumeup", "volumedown", "mute", "unmute", "playpause", "nexttrack", "previoustrack"}
# A picture of the whole screen on the Desktop: asks, unless the user said just that.
SCREENSHOTS = {frozenset({"cmd", "shift", "3"}), frozenset({"cmd", "printscreen"}), frozenset({"printscreen"})}
# Only when the user said just that: a window goes to the Dock or away, or a
# browser opens a window or brings a tab back. Cmd+Shift+T is something else in Mail.
SAID_VIEWS = {frozenset({"cmd", "m"}), frozenset({"cmd", "h"})}
SAID_IN_BROWSER = {frozenset(x.split("+")) for x in ("cmd+shift+t", "control+shift+t", "cmd+n", "control+n")}
RETURNS = {frozenset({"control", "m"}), frozenset({"control", "j"})}  # the same key as Return
QUIET_CHORDS = {
    frozenset(x.split("+"))
    for x in ("cmd+c", "control+c", "cmd+f", "control+f", "cmd+l", "control+l", "cmd+a", "control+a",
              "cmd+t", "control+t", "cmd+r", "control+r", "control+tab", "control+shift+tab",
              "cmd+shift+[", "cmd+shift+]", "cmd+[", "cmd+]", "cmd+=", "cmd+-", "cmd+0",
              "control+=", "control+-", "control+0")
}  # fmt: skip


@dataclass(frozen=True)
class Facts:
    """What the app reported about the target. Never what the model said."""

    role: str = ""
    label: str = ""
    captured: bool = False  # the old value was read and can be put back
    rich: bool = False  # formatted text: only typing comes back, never what was there before it
    password: bool = False
    search: bool = False  # a search or address field: Return only looks something up
    editor: bool = False  # a document's own text: Return adds a line
    was_running: bool | None = None  # for `open`


def _role(role: str) -> str:
    role = role.lower().replace(" ", "").replace("_", "").replace("-", "")
    return role[2:] if role.startswith("ax") else role


def is_text_field(role: str) -> bool:
    return _role(role) in TEXT_ROLES - VALUE_ROLES


def stricter(a: str, b: str) -> str:
    return max(a, b, key=ORDER.index)


def classify(verb: str, args: Mapping[str, Any], facts: Facts | None = None, model_says: str | None = None) -> str:
    ruled = _rules(verb, args, facts or Facts())
    return stricter(ruled, model_says) if model_says in ORDER else ruled


def _edit(facts: Facts, typed: bool = False) -> str:
    ok = facts.captured and (typed or not facts.rich) and not facts.password and _role(facts.role) in TEXT_ROLES
    return UNDOABLE if ok else UNSURE


def _rules(verb: str, args: Mapping[str, Any], facts: Facts) -> str:
    if verb.startswith("file."):
        return UNDOABLE if verb[5:] in FILES else UNSURE
    if verb in LOOK:
        return NO_EFFECT
    if verb == "open":
        if args.get("said") and args.get("search"):
            return NO_EFFECT  # a results page: the words in its address are the user's question
        text = str(args.get("text", "")).strip()
        if re.match(r"https?://", text, re.I):
            # Shows a page, as pressing a link does. Its words count as a label.
            # "/post/3" and "/post/a-good-year" name a page to read.
            text = re.sub(r"(?<=/)post(?=/(?:\d|\w+-)[\w-]*(?:[/?#]|$))", "", text.split("?")[0], flags=re.I) + "".join(
                text.partition("?")[1:]
            )
            sends = FINAL_WORDS.search(re.sub(r"[_%+-]", " ", text)) or "formresponse" in text.lower()
            return FINAL if sends else NO_EFFECT
        if args.get("folder"):  # the brain looked: it is a folder, not a program
            return NO_EFFECT
        return {True: NO_EFFECT, False: UNDOABLE}.get(facts.was_running, UNSURE)
    if verb in ("type", "el_type"):
        return stricter(
            _edit(facts, typed=True),
            _return(facts, typed=True) if BREAKS & set(str(args.get("text", ""))) else NO_EFFECT,
        )
    if verb == "press":
        return _keys(args, facts)
    if verb == "hold" and str(args.get("key") or "mouse") != "mouse":
        keys = {str(k).lower() for k in args.get("keys") or [args["key"]]}
        # Shift or Cmd alone does nothing; the key pressed with it is checked with it.
        return NO_EFFECT if keys <= MODS else _keys({"keys": keys}, facts)
    if verb in ("click", "double", "el_press"):
        if verb != "el_press" and args.get("button", "left") == "right":
            return NO_EFFECT  # a context menu; choosing from it is its own action
        return _press(facts)
    return UNSURE  # drag, hold, release, copy (replaces the clipboard) and anything new


def _return(facts: Facts, typed: bool = False) -> str:
    if facts.search:
        return NO_EFFECT
    return _edit(facts, typed) if facts.editor else FINAL


def is_screenshot(args: Mapping[str, Any]) -> bool:
    return frozenset(str(k).lower() for k in args.get("keys") or ()) in SCREENSHOTS


def _keys(args: Mapping[str, Any], facts: Facts) -> str:
    keys = args.get("keys") or args.get("key") or ()
    keys = frozenset(str(k).lower() for k in (keys.split("+") if isinstance(keys, str) else keys))
    if not keys:
        return UNSURE
    if keys in SCREENSHOTS:
        return NO_EFFECT if args.get("said") else UNSURE
    if args.get("said") and (keys in SAID_VIEWS or (keys in SAID_IN_BROWSER and args.get("browser"))):
        return NO_EFFECT
    if len(keys) == 1 and keys <= SYSTEM_KEYS:
        return NO_EFFECT
    if keys in RETURNS:
        keys = frozenset({"return"})
    if keys in FINAL_CHORDS:
        return FINAL
    if keys in ({"shift", "delete"}, {"shift", "forwarddelete"}) and _role(facts.role) not in TEXT_ROLES:
        return FINAL  # past the Recycle Bin
    if keys & MOVE_KEYS and _role(facts.role) in VALUE_ROLES - TEXT_ROLES:
        return UNDOABLE if facts.captured else UNSURE  # moves a slider, picks another choice
    if facts.editor and keys in ({"cmd", "["}, {"cmd", "]"}):
        return _edit(facts)  # indents here; elsewhere it goes back and forward
    if keys <= QUIET_KEYS | {"shift"} or keys in QUIET_CHORDS:
        return NO_EFFECT
    if keys & {"return", "enter"}:
        return (
            FINAL if keys & (MODS - {"shift"}) else _return(facts) if _role(facts.role) in TEXT_ROLES else _press(facts)
        )
    if keys == {"space"} and _role(facts.role) not in TEXT_ROLES:
        return _press(facts)
    if keys <= {"space", "delete", "forwarddelete"}:
        return _edit(facts)
    return UNSURE


def _label(text: str) -> str:
    """The label as a person reads it: no invisible marks, one width, "SendNow"
    as two words."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return " ".join(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text).split())


def _disguised(label: str) -> bool:
    """One word that mixes alphabets that look alike, such as a Cyrillic S."""
    scripts = [{unicodedata.name(c, "?").split()[0] for c in w if c.isalpha()} for w in label.split()]
    return any(len(s & {"LATIN", "CYRILLIC", "GREEK"}) > 1 for s in scripts)


def _foreign(label: str) -> re.Match | None:
    return FOREIGN_FINAL.search(label) or PLAIN_FINAL.fullmatch(label)


def _acts(label: str) -> bool:
    """A short label with an acting word, or a longer one that starts with it.
    A headline that only mentions the word is still a link to read."""
    m = ACT_WORDS.search(label) or _foreign(label)
    return bool(ACT_PARTS.search(label) or (m and (len(label.split()) <= 4 or m.start() == 0)))


def _press(facts: Facts) -> str:
    role, label = _role(facts.role), _label(facts.label)
    if role in TEXT_ROLES:
        return NO_EFFECT  # only puts the cursor there, also in a box named "Reply"
    if FINAL_WORDS.search(label):
        # A long row is content that mentions the word, such as a mail about an order.
        return NO_EFFECT if role in CONTENT_ROLES and len(label.split()) > 4 else FINAL
    if role in PAGE_ROLES and (
        ACT_WORDS.fullmatch(label)
        or FOREIGN_FINAL.fullmatch(label)
        or PLAIN_FINAL.fullmatch(label)
        or ACT_PARTS.match(label)
        or _disguised(label)
    ):
        return UNSURE  # a page can make any text a button
    if role in SHOW_ROLES:
        return NO_EFFECT  # picks what is shown
    if role in VALUE_ROLES:
        # Switching a Like off again does not take back what others were told.
        tells = ACT_PARTS.search(label) or (TELLS_OTHERS.match(label) and len(label.split()) <= 3)
        return UNDOABLE if facts.captured and not tells else UNSURE
    if role != "link" and (_foreign(label) or ACT_PARTS.search(label)):
        return FINAL
    if label and SHOW_WORDS.match(label):
        return NO_EFFECT
    safe = role == "link" and label and not _acts(label) and not _disguised(label)
    return NO_EFFECT if safe else UNSURE


def presses(verb: str, args: Mapping[str, Any], facts: Facts) -> bool:
    """This line presses a control, with the mouse or a key, or drops something on it."""
    if verb in ("el_press", "drag") or verb in ("hold", "release") and str(args.get("key") or "mouse") in MOUSE:
        return True
    if verb in ("click", "double"):
        return args.get("button", "left") != "right"
    keys = args.get("keys") or args.get("key") or ()
    keys = {str(k).lower() for k in (keys.split("+") if isinstance(keys, str) else keys)}
    return (
        verb in ("press", "hold") and bool(keys & {"return", "enter", "space"}) and _role(facts.role) not in TEXT_ROLES
    )


def needs_hand(klass: str, verb: str, args: Mapping[str, Any], facts: Facts) -> bool:
    """Only a click or a key press may say yes: it is final, or it presses
    something the rules do not know, in whatever language it is written."""
    return klass == FINAL or (klass == UNSURE and presses(verb, args, facts))


def unread(label: str) -> bool:
    """A name with letters outside A to Z: the lists above are mostly English,
    so not finding it there says nothing. Also when there is no name."""
    label = _label(label)
    return not any(c.isalpha() for c in label) or any(c.isalpha() and not c.isascii() for c in label)


def must_ask(klass: str) -> bool:
    return klass in (UNSURE, FINAL)
