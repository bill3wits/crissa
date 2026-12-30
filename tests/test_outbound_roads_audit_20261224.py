"""THE AUDIT OF OUTBOUND ROADS (build 31, 2026-12-24; audit 12-23 finding 5: "a test that fails any network call in a shipped
file that does not go through it").

This test WALKS EVERY SHIPPED CODE FILE (the public packages of config/crissa-packages.json: scripts, lib, lib_extra, files)
and finds each place that can open a connection or start a program that downloads:

    urllib (urlopen, urlretrieve, build_opener; a bare reference such as `opener=urllib.request.urlopen` counts),
    requests / httpx / aiohttp, http.client, sockets (create_connection, .connect((host, port))), websockets,
    smtplib / imaplib / ftplib, the model hub (snapshot_download, hf_hub_download),
    a program started with curl, wget, git clone|fetch|pull, pip install, docker pull, apt install, conda / micromamba,
    uv pip|venv|sync, brew install (as an argument list or inside a command string; shell files line by line).

Each place must PASS THE ONE QUESTION: the function it sits in (or a function around it) asks lib/crissa_egress
(killed / why_killed / allowed / check / may_reach / refuse_install / urlopen / ws_opts / refusal / road_urlopen), itself or
through a helper of the same file that asks. A place that does not ask must be on the allow-list
config/crissa-outbound-roads.json, one row a function, each with a kind and a reason in plain words:

    this-computer   the address is fixed to this computer (written in the code, or the code refuses any other host first)
    own-service     one of the kit's own services, by the kit's port table or a kit setting that defaults to this computer
    asked-before    the question is asked by the named caller before this helper is reached
    words-only      words shown to a person (a hint such as "sudo apt install ..."); nothing is run
    no-packet       a socket that sends nothing outside (a local port probe, the own-address trick, a listener)
    local-files     a program that installs from files already on this disk (pip --no-index, uv --offline)
    the-gate        the gate's own opener

The list is HELD TO THE CODE: a place not on it fails; a row whose function is gone fails; a row whose count of places
changed fails (someone must look again); and a file that has `this-computer` or `own-service` rows may name no outside
address at all unless the row file lists that host with its reason (`names_outside`).

WHAT THIS WALK CANNOT SEE (said in the report, not hidden): a library that downloads inside its own code (a model loader's
from_pretrained), a program whose name is built at run time, JavaScript in the pages, and whether a kit SETTING (an own-service
address) was pointed outside by hand.

    python3 tests/test_outbound_roads_audit_20261224.py --list      # every place, how it passes
    python3 tests/test_outbound_roads_audit_20261224.py --draft     # rows for places that are on no list yet (to be READ, then added)
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "config" / "crissa-packages.json"
ALLOW = ROOT / "config" / "crissa-outbound-roads.json"
KINDS = ("this-computer", "own-service", "asked-before", "words-only", "no-packet", "local-files", "the-gate")
QUESTIONS = {"killed", "why_killed", "allowed", "check", "may_reach", "refuse_install", "urlopen", "ws_opts", "refusal",
             "road_urlopen"}
# helpers of the build-31 roads: a call by one of these names asks, PROVIDED the shipped file that defines it asks the
# gate (held by test_the_named_helpers_ask_the_gate)
HELPERS = {"_one_question", "outside_refusal", "offline_refusal", "_offline_refusal", "_road_open", "brain_gate"}
URL_ATTRS = {"urlopen": "urllib", "urlretrieve": "urllib", "build_opener": "urllib",
             "create_connection": "socket", "open_connection": "socket",
             "HTTPConnection": "http.client", "HTTPSConnection": "http.client",
             "snapshot_download": "hub", "hf_hub_download": "hub"}
MAIL = {"smtplib": ("SMTP", "SMTP_SSL", "LMTP"), "imaplib": ("IMAP4", "IMAP4_SSL"), "ftplib": ("FTP", "FTP_TLS"),
        "poplib": ("POP3", "POP3_SSL")}
CLIENT_MODULES = {"requests", "httpx", "aiohttp", "websockets", "websocket"}
ADDR_NAMES = {"addr", "address", "sockaddr", "sa", "dest", "target", "host_port", "hostport"}
SHELL = re.compile(r"(?<![\w./-])(?:curl|wget)(?![\w.-])|\bgit\s+(?:clone|fetch|pull|ls-remote)\b|\bpip3?\s+install\b"
                   r"|\bdocker\s+pull\b|\bapt(?:-get)?\s+install\b|\b(?:micromamba|conda|mamba)\s+(?:create|install)\b"
                   r"|\buv\s+(?:pip|venv|sync|tool)\b|\bhuggingface-cli\s+download\b|\bhf\s+download\b|\bbrew\s+install\b"
                   r"|\bnpm\s+(?:install|i)\b|\bdnf\s+install\b")
URL_RE = re.compile(r"""(?:https?|wss?)://([^\s"'<>)\\/:{}%$]+)""")
# hosts that are names, not roads: XML namespaces and the like (a document format's identifier is never opened)
NAMESPACES = ("schemas.openxmlformats.org", "www.w3.org", "schemas.microsoft.com", "purl.org", "ns.adobe.com",
              "openoffice.org", "json-schema.org", "docs.oasis-open.org")
HERE = re.compile(r"^(?:127\.\d+\.\d+\.\d+|localhost|0\.0\.0\.0|\[::1\]|::1|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|[\w.-]*\.home\.arpa"
                  r"|[\w.-]*\.local|[\w.-]*\.invalid|[\w.-]*\.example|example\.(?:com|org|net)|host|hostname|\.\.\.|x|h)$", re.I)


def shipped() -> list[str]:
    """Every code file a public package carries, as the exporter resolves them (vendored copies are copies of lib files)."""
    pkgs = json.loads(PACKAGES.read_text(encoding="utf-8"))["packages"]
    out: set = set()
    for p in pkgs.values():
        if not p.get("public"):
            continue
        out.update("scripts/" + s for s in (p.get("roots") or {}).get("scripts") or [])
        out.update("lib/" + m for m in p.get("lib") or [])
        out.update("lib/" + m for m in p.get("lib_extra") or [])
        out.update(p.get("files") or [])
    keep = []
    for rel in sorted(out):
        f = ROOT / rel
        if not f.is_file():
            continue
        if rel.endswith((".py", ".sh", ".bash")):
            keep.append(rel)
        elif "." not in Path(rel).name:
            try:
                head = f.read_bytes()[:80]
            except OSError:
                continue
            if head.startswith(b"#!"):
                keep.append(rel)
    return keep


def _dotted(n) -> str:
    parts = []
    while True:
        if isinstance(n, ast.Attribute):
            parts.append(n.attr)
            n = n.value
        elif isinstance(n, ast.Call):
            names = [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            parts.append("(%s)" % ",".join(names)[:60])          # shared("crissa_egress").refuse_install(...) names its module
            n = n.func
        elif isinstance(n, ast.Name):
            parts.append(n.id)
            break
        else:
            parts.append("?")
            break
    return re.sub(r"\.\(", "(", ".".join(reversed(parts)))


_ALIASES: set = set()            # names this file gives the gate: `import crissa_egress as E`, `E = shared("crissa_egress")`


def _is_gate(d: str) -> bool:
    base = d.rsplit(".", 1)[0] if "." in d else ""
    return "egress" in base.lower() or (bool(base) and base in _ALIASES)


def _aliases(tree, text: str) -> set:
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if "egress" in a.name.lower() and a.asname:
                    out.add(a.asname)
        elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            for x in ast.walk(n.value):
                word = (x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute)
                        else x.value if isinstance(x, ast.Constant) and isinstance(x.value, str) else "")
                if "egress" in word.lower() and len(word) < 40:
                    out.add(n.targets[0].id)
                    break
    return out


def _argv_kind(vals: list) -> str:
    v = set(vals)
    if v & {"curl", "wget"}:
        return "curl|wget"
    if "git" in v and v & {"clone", "fetch", "pull", "ls-remote"}:
        return "git"
    if v & {"pip", "pip3"} and "install" in v:
        return "pip"
    if "docker" in v and "pull" in v:
        return "docker pull"
    if v & {"apt-get", "apt", "dnf"} and "install" in v:
        return "apt"
    if v & {"micromamba", "conda", "mamba"} and v & {"create", "install"}:
        return "conda"
    if "uv" in v and v & {"pip", "venv", "sync"}:
        return "uv"
    if "brew" in v and "install" in v:
        return "brew"
    return ""


def scan_python(text: str) -> tuple[list, set, dict]:
    """-> (places [(line, kind, scope, what)], askers {scope}, defs {simple name: [scope]})."""
    tree = ast.parse(text)
    _ALIASES.clear()
    _ALIASES.update(_aliases(tree, text))
    places: dict = {}
    direct: set = set()
    calls: dict = {}            # scope -> names called bare or on self / cls (a function of this file)
    named: dict = {}            # scope -> the last name of every call (for the helpers named in HELPERS)
    defs: dict = {}

    def add(line, kind, scope, what):
        places.setdefault((line, kind), (line, kind, scope, what))

    def walk(node, scope):
        for ch in ast.iter_child_nodes(node):
            sc = scope
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                sc = (scope + "." if scope else "") + ch.name
                defs.setdefault(ch.name, []).append(sc)
            if isinstance(ch, ast.Call):
                d = _dotted(ch.func)
                last = re.sub(r"\(.*\)$", "", d.rsplit(".", 1)[-1]) if not d.endswith(")") else ""
                head = d.split(".", 1)[0]
                if _is_gate(d) and last in QUESTIONS:
                    direct.add(scope)
                else:
                    named.setdefault(scope, set()).add(last)
                    if isinstance(ch.func, ast.Name) or (isinstance(ch.func, ast.Attribute) and isinstance(ch.func.value, ast.Name)
                                                         and ch.func.value.id in ("self", "cls")):
                        calls.setdefault(scope, set()).add(last)
                    if last in URL_ATTRS and not _is_gate(d):
                        add(ch.lineno, URL_ATTRS[last], scope, d)
                    elif head in MAIL and last in MAIL[head]:
                        add(ch.lineno, "mail", scope, d)
                    elif head in CLIENT_MODULES and "." in d:
                        add(ch.lineno, head, scope, d)
                    elif last in ("connect", "connect_ex") and len(ch.args) == 1 and not ch.keywords and head not in ("sqlite3",):
                        a = ch.args[0]
                        if isinstance(a, ast.Tuple) or (isinstance(a, ast.Name) and a.id in ADDR_NAMES):
                            add(ch.lineno, "socket", scope, d)
            elif isinstance(ch, (ast.Attribute, ast.Name)):
                name = ch.attr if isinstance(ch, ast.Attribute) else ch.id
                if name in ("urlopen", "urlretrieve") and isinstance(getattr(ch, "ctx", None), ast.Load):
                    d = _dotted(ch)
                    if not _is_gate(d):
                        add(ch.lineno, "urllib", scope, d)          # a reference: `opener = opener or urllib.request.urlopen`
            if isinstance(ch, (ast.List, ast.Tuple)):
                vals = [e.value for e in ch.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                k = _argv_kind(vals) if vals else ""
                if k:
                    add(ch.lineno, k, scope, " ".join(vals)[:80])
            if isinstance(ch, ast.Constant) and isinstance(ch.value, str) and not isinstance(node, ast.Expr):
                m = SHELL.search(ch.value)
                if m:
                    add(ch.lineno, "words:" + m.group(0).split()[0], scope,
                        " ".join(ch.value[max(0, m.start() - 30):m.end() + 40].split()))
            walk(ch, sc)

    walk(tree, "")
    # a function asks when it calls the gate, a helper named in HELPERS, or a function of this file that asks
    askers = set(direct)
    for scope, names in named.items():
        if names & HELPERS:
            askers.add(scope)
    changed = True
    while changed:
        changed = False
        for scope, names in calls.items():
            if scope in askers:
                continue
            for n in names:
                if any(t in askers for t in defs.get(n, [])):
                    askers.add(scope)
                    changed = True
                    break
    return sorted(places.values()), askers, defs


def _asked(scope: str, askers: set) -> bool:
    s = scope
    while True:
        if s in askers and s != "":
            return True
        if "." not in s:
            return False
        s = s.rsplit(".", 1)[0]


def scan_file(rel: str) -> dict:
    """{"places": [...], "open": {scope: [places that do not ask]}, "hosts": {outside host: count}, "askers": set, "defs": dict}"""
    text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
    is_py = rel.endswith(".py") or (not rel.endswith((".sh", ".bash")) and b"python" in text[:80].encode())
    if is_py:
        places, askers, defs = scan_python(text)
        rows = [(ln, kind, scope or "<module>", what, _asked(scope, askers) or (scope == "" and "" in askers))
                for ln, kind, scope, what in places]
    else:
        askers, defs = set(), {}
        rows = [(i + 1, "words:" + m.group(0).split()[0], "<file>", " ".join(line.split())[:90], False)
                for i, line in enumerate(text.splitlines()) if not line.lstrip().startswith("#")
                for m in [SHELL.search(line)] if m]
    opened: dict = {}
    for r in rows:
        if not r[4]:
            opened.setdefault(r[2], []).append(r)
    hosts: dict = {}
    for h in URL_RE.findall(text):
        h = h.strip(".,;").lower()
        if not h or HERE.match(h) or any(h == n or h.endswith("." + n) for n in NAMESPACES) or "." not in h:
            continue
        hosts[h] = hosts.get(h, 0) + 1
    return {"places": rows, "open": opened, "hosts": hosts, "askers": askers, "defs": defs}


def walk_all() -> dict:
    out = {}
    for rel in shipped():
        got = scan_file(rel)
        if got["places"]:
            out[rel] = got
    return out


def allow_list() -> dict:
    return json.loads(ALLOW.read_text(encoding="utf-8"))


# ---- the tests ------------------------------------------------------------------------------------------------------------------

def test_the_walk_sees_the_kit(  ):
    files = shipped()
    assert len(files) > 600, len(files)
    for rel in ("lib/crissa_egress.py", "modules/ear/crissa_bridge/ear_bridge.py", "scripts/crissa.py",
                "modules/presence/crissa_presence/service.py", "scripts/crissa-krew-model-pull.py"):
        assert rel in files, rel
    seen = walk_all()
    assert sum(len(v["places"]) for v in seen.values()) > 400         # the walk finds the kit's sockets; an empty walk is no audit


def test_the_walk_finds_each_kind_of_road():
    src = '''
import socket, subprocess, urllib.request, smtplib
import crissa_egress
def bare(u):
    return urllib.request.urlopen(u, timeout=3)
def passed(u, opener=None):
    opener = opener or urllib.request.urlopen
    return opener(u)
def asks(u):
    if crissa_egress.killed():
        return None
    return urllib.request.urlopen(u)
def through(u):
    return crissa_egress.urlopen(u, 3, "x")
def helper():
    return crissa_egress.refusal("", "x")
def by_helper(u):
    if helper():
        return None
    return urllib.request.urlopen(u)
def by_named_helper(u):
    _one_question(u, "x")
    return socket.create_connection(("example.org", 443))
def sock(h):
    s = socket.socket()
    s.connect((h, 80))
def mail(h):
    return smtplib.SMTP_SSL(h, 465)
def program():
    subprocess.run(["git", "clone", "https://example.org/x.git"])
    subprocess.run([sys.executable, "-m", "pip", "install", "numpy"])
    subprocess.run("curl -sf https://example.org | sh", shell=True)
    subprocess.run(["docker", "pull", "x"])
def hub(repo):
    from huggingface_hub import snapshot_download
    return snapshot_download(repo)
def words():
    return "Install it with: sudo apt install libreoffice"
class Qt:
    def wire(self, button):
        button.clicked.connect(self.on_click)
'''
    places, askers, _defs = scan_python(src)
    by = {}
    for ln, kind, scope, what in places:
        by.setdefault(scope, []).append(kind)
    assert by["bare"] == ["urllib"] and by["passed"] == ["urllib"] and by["sock"] == ["socket"] and by["mail"] == ["mail"]
    assert sorted(by["program"]) == ["docker pull", "git", "pip", "words:curl"] and by["hub"] == ["hub"]
    assert by["words"] == ["words:apt"] and "Qt.wire" not in by and "through" not in by
    assert {"asks", "through", "helper", "by_helper", "by_named_helper"} <= askers
    assert not ({"bare", "passed", "sock", "mail", "program", "hub", "words"} & askers)


def test_every_outbound_road_asks_the_one_question_or_is_on_the_list_with_a_reason():
    allow = allow_list()["rows"]
    seen = walk_all()
    problems = []
    for rel, got in seen.items():
        for scope, rows in got["open"].items():
            key = "%s::%s" % (rel, scope)
            row = allow.get(key)
            lines = ", ".join("%d %s" % (r[0], r[1]) for r in rows)
            if row is None:
                problems.append("A ROAD THAT DOES NOT ASK: %s (line %s). Bring it to crissa_egress (refusal / road_urlopen), "
                                "or read it and add a row with its reason." % (key, lines))
            elif int(row.get("n", -1)) != len(rows):
                problems.append("LOOK AGAIN: %s has %d places now (line %s), its row says %s." % (key, len(rows), lines, row.get("n")))
    assert not problems, "\n" + "\n".join(problems[:60]) + ("\n... and %d more" % (len(problems) - 60) if len(problems) > 60 else "")


def test_every_row_of_the_list_is_true_to_the_code_and_says_why():
    doc = allow_list()
    allow = doc["rows"]
    seen = walk_all()
    problems = []
    for key, row in allow.items():
        rel, _, scope = key.partition("::")
        if row.get("kind") not in KINDS:
            problems.append("%s: kind %r is not one of %s" % (key, row.get("kind"), ", ".join(KINDS)))
        if len(str(row.get("why") or "").split()) < 4:
            problems.append("%s: a row needs its reason in plain words" % key)
        if rel not in seen or scope not in seen[rel]["open"]:
            problems.append("%s: STALE, the code has no such place any more (or it asks now): remove the row" % key)
        if row.get("kind") == "asked-before" and not str(row.get("asked_by") or "").strip():
            problems.append("%s: an asked-before row names who asks (asked_by)" % key)
    assert not problems, "\n" + "\n".join(problems[:60])


def test_a_file_with_local_rows_names_no_outside_address():
    doc = allow_list()
    names = doc.get("names_outside") or {}
    seen = walk_all()
    local_files = sorted({k.partition("::")[0] for k, r in doc["rows"].items() if r.get("kind") in ("this-computer", "own-service")})
    problems = []
    for rel in local_files:
        if rel not in seen:
            continue
        for host in sorted(seen[rel]["hosts"]):
            why = (names.get(rel) or {}).get(host)
            if not why or len(str(why).split()) < 4:
                problems.append("%s has rows that say 'this computer' / 'own service', and it names %s: say in names_outside how "
                                "that address is reached (through the gate, or never opened)" % (rel, host))
    for rel, hosts in names.items():
        for host in hosts:
            if rel not in seen or host not in seen[rel]["hosts"]:
                problems.append("names_outside: %s no longer names %s: remove it" % (rel, host))
    assert not problems, "\n" + "\n".join(problems[:60])


def test_the_named_helpers_ask_the_gate():
    """A call to a helper named in HELPERS counts as asking: so every shipped function of that name must itself ask."""
    problems = []
    for rel in shipped():
        if not rel.endswith(".py"):
            continue
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        if not any(("def %s(" % h) in text for h in HELPERS):
            continue
        _places, askers, defs = scan_python(text)
        direct_only = set()
        # recompute without the HELPERS shortcut: the helper must reach the gate by calls in its own file
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in HELPERS:
                reaches = any(isinstance(c, ast.Call) and _is_gate(_dotted(c.func))
                              and _dotted(c.func).rsplit(".", 1)[-1] in QUESTIONS for c in ast.walk(node))
                inner = {_dotted(c.func).rsplit(".", 1)[-1] for c in ast.walk(node) if isinstance(c, ast.Call)}
                if not reaches and not (inner & (HELPERS - {node.name})):
                    direct_only.add(node.name)
        for name in sorted(direct_only):
            problems.append("%s: %s() is counted as asking the one question and does not call crissa_egress" % (rel, name))
    assert not problems, "\n" + "\n".join(problems)


def test_the_gate_is_where_offline_mode_is_read():
    """The one question reads CRISSA_OFFLINE first; a road brought to it in build 31 is behind the kill switch."""
    text = (ROOT / "lib" / "crissa_egress.py").read_text(encoding="utf-8")
    body = text.split("def why_killed(", 1)[1].split("\ndef ", 1)[0]
    assert body.index("offline(e)") < body.index("_privacy_locked(") < body.index("ENV_KILL")
    assert 'ENV_ONE = "CRISSA_ONE_QUESTION"' in text and 'ENV_OFFLINE = "CRISSA_OFFLINE"' in text


# ---- by hand ----------------------------------------------------------------------------------------------------------------------

def _main(argv: list) -> int:
    seen = walk_all()
    allow = allow_list()["rows"] if ALLOW.is_file() else {}
    if "--draft" in argv:
        draft = {}
        for rel, got in seen.items():
            for scope, rows in got["open"].items():
                key = "%s::%s" % (rel, scope)
                if key not in allow:
                    draft[key] = {"n": len(rows), "kind": "?", "why": "?", "seen": "; ".join("%d %s %s" % (r[0], r[1], r[3]) for r in rows)[:300]}
        print(json.dumps(draft, indent=1, sort_keys=True))
        return 0
    n = asks = listed = 0
    for rel, got in seen.items():
        for ln, kind, scope, what, asked in got["places"]:
            n += 1
            key = "%s::%s" % (rel, scope)
            if asked:
                asks += 1
                how = "ASKS"
            elif key in allow:
                listed += 1
                how = "LIST " + allow[key]["kind"]
            else:
                how = "OPEN"
            print("%s:%d\t%s\t%s\t%s\t%s" % (rel, ln, kind, scope, how, what[:80]))
    print("%d places in %d files: %d ask the one question, %d are on the list, %d OPEN" % (n, len(seen), asks, listed, n - asks - listed),
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
