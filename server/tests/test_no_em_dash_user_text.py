"""Guard: no em dash (U+2014) in user-visible text.

The owner asked for every em dash to be removed from the apps ("I shouldn't
even see one"). This test scans string literals that can reach a user:

* android/app/src/main: Kotlin string literals and res/**/strings*.xml values
* ios/Hey: Swift string literals and the permission strings in project.yml
* android/app/src/main/res: text outside <!-- --> comments in every .xml
* server/app: Python string literals
* server/web: the built web app (index.html, sw.js, manifest, assets/*.js and
  *.css). The bundle is generated and minified, so it gets a plain search.

Comments are skipped (// and nested /* */ in Kotlin/Swift, # in Python), and
so are Python docstrings and literals inside logging calls (log.info(...),
Log.d(...), NSLog(...) and similar), since nobody sees those in the app.

A literal that is not text at all (a parser's separator set, say) can be kept
by putting the marker  em-dash-ok  in a comment on the same line. Better still,
write it as an escape ("\u2014"), which this scan does not count.

It fails with a file:line list of every em dash it finds.
"""
from __future__ import annotations

import io
import tokenize
from pathlib import Path

import pytest

EM = "\u2014"
ROOT = Path(__file__).resolve().parents[2]

_LOG_METHODS = {"v", "d", "i", "w", "e", "wtf", "debug", "info", "warning", "warn",
                "error", "exception", "critical", "notice", "fault", "trace",
                "log", "verbose"}


_OPENER = {"}": "{", ")": "("}

# Console-only output on the phones (Xcode / logcat), never shown in the UI.
# Python print() is NOT here: the server tools print to the owner's console.
_CONSOLE = {"kotlin": {"println", "print"}, "swift": {"print", "debugPrint", "NSLog", "os_log", "dump"},
            "python": set()}


def _is_log_call(name: str, lang: str) -> bool:
    """`name` is the dotted callee, e.g. 'log.info', 'Log.d', 'NSLog'."""
    if not name:
        return False
    parts = name.strip(".").split(".")
    if parts[-1] in _CONSOLE.get(lang, set()) and len(parts) == 1:
        return True
    if parts[-1] in ("NSLog", "os_log"):
        return True
    if len(parts) >= 2 and parts[-1] in _LOG_METHODS:
        owner = parts[-2]
        low = owner.lower().lstrip("_")
        return low in ("log", "logging", "timber") or low.endswith("logger")
    return False


# --------------------------------------------------------------------------
# Kotlin / Swift: a small hand-written lexer.
# --------------------------------------------------------------------------

def scan_c_like(text: str, lang: str) -> list[int]:
    """Return line numbers where an em dash sits inside a string literal.

    Handles // and nested /* */ comments, "..." and \"\"\"...\"\"\" strings,
    escapes, Kotlin `${ ... }` and Swift `\\( ... )` interpolation (the code
    inside is lexed again, so a nested string is still a string), Kotlin
    char literals, and skips literals inside logging calls.
    """
    hits: list[int] = []
    i, n, line = 0, len(text), 1
    # Stack of frames. A code frame is ("code", closer, depth); a string frame
    # is ("str", triple).
    stack: list[tuple] = [("code", None, 0)]
    # Paren stack for code frames: each entry True if it opened a log call.
    parens: list[bool] = []
    ident = ""  # dotted identifier immediately before the current position

    def in_log() -> bool:
        return any(parens)

    while i < n:
        c = text[i]
        top = stack[-1]
        if c == "\n":
            line += 1
        if top[0] == "str":
            triple = top[1]
            if c == "\\":
                nxt = text[i + 1] if i + 1 < n else ""
                if lang == "swift" and nxt == "(":
                    stack.append(("code", ")", 0))
                    i += 2
                    continue
                if nxt == "\n":
                    line += 1
                i += 2
                continue
            if lang == "kotlin" and c == "$" and i + 1 < n and text[i + 1] == "{":
                stack.append(("code", "}", 0))
                i += 2
                continue
            if triple and text.startswith('"""', i):
                stack.pop()
                i += 3
                continue
            if not triple and c == '"':
                stack.pop()
                i += 1
                continue
            if not triple and c == "\n":  # unterminated; recover
                stack.pop()
            if c == EM and not in_log():
                hits.append(line)
            i += 1
            continue

        # code frame
        _, closer, depth = top
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            d, i = 1, i + 2
            while i < n and d:
                if text.startswith("/*", i):
                    d, i = d + 1, i + 2
                elif text.startswith("*/", i):
                    d, i = d - 1, i + 2
                else:
                    if text[i] == "\n":
                        line += 1
                    i += 1
            continue
        if text.startswith('"""', i):
            stack.append(("str", True))
            ident = ""
            i += 3
            continue
        if c == '"':
            stack.append(("str", False))
            ident = ""
            i += 1
            continue
        if lang == "kotlin" and c == "'":
            # char literal: '\u2014' or '—'
            j = i + 1
            while j < n and text[j] != "'" and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            if EM in text[i:j] and not in_log():
                hits.append(line)
            i = j + 1
            continue
        if closer and c == closer and depth == 0:
            stack.pop()
            i += 1
            continue
        if c in "({[":
            if c == "(":
                parens.append(_is_log_call(ident, lang))
            if closer and c == _OPENER[closer]:
                stack[-1] = ("code", closer, depth + 1)
            ident = ""
            i += 1
            continue
        if c in ")}]":
            if c == ")" and parens:
                parens.pop()
            if closer and c == closer:
                stack[-1] = ("code", closer, depth - 1)
            ident = ""
            i += 1
            continue
        if c.isalnum() or c in "_.":
            ident += c
            i += 1
            continue
        if c in " \t\r\n" and ident:
            # allow `Log .d (` style gaps; keep ident until a non-space char
            i += 1
            continue
        ident = ""
        i += 1
    return hits


# --------------------------------------------------------------------------
# Python: use the real tokenizer.
# --------------------------------------------------------------------------

_STRING_TYPES = {tokenize.STRING}
_FSTRING_PARTS = {getattr(tokenize, n) for n in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END",
                                                   "TSTRING_START", "TSTRING_MIDDLE", "TSTRING_END")
                  if hasattr(tokenize, n)}


def scan_python(text: str) -> list[int]:
    hits: list[int] = []
    toks = list(tokenize.generate_tokens(io.StringIO(text).readline))
    parens: list[bool] = []
    names: list[str] = []
    dotted: list[str] = []
    prev_sig = None  # previous significant token (not NL/COMMENT/INDENT)
    for idx, tok in enumerate(toks):
        tt, s = tok.type, tok.string
        if tt == tokenize.OP and s in "([{":
            parens.append(s == "(" and _is_log_call(".".join(dotted), "python"))
            names.append(dotted[-1] if dotted else "")
            dotted = []
        elif tt == tokenize.OP and s in ")]}":
            if parens:
                parens.pop()
            # keep the callee so `logging.getLogger(x).warning(...)` chains
            dotted = [names.pop()] if names else []
        elif tt == tokenize.NAME:
            if prev_sig is not None and prev_sig.type == tokenize.OP and prev_sig.string == ".":
                dotted.append(s)
            else:
                dotted = [s]
        elif tt == tokenize.OP and s == ".":
            pass
        elif tt in _STRING_TYPES or tt in _FSTRING_PARTS:
            dotted = []
            if EM in s and not any(parens) and not _is_docstring(toks, idx):
                for k in range(s.count("\n") + 1):
                    if EM in s.split("\n")[k]:
                        hits.append(tok.start[0] + k)
        elif tt not in (tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT,
                        tokenize.INDENT, tokenize.DEDENT):
            dotted = []
        if tt not in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
            prev_sig = tok
    return sorted(set(hits))


def _is_docstring(toks, idx) -> bool:
    """A plain STRING that is a whole expression statement (module, class or
    function docstring, or a bare string used as a comment)."""
    if toks[idx].type != tokenize.STRING:
        return False
    j = idx - 1
    while j >= 0 and toks[j].type in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT,
                                      tokenize.DEDENT, tokenize.STRING):
        if toks[j].type == tokenize.STRING:
            pass  # implicit concatenation of bare strings
        j -= 1
    # Only a string that starts a statement (after a NEWLINE, an INDENT or the start of the file). A one-line
    # `def f(): "doc"` is not recognised, which errs on the side of flagging it.
    before_ok = j < 0 or toks[j].type == tokenize.NEWLINE
    k = idx + 1
    while k < len(toks) and toks[k].type in (tokenize.NL, tokenize.COMMENT, tokenize.STRING):
        k += 1
    after_ok = k >= len(toks) or toks[k].type in (tokenize.NEWLINE, tokenize.ENDMARKER)
    return before_ok and after_ok



# --------------------------------------------------------------------------
# XML / YAML
# --------------------------------------------------------------------------

def scan_xml(text: str) -> list[int]:
    out = []
    in_comment = False
    for no, raw in enumerate(text.splitlines(), 1):
        s = raw
        visible = ""
        while s:
            if in_comment:
                end = s.find("-->")
                if end < 0:
                    s = ""
                else:
                    in_comment, s = False, s[end + 3:]
            else:
                st = s.find("<!--")
                if st < 0:
                    visible += s
                    s = ""
                else:
                    visible += s[:st]
                    in_comment, s = True, s[st + 4:]
        if EM in visible or "&#8212;" in visible or "&mdash;" in visible or "\\u2014" in visible:
            out.append(no)
    return out


def scan_yaml(text: str) -> list[int]:
    out = []
    for no, raw in enumerate(text.splitlines(), 1):
        stripped = raw.lstrip()
        if stripped.startswith("#"):
            continue
        # A '#' after whitespace and outside quotes starts a comment.
        body, quote = [], None
        for k, ch in enumerate(raw):
            if quote:
                if ch == quote and not (quote == '"' and k and raw[k - 1] == "\\"):
                    quote = None
            elif ch in "\"'":
                quote = ch
            elif ch == "#" and (k == 0 or raw[k - 1] in " \t"):
                break
            body.append(ch)
        if EM in "".join(body):
            out.append(no)
    return out


# --------------------------------------------------------------------------

def _files():
    android = ROOT / "android" / "app" / "src" / "main"
    ios = ROOT / "ios" / "Hey"
    server = ROOT / "server" / "app"
    if android.is_dir():
        for p in sorted(android.rglob("*.kt")):
            yield p, "kotlin"
        for p in sorted((android / "res").rglob("*.xml")):
            yield p, "xml"
    if ios.is_dir():
        for p in sorted(ios.rglob("*.swift")):
            yield p, "swift"
    for p in sorted(set((ROOT / "ios").glob("project.yml")) | set(ios.rglob("project.yml") if ios.is_dir() else [])):
        yield p, "yaml"
    if server.is_dir():
        for p in sorted(server.rglob("*.py")):
            yield p, "python"
    web = ROOT / "server" / "web"
    if web.is_dir():
        for p in sorted([*web.glob("*.html"), *web.glob("*.js"), *web.glob("*.webmanifest"),
                         *(web / "assets").glob("*.js"), *(web / "assets").glob("*.css")]):
            yield p, "raw"


def find_em_dashes() -> list[str]:
    found = []
    for path, kind in _files():
        text = path.read_text(encoding="utf-8", errors="replace")
        if EM not in text and "&#8212;" not in text and "&mdash;" not in text and "\\u2014" not in text:
            continue
        if kind == "python":
            lines = scan_python(text)
        elif kind == "xml":
            lines = scan_xml(text)
        elif kind == "yaml":
            lines = scan_yaml(text)
        elif kind == "raw":
            lines = [no for no, ln in enumerate(text.splitlines(), 1)
                     if EM in ln or "&mdash;" in ln or "&#8212;" in ln]
        else:
            lines = scan_c_like(text, kind)
        src = text.splitlines()
        lines = [ln for ln in lines if ln > len(src) or "em-dash-ok" not in src[ln - 1]]
        rel = path.relative_to(ROOT)
        found += [f"{rel}:{ln}" for ln in lines]
    return found


# --- self-checks for the tokenizer (always hard) ---------------------------

def test_tokenizer_kotlin():
    src = (
        '// a — comment\n'
        '/* block — /* nested — */ still — */\n'
        'val a = "ok"\n'
        'val b = "bad — here"\n'
        'Log.d(TAG, "log — fine")\n'
        'val c = "x ${ if (y) "inner — bad" else "z" } y"\n'
        'val d = """\n  raw — bad\n"""\n'
        "val e = '—'\n"
        'Text("a, b") // trailing — comment\n'
    )
    assert scan_c_like(src, "kotlin") == [4, 6, 8, 10]


def test_tokenizer_swift():
    src = (
        '/// doc — comment\n'
        'let a = "fine \\(x) ok"\n'
        'let b = "bad \\(f("in — str")) x"\n'
        'NSLog("log — fine")\n'
        'logger.info("log — fine")\n'
        'Text("Hey — there")\n'
    )
    assert scan_c_like(src, "swift") == [3, 6]


def test_tokenizer_python():
    src = (
        '"""Module — doc."""\n'
        '# comment — here\n'
        'def f():\n'
        '    """Doc — string."""\n'
        '    log.info("log — %s", x)\n'
        '    logging.getLogger(__name__).warning("x — y")\n'
        '    raise HTTPException(400, "Bad — request")\n'
        '    return f"hi — {x}"\n'
        'MSG = {"a": "one — two"}\n'
        'pick = lambda: "lambda — text"\n'
        'class C:\n'
        '    """Class — doc."""\n'
        '    X = ("a"\n'
        '         "b — c")\n'
    )
    assert scan_python(src) == [7, 8, 9, 10, 14]


def test_tokenizer_xml_yaml():
    assert scan_xml('<!-- — -->\n<string name="a">A — B</string>\n') == [2]
    assert scan_yaml('# note — x\nNSCameraUsageDescription: "Hey — camera"\n'
                     'URL: ""   # e.g. https://x — required\n'
                     "K: 'a # b — c'  # tail — note\n") == [2, 4]


def test_no_em_dash_in_user_visible_text():
    found = find_em_dashes()
    assert not found, "Em dash (\u2014) in user-visible text:\n  " + "\n  ".join(found)
