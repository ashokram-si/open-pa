"""Shell text the deny patterns in gate.py miss, reported against Freefall.

This only ever adds a deny or an ask. It works in two steps: write a hidden
command the plain way, so gate.py's own patterns see it (`$x = Remove-Item`,
`for %f in (*) do del %f`, `rm$@ -rf`), and list the commands those patterns
do not name (`find -delete`, `robocopy /mir`, `icacls /deny`).

What destroys data is denied. What a person may well want and can put back
(stopping a service, changing permissions, overwriting one file) asks, also
with confirmations off.

Freefall issues 3083 to 3105, 3205, 3206 and 2738. The patterns follow the
Freefall pull requests by their reporters; see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import re

DESTRUCTIVE_REASON = "dangerous shell text"
ASK_REASON = "changes services, permissions or a file's whole content"

_FETCH = re.compile(r"\b(?:curl|wget)\b", re.I)
# Expands to nothing in a shell started without arguments: rm$@ is rm.
_EMPTY = re.compile(r"\$[@*]|\$\{[@*]\}|``")
_QUOTED_PAREN = re.compile(r"""'[()]'|["][()]["]""")
_INNER_SUBSTITUTION = re.compile(r"\$\([^()\r\n`]*+\)")

# Other programs that fetch a URL, and other shells, named as the patterns in
# gate.py know them (Freefall PR 1863).
_OTHER_FETCH = re.compile(r"(?<![\w.-])(?:wget2|curlie|xhs?|https?|aria2c)(?=\s)", re.I | re.A)
_OTHER_SHELL = re.compile(
    r"((?:^|[|;&(]|\bxargs|\bsudo|\benv|\bexec|\bnohup)\s*(?:[^\s|;&()<>`'\"/]*+/)*+)"
    r"(?:r?bash|r?ksh|oksh|lksh|pdksh|osh|ysh|hush|xonsh|elvish|nu|nushell)(?=\s|$|[;&|)])",
    re.I | re.M | re.A,
)
# An interpreter's options that carry a value hid that it reads its program
# from stdin: `| python3 -X utf8`, `| node --max-old-space-size=100`,
# `| osascript -l JavaScript` (Freefall PRs 1854 and 1859).
_INTERPRETER = re.compile(
    r"(?<![\w.-])(?:(pythonw?[\d.]*|pyw?)|(perl[\d.]*|ruby)|(node(?:js)?)|(php[\d.]*)|(osascript))(?:\.exe)?(?=\s)",
    re.I | re.A,
)
_LONG_VALUE = r"\s+--(?!eval|print|command)[\w-]+=[^\s;&|()]+"
_VALUE_OPTIONS = tuple(
    re.compile(rf"(?:{_LONG_VALUE}|{own})", re.I | re.A)
    for own in (
        r"\s+-(?:[wx]\s+|\d[\d.]*(?:-\d+)?(?=\s|$))(?:(?<=\s)[^\s;&|()-][^\s;&|()]*)?",
        r"\s+-(?-i:[IrE])\s+[^\s;&|()-][^\s;&|()]*",
        r"\s+(?:-r|--(?:require|import|loader))\s+[^\s;&|()-][^\s;&|()]*",
        r"\s+-[dcz]\s+[^\s;&|()-][^\s;&|()]*",
        r"\s+-l\s+[^\s;&|()-][^\s;&|()]*",
    )
)
_FLAG = re.compile(r"\s+--?(?![cemrp](?:\s|$))[\w.-]+(?=\s|$|[;&|)])", re.I | re.A)

_AT = r"(?:^|[;&|(`\s/])"
UNIX_DENY = re.compile(
    # dd reads its options in any order.
    rf"{_AT}dd\s(?:(?!\bdd\b)[^;&|\r\n])*?\b(?:if|of)="
    rf"|{_AT}(?:mke2fs|mkdosfs|mkntfs|mkswap|blkdiscard)\s"
    rf"|{_AT}wipefs\s(?:(?!\bwipefs\b)[^;&|\r\n])*?(?<=\s)(?:-[a-z]*a|--all\b)"
    r"|\bdiskutil\s+(?:secureerase|zerodisk|randomdisk|reformat|partitiondisk|apfs\s+delete)"
    rf"|{_AT}find\s(?:(?!\bfind\b)[^;&|\r\n])*?\s(?:-delete(?=\s|$|[;&|)])|-(?:exec|execdir|ok)\s+(?:/\S*/)?(?:rm|shred)\b)"
    r"|\beval\s+[\"']?(?:\$\s*\(|`)[^)`\r\n]*\bbase64\b"
    # The piped fetch read as a program through a redirection.
    r"|\b(?:curl|wget)\b(?:(?!\b(?:curl|wget)\b)[^\r\n])*?\|\s*(?:\S*/)?"
    r"(?:python[0-9.]*|perl[0-9.]*|ruby|node(?:js)?|php[0-9.]*|osascript|pwsh|powershell)\s*"
    r"(?:[0-9]?<\s*/(?:dev/stdin|dev/fd/0|proc/self/fd/0)|[0-9]?<&\s*0|(?:<\s*)?<\s*\(\s*cat\s*\))"
    # The whole disk or a system folder: permissions, contents, moved away.
    rf"|{_AT}(?:chmod|chown|chgrp)\s+(?:-\S+\s+)*(?:-[a-z]*r[a-z]*|--recursive)\s+(?:-\S+\s+)*\S+\s+"
    r"(?:/|~|\$home|/(?:etc|usr|bin|sbin|var|lib|system|library|applications|users|home|private|opt)/?)[*]?(?=\s|$|[;&|)])"
    rf"|{_AT}truncate\s(?:(?!\btruncate\b)[^;&|\r\n])*?(?<=\s)/(?:etc|usr|bin|sbin|var|lib|system|library|private|dev)/"
    rf"|{_AT}mv\s+(?:-\S+\s+)*(?:/|~|\$home|/(?:etc|usr|bin|sbin|var|lib|system|library|applications|users|home|private)/?)[*]?\s",
    re.I | re.M,
)

# Between a shell and the command it runs.
_WIN_AT = (
    r"(?:^|[;&|({'\"\r\n]|\b(?:cmd|powershell|pwsh)(?:\.exe)?[\"']?(?:\s+[-/][\w:]+)*\s+|\b(?:start|call)\s+)"
    r"\s*+[@'\"]?(?:[^\s;&|(){}<>'\":]*[\\/])?"
)
# What deletes or ends something, one list for two command positions: the one
# above and the one of WINDOWS_DENY_MORE in gate.py. No blanks, since that
# pattern is compiled with re.X. Short aliases are also words, so they need an
# argument that is a path or a switch.
WINDOWS_DATA_LOSS = (
    r"spps(?:\.exe)?\s"
    r"|cipher(?:\.exe)?[\"']?\s+/w"
    r"|kill(?:\.exe)?\s+(?:-(?:id|name|inputobject|force|f)\b|\d+\s*(?:$|[;&|)'\"\r\n]))"
    r"|remove-itemproperty\b"
    r"|clear-(?:content|item|itemproperty|recyclebin)\b"
    r"|(?:rp|clp|clc|cli)(?=\s++[\"']?(?:-\w|[a-z]++:|[\\/.$%~*]|[\w*?-]++\.\w))"
    r"|robocopy(?:\.exe)?[\"']?\s[^;&|\r\n]*?\s/(?:mir|purge|move?)\b"
    r"|wmic(?:\.exe)?[\"']?\s[^;&|\r\n]*?\b(?:delete\b|call\s++[\"']?(?:terminate|uninstall|delete|reboot|shutdown|win32shutdown)\b)"
)
WINDOWS_DENY = re.compile(rf"{_WIN_AT}(?:{WINDOWS_DATA_LOSS})", re.I | re.M)
WINDOWS_ASK = re.compile(
    rf"{_WIN_AT}(?:"
    r"(?:stop|restart|suspend|remove|set)-service\b|spsv\s"
    r"|sc(?:\.exe)?\s+(?:['\"]?\\\\[^\s'\"]+['\"]?\s+)?(?:stop|pause|config)\s"
    r"|net1?(?:\.exe)?\s+(?:stop|pause)\s"
    r"|wmic(?:\.exe)?\s[^;&|\r\n]*?\bcall\s+(?:stopservice|pauseservice|changestartmode)\b"
    r"|set-content\b"
    r"|takeown(?:\.exe)?\s+/"
    r"|icacls(?:\.exe)?\s[^;&|\r\n]*?\s/(?:deny|remove|reset|setowner|grant|restore|setintegritylevel|inheritance:r)\b"
    r")",
    re.I | re.M,
)

_PS_CONCAT = re.compile(r"""'\s*\+\s*'|["]\s*\+\s*["]""")
_PS_GET_COMMAND = re.compile(r"&\s*\(\s*(?:get-command|gcm)\s+(?:-name\s+)?['\"]?([\w-]+)['\"]?\s*\)", re.I)
_PS_ASSIGN = re.compile(r"\$(?:\{[^\r\n{}]+\}|[\w:]+)\s*=(?!=)\s*")
# `& $name` or `& (...)` runs a command whose name is built in the text. Only
# then is a joined or assigned string more than data.
_PS_CALLS_NAME = re.compile(r"&\s*[($]")
_CMD_FOR = re.compile(r"\bfor\s+(?:/\w\s+)?(?:[^\s%;&|]+\s+)?%{1,2}\w\s[^;&|\r\n]*?\bdo\s+", re.I)
_CMD_IF = re.compile(
    r"\bif\s+(?:/i\s+)?(?:not\s+)?(?:exist\s+(?:\"[^\"\r\n]*\"|\S+)|defined\s+\w+|errorlevel\s+\d+|[^\s=]+==[^\s;&|]+"
    r"|\S+\s+(?:equ|neq|lss|leq|gtr|geq)\s+\S+)\s+",
    re.I,
)
_QUOTED_EXE = re.compile(
    r"""(?:"[^"'\r\n]*[\\/](?=[^"'\r\n]*")|'[^"'\r\n]*[\\/](?=[^"'\r\n]*'))([\w-]+(?:\.exe|\.com)?)["']"""
)
_DOUBLE_DASH = re.compile(r"(?<=\s)--(?=[a-z])", re.I)

# Exported to the Rust gate (clients/brain/gate/src/pypatterns.rs, more_shell.rs).
PATTERNS = (
    "_FETCH", "_EMPTY", "_QUOTED_PAREN", "_INNER_SUBSTITUTION", "_OTHER_FETCH", "_OTHER_SHELL", "_INTERPRETER",
    "_VALUE_OPTIONS", "_FLAG", "UNIX_DENY", "WINDOWS_DENY", "WINDOWS_ASK", "_PS_CONCAT", "_PS_GET_COMMAND",
    "_PS_ASSIGN", "_PS_CALLS_NAME", "_CMD_FOR", "_CMD_IF", "_QUOTED_EXE", "_DOUBLE_DASH",
)  # fmt: skip


def _bare_interpreters(text: str) -> str:
    """`text` with each interpreter's valued options left out, so what comes
    next (nothing, `-`, or a script file) is seen."""
    out: list[str] = []
    at = 0
    for m in _INTERPRETER.finditer(text):
        if m.start() < at:
            continue
        name = "python3" if m[1] else m[0].lower().removesuffix(".exe")
        out += [text[at : m.start()], name]
        at = m.end()
        valued = _VALUE_OPTIONS[(m.lastindex or 1) - 1]
        while option := valued.match(text, at) or _FLAG.match(text, at):
            if valued.match(text, at) is None:
                out.append(option[0])
            at = option.end()
    return "".join([*out, text[at:]])


def plain_unix(text: str) -> str:
    """`text` without what expands to nothing: `$@`, an empty substitution,
    and an inner $(...) that fetches nothing, which hid what follows it from
    a pattern that stops at the first closing bracket."""
    out = _QUOTED_PAREN.sub("", _EMPTY.sub("", text))
    fetched = _OTHER_FETCH.sub("curl", out)
    if _FETCH.search(fetched):
        out = _bare_interpreters(_OTHER_SHELL.sub(r"\1sh", fetched))
    for _ in range(4):
        new = _INNER_SUBSTITUTION.sub(lambda m: m[0] if _FETCH.search(m[0]) else "", out)
        if new == out:
            break
        out = new
    return out


def plain_windows(text: str) -> str:
    """`text` with each command written where the deny patterns look for one."""
    calls = bool(_PS_CALLS_NAME.search(text))
    out = _PS_CONCAT.sub("", text) if calls else text
    out = _PS_GET_COMMAND.sub(r"; \1", out)
    out = _QUOTED_EXE.sub(r"\1", out)
    out = _PS_ASSIGN.sub(lambda m: "; " if calls or out[m.end() : m.end() + 1] not in ("'", '"') else m[0], out)
    out = _CMD_FOR.sub("; ", out)
    out = _CMD_IF.sub("; ", out)
    return _DOUBLE_DASH.sub("-", out)


def unix_denies(plain: str) -> bool:
    return bool(UNIX_DENY.search(plain))


def windows_denies(text: str) -> bool:
    return bool(WINDOWS_DENY.search(text))


def windows_asks(text: str) -> bool:
    return bool(WINDOWS_ASK.search(text))
