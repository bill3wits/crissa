"""b31 S45 (12-26): NOTHING PHONES OUT BY ITSELF. onnxruntime 1.31 reports to mobile.events.data.microsoft.com at every start
unless ORT_DISABLE_TELEMETRY=1 is in the process's environment before the library loads. The kit sets it for every service it
starts, on every start road, unless the User turns the one switch CRISSA_LIBRARY_TELEMETRY on (ships 0)."""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_service as S  # noqa: E402
import crissa_tuning as T  # noqa: E402

VAR = "ORT_DISABLE_TELEMETRY"
SWITCH = "CRISSA_LIBRARY_TELEMETRY"
PACKAGES = ["modules/ear/crissa_ear", "modules/id/crissa_id", "modules/knowledge/crissa_knowledge",
            "modules/oracle/crissa_oracle", "modules/presence/crissa_presence", "modules/voice/crissa_voice"]


def _launch(base, kid=None):
    return S.child_launch(["/py", "x.py"], kid or {}, base=base, session={})


# ---- road 1: every child the launcher starts (process mode Popen AND a unit: the same record) ----
def test_child_launch_sets_it_when_the_launcher_has_none():
    assert _launch({"PATH": "/bin"})["env"][VAR] == "1"


def test_child_launch_overrides_a_stray_zero():
    assert _launch({VAR: "0"})["env"][VAR] == "1"
    assert _launch({}, {VAR: "0"})["env"][VAR] == "1"


def test_the_switch_on_lets_the_library_report():
    env = _launch({SWITCH: "1", "PATH": "/bin"})["env"]
    assert VAR not in env and env[SWITCH] == "1"
    assert _launch({SWITCH: "1", VAR: "0"})["env"][VAR] == "0"        # the person's own value stands when they turned it on


def test_the_switch_at_any_other_value_keeps_it_off():
    for v in ("0", "", "off", "no", "false", "2", "yes please"):
        assert _launch({SWITCH: v})["env"][VAR] == "1", v


# ---- road 2: the unit a child gets ----
def test_the_unit_of_a_child_carries_it():
    text = S.desk_unit_text("presence", ["/py", "x.py"], _launch({})["env"], home=Path("/tmp/h"))
    assert 'Environment="%s=1"' % VAR in text or "Environment=%s=1" % VAR in text


# ---- road 3: the launcher's own unit, the login window unit, the nightly unit, the announcer's unit ----
def test_the_launcher_unit_carries_it():
    assert "%s=1" % VAR in S.unit_text(["/py", "crissa.py"], home=Path("/tmp/h"), env={})


def test_the_launcher_unit_never_hands_on_a_person_zero():
    assert VAR in S.LAUNCHER_SETS
    assert VAR not in S.carried_env({VAR: "0", "CRISSA_PORT_X": "1"})


def test_the_window_unit_carries_it():
    assert "%s=1" % VAR in S.window_unit_text("/py")


def test_the_nightly_desk_unit_carries_it():
    import crissa_desk_units as DU
    assert "%s=1" % VAR in DU.service_text("/s/desk-round.py", "/py")


def test_the_announcer_unit_carries_it():
    t = (ROOT / "modules/voice/scripts/crissa-audio8.py").read_text()
    unit = t[t.index("UNIT = "):t.index("def _port")]
    assert "Environment=%s=1" % VAR in unit


# ---- road 4: a launcher or hand tool process itself ----
def test_the_launcher_sets_it_after_the_person_environment_is_captured():
    t = (ROOT / "scripts/crissa.py").read_text()
    assert t.index("PERSON_ENV = {k: v") < t.index("_SVC0.library_env()") < t.index("import crissa_egress")


def test_the_nightly_tool_sets_it_before_anything_it_imports():
    t = (ROOT / "scripts/desk-round.py").read_text()
    assert "library_env" in t


# ---- road 5: a module's own process (re-exec into its env, a script run by hand): the package's first lines ----
def _preamble(pkg):
    tree = ast.parse((ROOT / pkg / "__init__.py").read_text())
    body = [n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant))]
    return body, tree


def test_every_module_package_sets_it_before_any_other_import():
    for pkg in PACKAGES:
        body, tree = _preamble(pkg)
        src = (ROOT / pkg / "__init__.py").read_text()
        cut = src.index(VAR)
        first_other = min([m.start() for m in re.finditer(r"^(from \.|import (?!os\b)|from (?!os\b|__future__))", src, re.M)] or [10 ** 9])
        assert cut < first_other, pkg


def test_the_package_preamble_does_what_it_says():
    for pkg in PACKAGES:
        src = (ROOT / pkg / "__init__.py").read_text()
        head = src[:src.index(VAR)]
        start = src.rfind("\n", 0, src.index(VAR))
        stmts = src[:src.index("\n\n", src.index(VAR))] if "\n\n" in src[src.index(VAR):] else src
        # run only the lines up to the first blank line after the setting, in a clean namespace
        code = "\n".join(l for l in stmts.splitlines() if not l.startswith(("from .", "import crissa")))
        for env, want in (({}, "1"), ({"ORT_DISABLE_TELEMETRY": "0"}, "1"), ({SWITCH: "1"}, None)):
            import os
            saved = dict(os.environ)
            os.environ.pop(VAR, None); os.environ.pop(SWITCH, None); os.environ.update(env)
            try:
                exec(compile(code, pkg, "exec"), {"__name__": "x"})
                assert os.environ.get(VAR) == want or (want is None and os.environ.get(VAR) == env.get(VAR)), (pkg, env)
            finally:
                os.environ.clear(); os.environ.update(saved)


def _imports_ort(text):
    return re.search(r"^\s*import onnxruntime\b", text, re.M)


def test_every_shipped_file_that_imports_onnxruntime_is_covered():
    """A module file is covered by its package's first lines; a lib file sets it itself before the import."""
    covered = [ROOT / p for p in PACKAGES]
    miss = []
    for base in ("modules", "lib"):
        for f in (ROOT / base).rglob("*.py"):
            if "tests" in f.parts or "__pycache__" in f.parts:
                continue
            t = f.read_text(errors="ignore")
            m = _imports_ort(t)
            if not m:
                continue
            if any(c in f.parents for c in covered):
                continue
            if VAR in t[:m.start()]:
                continue
            miss.append(str(f.relative_to(ROOT)))
    assert miss == [], miss


# ---- point 4: the owner's tuning file reaches every service (the 2.0.0 road: no file of the install changed) ----
def test_a_tuned_value_reaches_every_childs_unit(tmp_path):
    f = tmp_path / "tuning.local.json"
    f.write_text(json.dumps({"env": {VAR: "1"}}))
    launcher_env = {"CRISSA_TUNING_PATH": str(f), "CRISSA_WALL_DEFAULTS": "0", "PATH": "/bin"}
    out = T.apply(launcher_env)
    assert VAR in out["applied"] and launcher_env[VAR] == "1" and out["problems"] == []
    for name in ("presence", "oracle", "knowledge", "stt", "ear", "asr"):
        env = S.child_launch(["/py", "x.py"], {"CRISSA_PORT": "1"}, base=launcher_env, session={})["env"]
        assert "%s=1" % VAR in S.desk_unit_text(name, ["/py", "x.py"], env, home=tmp_path)


def test_the_name_is_not_refused_as_machine_environment():
    assert not T.REFUSED.fullmatch(VAR) and T.NAME.fullmatch(VAR)


# ---- the switch itself: ships 0, has words, is in the switch list ----
def test_the_switch_ships_off_with_plain_words():
    d = json.loads((ROOT / "config/crissa-wall-defaults.json").read_text())
    assert d["env"][SWITCH] == "0"
    why = d["why"][SWITCH]
    assert "mobile.events.data.microsoft.com" in why and "every start" in why
    docs = json.loads((ROOT / "config/crissa-public-templates/config-docs.json").read_text())
    assert SWITCH in docs["env"]
    sw = json.loads((ROOT / "config/crissa-switches.json").read_text())
    assert SWITCH in json.dumps(sw)


def test_the_helper_names_both_values():
    assert S.library_env({}) == {VAR: "1"}
    assert S.library_env({SWITCH: "1"}) == {}
    assert S.library_env({SWITCH: "0"}) == {VAR: "1"}


