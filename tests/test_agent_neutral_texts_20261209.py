"""Agent-neutral interface texts (2026-12-09): the shipped interface never says she / her / hers / herself about the
on-screen agent, and never lets an unresolved name token ({A}) reach a person.

Why: the agent can be any persona or avatar, so a text that says "her" is wrong for a man, an animal or a custom
visage. A wording sweep removed the pronouns; this guard keeps them out. It builds on
tests/test_wall_qt_menu_v2_20261204.py::test_no_token_and_no_pronoun_in_any_text_the_glass_can_show, which needs PySide6
and walks only part of the glass. This file reads FILES (static extraction): no toolkit, no display, no network, no
running service.

What is read (see SURFACES): the text nodes and the title / placeholder / aria-label / alt / value attributes of the
pages, the string literals of their inline scripts and of the .js files, the string VALUES of the two panel JSON files,
and the string constants of the Python files that draw or serve texts (docstrings and logging-only strings left out).

The convention being guarded:
  * Qt glass texts carry the token {A}; _A() / _agent_name() / key_tip() put the worn agent's name in. A raw {A}
    must never reach the screen.
  * Server-side texts format the name in (_who()) or pass through crissa_home.agent_text / agent_tree.
  * Pages and the JSON they draw ship the literal name "Crissa"; a page filter swaps it for the worn name.

Exceptions are listed by exact string, per file, with a reason (ALLOWLIST). Debt that is real but not yet fixed is in
KNOWN_UNSWEPT so the test passes today and the debt stays visible. Files not swept yet are in NOT_YET_SWEPT.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
import types
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

PRONOUN = re.compile(r"\b(she|her|hers|herself)\b", re.IGNORECASE)
TOKEN = re.compile(r"\{A\}|\{agent\}|\{worn_agent\}")

ATTRS = ("title", "placeholder", "aria-label", "alt", "value")
LOG_NAMES = {"log", "_log", "lg", "note", "print"}

# --------------------------------------------------------------------------------------------------------------------
# What is scanned.
# --------------------------------------------------------------------------------------------------------------------
PAGES = [
    "display/crissa-wall.html",
    "display/crissa-init.html",
    "display/crissa-render.html",
    "display/crissa-panel.html",
    "display/phone-app/index.html",
]
# The house's twin panel page is swept only where it must match the kit panel page: the update block
# (tests/test_kit_update_20261128.py::test_both_panel_pages_carry_the_same_block_and_the_server_routes cuts
# <section class="update" ...> up to </section> and compares; its script, marked "UPDATE BUTTON", is "the same script
# on both panel pages"). The rest of that page is a house page and is not guarded.
TWIN_PAGE = "display/voiceonly-panel.html"
JS_FILES = [
    "display/crissa-panel-v2.js",
    "display/crissa-panel-brain.js",
    "display/crissa-panel-krew-models.js",
    "display/phone-app/app.js",
]
JSON_FILES = ["config/crissa-panel-v2.json", "config/crissa-panel-brain.json", "config/crissa-panel.json"]
# Glass files: texts carry {A}; the file's own resolver must remove it (test_glass_tokens_are_resolved).
GLASS_PY = ["lib/wall_qt_menu_v2.py", "lib/wall_qt_menu.py", "lib/wall_qt_black.py"]
PY_FILES = GLASS_PY + [
    "lib/crissa_menu.py",
    "lib/crissa_menu_v2.py",
    "lib/crissa_lipsync.py",
    "lib/crissa_wall_key.py",
    "lib/crissa_face.py",      # swept in build 28 (E2)
    "lib/crissa_build.py",
    "lib/crissa_procs.py",
    "lib/crissa_talk.py",
    "lib/crissa_init.py",      # swept in build 28 (E2 remainder)
    "lib/crissa_window.py",    # swept in build 28 (E2 remainder)
]

# Deliberately outside the guard for now: their texts are not swept yet. They are NOT scanned. The list exists so a
# file cannot vanish or be renamed unnoticed (test_not_yet_swept_files_exist); when one is swept, move it to PY_FILES.
NOT_YET_SWEPT: list[str] = []

# --------------------------------------------------------------------------------------------------------------------
# Allowlist: path -> exact strings that are allowed to match. Each needs a reason. Never a regex, never a line number.
# --------------------------------------------------------------------------------------------------------------------
ALLOWLIST: dict[str, list[str]] = {
    # the Control Panel's area id for the avatar tab (a.id === "her" in display/crissa-panel.html); an id, never shown
    "config/crissa-panel.json": ["her"],
    # The page filter's own source (it rewrites pronouns for a he/she/they agent): the defaults it falls back to.
    "display/crissa-wall.html": ["she", "her"],        # "she"/"her": the filter's default subject / object+possessive
    "display/crissa-panel.html": [
        "she",                                         # the filter's default subject (same filter, pinned byte for byte)
        "her",                                         # the filter's default object, and the id of the "her" avatar tab (a.id === "her")
    ],
    "display/crissa-init.html": [
        "she",                                         # the filter's default subject
        "her",                                         # the filter's default object, and the voice-style id ["her", "Crissa's voice"]
        "op-her-voice",                                # a DOM id
        "#op-her-voice button",                        # a CSS selector for that id
    ],
    "display/crissa-render.html": ["her"],             # the DOM id of the agent's picture box: $("her")
    "lib/crissa_init.py": [
        "her-prints.json",     # the ear's own file name (crissa_ear.her_prints), never shown
        "not hers",            # a status code of the IDs run's page close ('closed' | 'kept' | 'off' | 'not hers' | 'none')
    ],
    "lib/crissa_lipsync.py": [
        # The three pieces of the lip-sync report's "log" line. rep["log"] is only ever printed by Setup
        # ("[init] ..." in lib/crissa_init.py, console only); the person's own text is rep["line"], which says _who().
        # A logging filter by call name cannot see it: the string is built into a dict and printed far away.
        "her voice reached the microphone %s ms after it was played, on %d of %d lines; her mouth assumes %s ms",
        "; her picture reached the glass %s ms after it was picked (%s)",
        "; slow path: %s ms in total is past the %d ms her lines carry",
    ],
}

# --------------------------------------------------------------------------------------------------------------------
# Known debt: a real pronoun that can reach a person, found in a swept file. Same shape as ALLOWLIST. Fix the source,
# then delete the entry (test_allowlist_entries_are_live fails once the string is gone, so the list cannot rot).
# --------------------------------------------------------------------------------------------------------------------
KNOWN_UNSWEPT: dict[str, list[str]] = {
    # Empty on purpose. A pronoun that reaches a person and cannot be fixed in the same change goes here, with its
    # file:line and why, so the test passes and the debt stays visible. (The one entry this list was written with,
    # the kill-search refusal text of the menu's way back to the desk, was fixed in the same wording change.)
}


# --------------------------------------------------------------------------------------------------------------------
# Extraction helpers. Each takes text or a path, so the self-tests can aim them at a tmp_path file.
# --------------------------------------------------------------------------------------------------------------------
class _Page(HTMLParser):
    """Collects text nodes, the user-visible attributes and the <script> bodies (style bodies and comments dropped)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts: list[str] = []
        self.attrs: list[str] = []
        self.scripts: list[str] = []
        self._in: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ATTRS and v:
                self.attrs.append(v)
        if tag in ("script", "style"):
            self._in, self._buf = tag, []

    def handle_startendtag(self, tag, attrs):
        for k, v in attrs:
            if k in ATTRS and v:
                self.attrs.append(v)

    def handle_endtag(self, tag):
        if tag == self._in:
            if tag == "script":
                self.scripts.append("".join(self._buf))
            self._in = None

    def handle_data(self, data):
        if self._in:
            self._buf.append(data)
        elif data.strip():
            self.texts.append(" ".join(data.split()))


def parse_html(html: str) -> _Page:
    p = _Page()
    p.feed(html)
    p.close()
    return p


_REGEX_AFTER_WORD = {"return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "else", "do", "instanceof"}
_REGEX_AFTER_CHAR = set("(,=:[!&|?{};+-*%<>~^")


def js_strings(src: str) -> list[str]:
    """String literals of JavaScript source: '...', "..." and `...` (static parts of a template; the code inside
    ${...} is scanned as code). Skips // and /* */ comments and regex literals (a regex is guessed from the previous
    token: it follows an operator, an opening bracket, a keyword or the start)."""
    out: list[str] = []
    n = len(src)

    def scan(i: int, stop_at_brace: bool) -> int:
        depth = 0
        prev = ""          # previous significant char
        word = ""          # previous identifier, when prev is a letter
        while i < n:
            c = src[i]
            if c in " \t\r\n":
                i += 1
                continue
            if c == "/" and src[i + 1:i + 2] == "/":
                j = src.find("\n", i)
                i = n if j < 0 else j
                continue
            if c == "/" and src[i + 1:i + 2] == "*":
                j = src.find("*/", i + 2)
                i = n if j < 0 else j + 2
                continue
            if c == "/":
                if prev == "" or prev in _REGEX_AFTER_CHAR or (word in _REGEX_AFTER_WORD and (prev.isalpha() or prev == "_")):
                    i += 1
                    in_class = False
                    while i < n:
                        d = src[i]
                        if d == "\\":
                            i += 2
                            continue
                        if d == "\n":
                            break
                        if d == "[":
                            in_class = True
                        elif d == "]":
                            in_class = False
                        elif d == "/" and not in_class:
                            i += 1
                            break
                        i += 1
                    while i < n and (src[i].isalpha()):
                        i += 1          # flags
                    prev, word = ")", ""
                    continue
                prev, word = "/", ""
                i += 1
                continue
            if c in "'\"":
                j, buf = i + 1, []
                while j < n and src[j] != c and src[j] != "\n":
                    if src[j] == "\\" and j + 1 < n:
                        e = src[j + 1]
                        buf.append({"n": " ", "t": " "}.get(e, e))
                        j += 2
                        continue
                    buf.append(src[j])
                    j += 1
                out.append("".join(buf))
                i, prev, word = j + 1, '"', ""
                continue
            if c == "`":
                j, buf = i + 1, []
                while j < n and src[j] != "`":
                    if src[j] == "\\" and j + 1 < n:
                        buf.append(src[j + 1])
                        j += 2
                        continue
                    if src[j] == "$" and src[j + 1:j + 2] == "{":
                        out.append("".join(buf))
                        buf = []
                        j = scan(j + 2, True)
                        continue
                    buf.append(src[j])
                    j += 1
                out.append("".join(buf))
                i, prev, word = j + 1, '"', ""
                continue
            if stop_at_brace:
                if c == "{":
                    depth += 1
                elif c == "}":
                    if depth == 0:
                        return i + 1
                    depth -= 1
            if c.isalnum() or c in "_$":
                j = i
                while j < n and (src[j].isalnum() or src[j] in "_$"):
                    j += 1
                word, prev = src[i:j], src[j - 1]
                i = j
                continue
            prev, word = c, ""
            i += 1
        return i

    scan(0, False)
    return [s for s in out if s.strip()]


def html_surfaces(html: str) -> dict[str, list[str]]:
    p = parse_html(html)
    script: list[str] = []
    for body in p.scripts:
        script += js_strings(body)
    return {"html-text": p.texts, "html-attr": p.attrs, "script": script}


def json_strings(text: str) -> list[str]:
    """Every string VALUE (not key) of a JSON document."""
    out: list[str] = []

    def walk(o):
        if isinstance(o, str):
            out.append(o)
        elif isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)

    walk(json.loads(text))
    return out


def py_strings(src: str) -> list[str]:
    """String constants of Python source via ast: docstrings and bare-string statements left out, and any string that
    sits inside a logging call (a call to log / _log / lg / note / print, or to a .log(...) attribute) left out.
    Comments are not in the AST."""
    tree = ast.parse(src)
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            skip.add(id(node.value))
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")
            if (isinstance(f, ast.Name) and name in LOG_NAMES) or (isinstance(f, ast.Attribute) and name == "log"):
                for sub in ast.walk(node):
                    skip.add(id(sub))
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and n.value.strip()]


def twin_block(page: str) -> tuple[str, str]:
    """(update section, update script) of the house's panel page: the part that must match the kit panel page."""
    a = page.index('<section class="update"')
    section = page[a:page.index("</section>", a) + len("</section>")]
    m = page.index("UPDATE BUTTON", page.index("<script>", page.index("</section>", a)))
    s = page.rindex("<script", 0, m)
    return section, page[s:page.index("</script>", m) + len("</script>")]


def surfaces_of(rel: str, root: Path = ROOT) -> dict[str, list[str]]:
    """surface name -> strings, for one repo-relative path."""
    text = (root / rel).read_text(encoding="utf-8")
    if rel == TWIN_PAGE:
        section, script = twin_block(text)
        d = html_surfaces(section + script)
        return d
    if rel.endswith(".html"):
        return html_surfaces(text)
    if rel.endswith(".js"):
        return {"js": js_strings(text)}
    if rel.endswith(".json"):
        return {"json": json_strings(text)}
    if rel.endswith(".py"):
        return {"python": py_strings(text)}
    raise ValueError(rel)


def flagged(rel: str, strings, kind: str) -> list[str]:
    """The strings that break the rule (kind 'pronoun' or 'token'), after the file's allowlist and known-debt entries."""
    pat = PRONOUN if kind == "pronoun" else TOKEN
    ok = set(ALLOWLIST.get(rel, [])) | set(KNOWN_UNSWEPT.get(rel, []))
    return [s for s in strings if pat.search(s) and s not in ok]


def scan(rel: str, root: Path = ROOT) -> dict[str, list[str]]:
    """Every flagged string of one file, by 'surface:kind'. Glass files may hold {A} (resolved elsewhere)."""
    out: dict[str, list[str]] = {}
    for surface, strings in surfaces_of(rel, root).items():
        p = flagged(rel, strings, "pronoun")
        if p:
            out[surface + ":pronoun"] = p
        if rel not in GLASS_PY:
            t = flagged(rel, strings, "token")
            if t:
                out[surface + ":token"] = t
        else:
            t = [s for s in strings if re.search(r"\{agent\}|\{worn_agent\}", s)]
            if t:
                out[surface + ":token"] = t
    return out


# --------------------------------------------------------------------------------------------------------------------
# The guard, per surface type.
# --------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("rel", PAGES + [TWIN_PAGE])
def test_page_text_attributes_and_scripts_are_neutral(rel):
    bad = scan(rel)
    assert not bad, "%s: a pronoun about the agent or an unresolved token reaches the screen: %s" % (rel, {k: v[:4] for k, v in bad.items()})


@pytest.mark.parametrize("rel", JS_FILES)
def test_js_string_literals_are_neutral(rel):
    bad = scan(rel)
    assert not bad, "%s: %s" % (rel, {k: v[:4] for k, v in bad.items()})


@pytest.mark.parametrize("rel", JSON_FILES)
def test_json_values_are_neutral(rel):
    bad = scan(rel)
    assert not bad, "%s: %s" % (rel, {k: v[:4] for k, v in bad.items()})


@pytest.mark.parametrize("rel", PY_FILES)
def test_python_string_constants_are_neutral(rel):
    bad = scan(rel)
    assert not bad, "%s: %s" % (rel, {k: v[:4] for k, v in bad.items()})


# Glass {A} resolution. Approach per file:
#   lib/wall_qt_menu_v2.py  imports without PySide6 (the toolkit is imported inside functions): the module is loaded
#                           and every module-level constant that holds {A} goes through its resolver _name_in/_A.
#   lib/wall_qt_black.py    same: its {A} lives in KEY_TIPS, read back through key_tip().
#   lib/wall_qt_menu.py     holds no {A} (its resolver is _agent_name() and its texts use %s); the test asserts that
#                           none appears, since nothing in that file would resolve one.
# If a file stops importing without PySide6, the static check (every {A}-carrying constant is referenced inside a call
# to the resolver, or to a function that calls it) takes over, so the test never silently weakens.
RESOLVERS = {
    "lib/wall_qt_menu_v2.py": "_A",
    "lib/wall_qt_black.py": "key_tip",
    "lib/wall_qt_menu.py": "_agent_name",
}


def module_level_token_names(src: str) -> list[str]:
    """Names of module-level assignments whose value holds a string with {A}."""
    names = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            val = node.value
            if val is not None and any(isinstance(c, ast.Constant) and isinstance(c.value, str) and "{A}" in c.value
                                       for c in ast.walk(val)):
                tg = node.targets if isinstance(node, ast.Assign) else [node.target]
                names += [t.id for t in tg if isinstance(t, ast.Name)]
    return names


def static_unresolved(src: str, resolver: str) -> list[str]:
    """Static fallback: {A}-carrying module constants never referenced inside a call to the resolver or to a function
    that calls the resolver."""
    tree = ast.parse(src)
    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    calls = lambda fn: {c.func.id for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
    good = {resolver}
    changed = True
    while changed:
        changed = False
        for name, fn in funcs.items():
            if name not in good and calls(fn) & good:
                good.add(name)
                changed = True
    seen: set[str] = set()
    for c in ast.walk(tree):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in good:
            for sub in ast.walk(c):
                if isinstance(sub, ast.Name):
                    seen.add(sub.id)
    # a constant used inside a function that itself calls a resolver counts as resolved there
    for name, fn in funcs.items():
        if name in good:
            seen |= {s.id for s in ast.walk(fn) if isinstance(s, ast.Name)}
    return [n for n in module_level_token_names(src) if n not in seen]


def _load(rel: str, monkeypatch, root: Path = ROOT):
    """Load a lib module under a private name (no clash with the real one in sys.modules), with the Tk key stubbed so
    the resolvers get a known name and import nothing heavy. Returns None when it cannot be imported without PySide6."""
    stub = types.ModuleType("crissa_wall_key")
    stub._her_name = lambda: "Mina"
    monkeypatch.setitem(sys.modules, "crissa_wall_key", stub)
    monkeypatch.syspath_prepend(str(ROOT / "lib"))
    spec = importlib.util.spec_from_file_location("_guard_" + Path(rel).stem, root / rel)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except ImportError:
        return None
    return mod


def _flat(o):
    if isinstance(o, str):
        return [o]
    if isinstance(o, dict):
        return [s for v in o.values() for s in _flat(v)]
    if isinstance(o, (list, tuple)):
        return [s for v in o for s in _flat(v)]
    return []


def glass_leftovers(rel: str, monkeypatch, root: Path = ROOT):
    """(texts as shown, unresolved {A} texts) for one glass file; resolver run on its module-level {A} constants."""
    src = (root / rel).read_text(encoding="utf-8")
    names = module_level_token_names(src)
    if rel == "lib/wall_qt_menu.py":
        # its resolver is _agent_name() and its texts use %s: a {A} here would never be replaced
        return [], [s for s in py_strings(src) if "{A}" in s]
    mod = _load(rel, monkeypatch, root)
    if mod is None:       # cannot import without PySide6: the static check
        return [], static_unresolved(src, RESOLVERS[rel])
    shown = []
    for name in names:
        val = getattr(mod, name)
        if rel.endswith("wall_qt_black.py"):
            shown += [mod.key_tip(k) for k in val]
        else:
            shown += _flat(mod._name_in(val))
    return shown, [s for s in shown if "{A}" in s]


@pytest.mark.parametrize("rel", GLASS_PY)
def test_glass_tokens_are_resolved(rel, monkeypatch):
    shown, left = glass_leftovers(rel, monkeypatch)
    assert not left, "an unresolved {A} survives the resolver: %s" % left[:3]
    if rel != "lib/wall_qt_menu.py":
        assert any("Mina" in s for s in shown) or not shown, "the worn name never reached a text: the resolver did nothing"
        assert shown or rel == "lib/wall_qt_menu.py" or not module_level_token_names((ROOT / rel).read_text()), "nothing was checked"


@pytest.mark.parametrize("rel", PAGES + [TWIN_PAGE] + JS_FILES + JSON_FILES + PY_FILES)
def test_every_scanned_file_yields_strings(rel):
    """A tokenizer that went blind (an unterminated string swallowing the file) would pass the guard for free."""
    d = surfaces_of(rel)
    assert sum(len(v) for v in d.values()) >= 5, {k: len(v) for k, v in d.items()}
    if rel.endswith(".html") and rel != TWIN_PAGE:
        assert d["html-text"], {k: len(v) for k, v in d.items()}


def test_not_yet_swept_files_exist():
    # These are deliberately OUTSIDE the guard for now (their texts still say her / she); they are not scanned.
    missing = [p for p in NOT_YET_SWEPT if not (ROOT / p).is_file()]
    assert not missing, "NOT_YET_SWEPT names a file that is gone (renamed or deleted?): %s" % missing


def test_swept_and_unswept_lists_do_not_overlap():
    swept = set(PAGES + [TWIN_PAGE] + JS_FILES + JSON_FILES + PY_FILES)
    assert not swept & set(NOT_YET_SWEPT)
    assert all((ROOT / p).is_file() for p in swept), [p for p in swept if not (ROOT / p).is_file()]


def test_allowlist_entries_are_live():
    for table, name in ((ALLOWLIST, "ALLOWLIST"), (KNOWN_UNSWEPT, "KNOWN_UNSWEPT")):
        for rel, items in table.items():
            assert rel in set(PAGES + [TWIN_PAGE] + JS_FILES + JSON_FILES + PY_FILES), "%s: %s is not a scanned file" % (name, rel)
            have = [s for v in surfaces_of(rel).values() for s in v]
            for s in items:
                assert s in have, "%s: %r is no longer a string of %s: remove the entry" % (name, s, rel)
                assert PRONOUN.search(s) or TOKEN.search(s), "%s: %r matches nothing: remove the entry" % (name, s)


# --------------------------------------------------------------------------------------------------------------------
# Self-tests: the pattern, then each helper on a seeded copy (tmp_path) and on a clean decoy.
# --------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("word", ["where", "here", "other", "there", "another", "sheet", "usher", "cheer", "shell",
                                  "ushers", "otherwise", "adhere", "theirs"])
def test_pattern_ignores_words_that_only_contain_the_letters(word):
    assert not PRONOUN.search("a %s b" % word)
    assert not PRONOUN.search(word)


@pytest.mark.parametrize("text", ["Back to her desk", "she says", "HER SEAT", "Hers", "she.", "(her)", "herself!", "ask Her, now",
                                  "so she's here", "her-own window", "Her\nwindow"])
def test_pattern_catches_the_pronouns(text):
    assert PRONOUN.search(text)


def test_token_pattern():
    assert TOKEN.search("{A}'s face") and TOKEN.search("is {agent} here") and not TOKEN.search("{a} and {B}")


def _write(tmp_path, rel, text):
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def test_helper_html_text_and_attributes(tmp_path):
    _write(tmp_path, "p.html", '<html><body><p>Say hello to her now</p>'
                               '<input placeholder="Ask her" title="clean" aria-label="a" alt="b" value="c"></body></html>')
    got = scan("p.html", tmp_path)
    assert got["html-text:pronoun"] == ["Say hello to her now"]
    assert got["html-attr:pronoun"] == ["Ask her"]
    for attr in ATTRS:
        _write(tmp_path, "q.html", '<img %s="she waves">' % attr)
        assert scan("q.html", tmp_path)["html-attr:pronoun"] == ["she waves"], attr


def test_helper_html_ignores_comments_style_and_other_attributes(tmp_path):
    _write(tmp_path, "p.html", '<!-- her comment --><style>.her{color:red} /* she */</style><div class="her" id="she" '
                               'data-x="hers">Where is the sheet here</div><script>// she\n/* her */ var a = 1;</script>')
    assert scan("p.html", tmp_path) == {}


def test_helper_inline_script_literal(tmp_path):
    for q in ("'", '"', "`"):
        _write(tmp_path, "p.html", "<p>x</p><script>var t = %sShe is here%s;</script>" % (q, q))
        assert scan("p.html", tmp_path) == {"script:pronoun": ["She is here"]}, q


def test_helper_js_file_literals_comments_and_regex(tmp_path):
    _write(tmp_path, "a.js", 'var a = "Ask her";\nvar b = \'she said\'; var c = `all ${x ? "hers" : "ok"} done herself`;\n')
    assert scan("a.js", tmp_path)["js:pronoun"] == ["Ask her", "she said", "hers", " done herself"]
    _write(tmp_path, "b.js", '// she\n/* her\n hers */ var r = /her\\/she["\']/i.test(x); var d = a / 2; var e = "fine"; // "her"\n'
                             'x = y / z / "ok";\nreturn /she/.test(q);')
    assert scan("b.js", tmp_path) == {}, js_strings((tmp_path / "b.js").read_text())
    # a quote inside a regex must not swallow the rest of the file
    _write(tmp_path, "c.js", 'var r = /["\']/g; var t = "Where she is";')
    assert scan("c.js", tmp_path) == {"js:pronoun": ["Where she is"]}


def test_helper_json_values_not_keys(tmp_path):
    _write(tmp_path, "c.json", json.dumps({"her": "ok", "rows": [{"tip": "Her mouth", "n": 3, "she": None}], "deep": {"x": "she"}}))
    assert scan("c.json", tmp_path) == {"json:pronoun": ["Her mouth", "she"]}


def test_helper_python_constants_docstrings_and_logging(tmp_path):
    _write(tmp_path, "m.py", '''"""Her module docstring."""
X = "Back to her desk"
def f(a):
    """She does a thing."""
    log("she is starting")
    _log("her %s" % a)
    lg("hers")
    note("herself")
    print("she")
    logger.log("her")
    self.log("she %s" % (a,))
    # her comment
    return {"tip": "ok", "label": f"Ask her {a}"}
class C:
    """Her class."""
    def g(self):
        "She, bare string"
        self.say("Where is she")
''')
    got = scan("m.py", tmp_path)["python:pronoun"]
    assert sorted(got) == sorted(["Back to her desk", "Ask her ", "Where is she"]), got


def test_helper_unresolved_token_is_reported(tmp_path):
    _write(tmp_path, "p.html", "<p>{A}'s page</p><div title='{A} here'></div>")
    got = scan("p.html", tmp_path)
    assert got["html-text:token"] == ["{A}'s page"] and got["html-attr:token"] == ["{A} here"]
    _write(tmp_path, "a.js", 'var t = "{A} is here";')
    assert scan("a.js", tmp_path) == {"js:token": ["{A} is here"]}
    _write(tmp_path, "c.json", '{"k": "{A} is here"}')
    assert scan("c.json", tmp_path) == {"json:token": ["{A} is here"]}
    _write(tmp_path, "m.py", 'T = "{A} is here"\n')
    assert scan("m.py", tmp_path) == {"python:token": ["{A} is here"]}


def test_helper_glass_file_allows_a_token_but_not_the_other_spellings(tmp_path, monkeypatch):
    rel = GLASS_PY[0]
    _write(tmp_path, rel, 'T = "{A} is here"\nU = "{agent} is here"\n')
    assert scan(rel, tmp_path) == {"python:token": ["{agent} is here"]}


def test_helper_resolver_check_sees_a_stray_token():
    good = 'T = "{A}\'s face"\ndef _A(t):\n    return t.replace("{A}", "x")\ndef f():\n    return _A(T)\n'
    bad = good + 'U = "{A}\'s ear"\ndef g():\n    return U\n'
    assert static_unresolved(good, "_A") == []
    assert static_unresolved(bad, "_A") == ["U"]
    assert module_level_token_names(bad) == ["T", "U"]


def test_helper_allowlist_is_exact(tmp_path, monkeypatch):
    _write(tmp_path, "p.html", "<p>about her aunt</p><p>about her aunts</p>")
    monkeypatch.setitem(ALLOWLIST, "p.html", ["about her aunt"])
    assert scan("p.html", tmp_path) == {"html-text:pronoun": ["about her aunts"]}


def test_helper_twin_block_covers_only_the_update_block(tmp_path):
    page = ('<p>her house</p><section class="update" id="updBox"><div title="Ask her">ok</div></section><p>she</p>'
            '<script>var a = "her house";</script><script>\n/* UPDATE BUTTON */ var b = "she waves";</script><script>var c = "her";</script>')
    _write(tmp_path, TWIN_PAGE, page)
    assert scan(TWIN_PAGE, tmp_path) == {"html-attr:pronoun": ["Ask her"], "script:pronoun": ["she waves"]}


def test_mutation_of_real_files_is_caught(tmp_path):
    """Seed a pronoun (or a token) into a real swept file, one per surface, and see the helpers report it."""
    def mutate(rel, old, new):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert old in text, "%s: the seed point moved" % rel
        _write(tmp_path, rel, text.replace(old, new, 1))
        return scan(rel, tmp_path)

    assert scan("display/crissa-wall.html") == {}, "the real page must be clean first"
    g = mutate("display/crissa-wall.html", "<title>Crissa Wall</title>", "<title>Crissa Wall</title><p>Say hi to her</p>")
    assert "Say hi to her" in g["html-text:pronoun"]
    g = mutate("display/phone-app/index.html", "<title>", '<title title="Ask her">')
    assert g.get("html-attr:pronoun") == ["Ask her"]
    page = (ROOT / "display/crissa-wall.html").read_text(encoding="utf-8")
    i = page.index("<script>") + len("<script>")
    _write(tmp_path, "seed.html", page[:i] + '\nvar zz = "she is here";\n' + page[i:])
    assert "she is here" in scan("seed.html", tmp_path)["script:pronoun"]
    js = (ROOT / "display/crissa-panel-v2.js").read_text(encoding="utf-8")
    _write(tmp_path, "display/crissa-panel-v2.js", js + '\nvar zz = "Her mouth";\n')
    assert scan("display/crissa-panel-v2.js", tmp_path) == {"js:pronoun": ["Her mouth"]}
    cfg = json.loads((ROOT / "config/crissa-panel-v2.json").read_text(encoding="utf-8"))
    cfg["zz"] = ["{A} says hers"]
    _write(tmp_path, "config/crissa-panel-v2.json", json.dumps(cfg))
    assert scan("config/crissa-panel-v2.json", tmp_path) == {"json:pronoun": ["{A} says hers"], "json:token": ["{A} says hers"]}
    py = (ROOT / "lib/crissa_menu.py").read_text(encoding="utf-8")
    _write(tmp_path, "lib/crissa_menu.py", py + '\nZZ = "Back to her desk"\nYY = "{A} here"\n')
    assert scan("lib/crissa_menu.py", tmp_path) == {"python:pronoun": ["Back to her desk"], "python:token": ["{A} here"]}
    v2 = (ROOT / "lib/wall_qt_menu_v2.py").read_text(encoding="utf-8")
    _write(tmp_path, "lib/wall_qt_menu_v2.py", v2 + '\nSTRAY = "{A} is lost"\n')
    assert "STRAY" in static_unresolved((tmp_path / "lib/wall_qt_menu_v2.py").read_text(), "_A")


def test_mutation_broken_resolver_is_caught(tmp_path, monkeypatch):
    """A resolver that stops replacing {A} (here: replaces a different token) leaves the token on screen: reported."""
    for rel, old in (("lib/wall_qt_menu_v2.py", 'replace("{A}", name)'), ("lib/wall_qt_black.py", 'replace("{A}", n)')):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert old in text, rel
        _write(tmp_path, rel, text.replace(old, old.replace("{A}", "{B}"), 1))
        (tmp_path / "lib").joinpath("wall_qt_tile.py").write_text((ROOT / "lib/wall_qt_tile.py").read_text(encoding="utf-8"), encoding="utf-8")
        shown, left = glass_leftovers(rel, monkeypatch, tmp_path)
        assert left, "%s: a broken resolver went unnoticed" % rel
    # and the same files, untouched, leave nothing
    for rel in ("lib/wall_qt_menu_v2.py", "lib/wall_qt_black.py"):
        assert glass_leftovers(rel, monkeypatch)[1] == []
    # a wall_qt_menu.py holding a {A} nothing resolves
    _write(tmp_path, "lib/wall_qt_menu.py", 'T = "{A} here"\n')
    assert glass_leftovers("lib/wall_qt_menu.py", monkeypatch, tmp_path)[1] == ["{A} here"]
