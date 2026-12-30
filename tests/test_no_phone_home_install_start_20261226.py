"""b31 S47: the mediapipe disable is part of every install and every start (lib/crissa_library_disable.py, the launcher's
spawn, the presence and oracle installs). Stand-in files only: nothing starts a real service, no call goes out."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_library_disable as L  # noqa: E402

REL = Path("lib/python3.12/site-packages/mediapipe/tasks/c/libmediapipe.so")


def _standin(path, with_host=True, bad_disabled=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = bytearray(b"\x07" * 4096)
    off = 1000
    if with_host:
        body[off:off + 31] = L.HOST_OLD
    path.write_bytes(bytes(body))
    path.chmod(0o755)
    new = bytes(body[:off]) + L.HOST_NEW + bytes(body[off + 31:])
    dis = hashlib.sha256(new).hexdigest()
    if bad_disabled:
        dis = "0" * 64
    return {"standin": {"file": "x", "original": hashlib.sha256(bytes(body)).hexdigest(), "offset": off,
                        "size": 4096, "disabled": dis}}, bytes(body)


def _env(tmp_path, name="env", **kw):
    prefix = tmp_path / name
    table, body = _standin(prefix / REL, **kw)
    return prefix, prefix / REL, table, body


# ---- point 1: apply() reads its own result back ---------------------------------------------------------------------

def test_apply_refuses_when_the_written_file_is_not_the_tables_disabled_hash(tmp_path):
    prefix, f, table, body = _env(tmp_path, bad_disabled=True)
    assert L.apply(f, table) == "unknown"
    assert f.read_bytes() == body                      # the original is untouched
    assert not list(f.parent.glob("*.kit-tmp"))        # the temporary file is removed
    assert not list(f.parent.glob("*.original-*"))     # nothing was kept either: nothing was replaced


def test_apply_with_a_right_table_still_works_and_keeps_the_original(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    assert L.apply(f, table) == "done"
    assert L.state(f, table) == "disabled"
    assert [p.read_bytes() for p in f.parent.glob("*.original-*")] == [body]


# ---- point 4: restore ------------------------------------------------------------------------------------------------

def test_restore_puts_the_kept_original_back_and_is_idempotent(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    L.apply(f, table)
    assert L.restore(f, table) == "restored"
    assert f.read_bytes() == body
    assert L.restore(f, table) == "already"
    assert [p.read_bytes() for p in f.parent.glob("*.original-*")] == [body]     # the kept copy stays


def test_restore_without_a_kept_copy_or_with_a_changed_one_leaves_the_file_alone(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    L.apply(f, table)
    keep = next(f.parent.glob("*.original-*"))
    disabled_bytes = f.read_bytes()
    keep.write_bytes(b"not the original")
    assert L.restore(f, table) == "unknown"
    assert f.read_bytes() == disabled_bytes
    keep.unlink()
    assert L.restore(f, table) == "unknown"
    assert f.read_bytes() == disabled_bytes


def test_cli_restore(tmp_path, capsys):
    prefix, f, table, body = _env(tmp_path)
    L.apply(f, table)
    L.TABLE.update(table)
    try:
        assert L.main(["--restore", str(f)]) == 0
        assert f.read_bytes() == body
        assert L.main(["--restore", str(f)]) == 0               # idempotent
    finally:
        L.TABLE.pop("standin")
    out = capsys.readouterr().out
    assert "original" in out


# ---- point 2 / 3: the install step and the start gate ------------------------------------------------------------------

def test_files_are_found_under_an_environment_prefix(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    assert L.mediapipe_files([prefix, tmp_path / "nothing"]) == [f]


def test_install_step_says_done_already_and_unknown(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    lines = []
    got = L.install_step([prefix], log=lines.append, env={}, table=table)
    assert got == [(f, "done")] and len(lines) == 1 and "done" in lines[0]
    lines.clear()
    assert L.install_step([prefix], log=lines.append, env={}, table=table) == [(f, "already")]
    assert "already" in lines[0]
    prefix2, f2, table2, body2 = _env(tmp_path, "env2", with_host=False)
    lines.clear()
    got = L.install_step([prefix2], log=lines.append, env={}, table=table)      # a build the table does not know
    assert got == [(f2, "unknown")]
    assert "could not be disabled on this build" in lines[0] and "do not start" in lines[0]
    assert f2.read_bytes() == body2


def test_install_step_leaves_the_library_alone_when_the_user_turned_reporting_on(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    lines = []
    got = L.install_step([prefix], log=lines.append, env={"CRISSA_LIBRARY_TELEMETRY": "1"}, table=table)
    assert got == [(f, "left")] and f.read_bytes() == body and "CRISSA_LIBRARY_TELEMETRY" in lines[0]


def test_start_gate_branches(tmp_path):
    # disabled: starts
    prefix, f, table, body = _env(tmp_path)
    L.apply(f, table)
    assert L.start_refusal([prefix], env={}, table=table) == ""
    # original: applied once, looked at again, starts
    L.restore(f, table)
    assert L.state(f, table) == "original"
    assert L.start_refusal([prefix], env={}, table=table) == ""
    assert L.state(f, table) == "disabled"
    # original but the apply does not take: refused
    L.restore(f, table)
    why = L.start_refusal([prefix], env={}, table=table, apply_fn=lambda p, t=None: "unknown")
    assert why and "not start" in why and "usage reporting" in why
    # unknown build: refused, left alone
    prefix2, f2, table2, body2 = _env(tmp_path, "env2", with_host=False)
    why = L.start_refusal([prefix2], env={}, table=table)
    assert why and f2.read_bytes() == body2
    # no library at all: nothing to report from, starts
    assert L.start_refusal([tmp_path / "empty"], env={}, table=table) == ""


def test_start_gate_with_reporting_switch_on_never_blocks_and_gives_the_original_back(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    L.apply(f, table)
    assert L.start_refusal([prefix], env={"CRISSA_LIBRARY_TELEMETRY": "1"}, table=table) == ""
    assert f.read_bytes() == body                       # the User asked for reporting: the kept original is back
    prefix2, f2, table2, body2 = _env(tmp_path, "env2", with_host=False)
    assert L.start_refusal([prefix2], env={"CRISSA_LIBRARY_TELEMETRY": "1"}, table=table) == ""


def test_the_switch_reads_exactly_one(tmp_path):
    prefix, f, table, body = _env(tmp_path)
    for v in ("0", "", "yes", "on", "true", "2"):
        assert L.telemetry_on({"CRISSA_LIBRARY_TELEMETRY": v}) is False
    assert L.telemetry_on({"CRISSA_LIBRARY_TELEMETRY": " 1 "}) is True


# ---- the launcher's spawn ---------------------------------------------------------------------------------------------

def _launcher():
    spec = importlib.util.spec_from_file_location("crissa_launcher_s47", ROOT / "scripts" / "crissa.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def launcher():
    return _launcher()


def _group(launcher, tmp_path):
    import crissa_procs as P
    home = tmp_path / "home"
    (home / "logs").mkdir(parents=True)
    table = P.Table(home)
    g = launcher.Group(home / "logs", table)
    started = []
    g._spawn_popen = lambda name, argv, env, port, log: started.append(name) or "proc"      # nothing real starts
    return g, table, started, home


def test_spawn_refuses_presence_and_oracle_when_the_gate_says_no_and_says_why(launcher, tmp_path, monkeypatch):
    g, table, started, home = _group(launcher, tmp_path)
    monkeypatch.setattr(L, "start_refusal", lambda prefixes, env=None, **kw: "face library: usage reporting could not be disabled")
    for name in ("presence", "oracle"):
        assert g.spawn(name, ["python", "x.py"], {}, 8219) is None
        c = table.child(name)
        assert c["state"] == "refused" and "usage reporting" in c["why"]
        assert "usage reporting" in (home / "logs" / ("%s.log" % name)).read_text()
        assert name not in g.procs
    assert started == []


def test_spawn_starts_presence_and_oracle_when_the_gate_allows(launcher, tmp_path, monkeypatch):
    g, table, started, home = _group(launcher, tmp_path)
    monkeypatch.setattr(L, "start_refusal", lambda prefixes, env=None, **kw: "")
    assert g.spawn("presence", ["python", "x.py"], {}, 8219) == "proc"
    assert g.spawn("oracle", ["python", "x.py"], {}, 8220) == "proc"
    assert started == ["presence", "oracle"]


def test_spawn_never_asks_the_gate_for_other_lanes(launcher, tmp_path, monkeypatch):
    g, table, started, home = _group(launcher, tmp_path)
    monkeypatch.setattr(L, "start_refusal", lambda *a, **k: pytest.fail("asked for a lane with no face library"))
    for name in ("player", "stt", "knowledge", "camera"):
        g.spawn(name, ["python", "x.py"], {}, 1)
    assert started == ["player", "stt", "knowledge", "camera"]


def test_spawn_looks_in_the_presence_env_and_the_programs_own_env(launcher, tmp_path, monkeypatch):
    g, table, started, home = _group(launcher, tmp_path)
    seen = []
    monkeypatch.setattr(L, "start_refusal", lambda prefixes, env=None, **kw: seen.append([str(p) for p in prefixes]) or "")
    g.spawn("oracle", [str(tmp_path / "venv" / "bin" / "python"), "x.py"], {}, 1)
    assert str(home / "presence" / "env") in seen[0] and str(tmp_path / "venv") in seen[0]


def test_a_refused_start_is_one_log_line_when_it_repeats(launcher, tmp_path, monkeypatch):
    g, table, started, home = _group(launcher, tmp_path)
    monkeypatch.setattr(L, "start_refusal", lambda prefixes, env=None, **kw: "same reason")
    for _ in range(3):
        g.spawn("presence", ["python", "x.py"], {}, 1)
    assert (home / "logs" / "presence.log").read_text().count("same reason") == 1


# ---- the installs ------------------------------------------------------------------------------------------------------

def _load_pkg(modname, path, pkgdir):
    sys.path.insert(0, str(pkgdir))
    for k in [k for k in sys.modules if k.startswith(modname.split(".")[0])]:
        del sys.modules[k]
    import importlib
    return importlib.import_module(modname)


def test_presence_make_env_runs_the_disable_after_the_pip_step(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path / "zh"))
    S = _load_pkg("crissa_presence.setup", None, ROOT / "modules" / "presence")
    calls = []
    steps = []
    monkeypatch.setattr(S, "_egress", lambda: type("E", (), {"refuse_install": staticmethod(lambda *a: None)}))
    monkeypatch.setattr(S, "ENV", tmp_path / "penv")
    (tmp_path / "penv" / "bin").mkdir(parents=True)
    (tmp_path / "penv" / "bin" / "python").write_text("")
    import crissa_library_disable as LD
    monkeypatch.setattr(LD, "install_step", lambda prefixes, log=print, **kw: steps.append(([str(p) for p in prefixes], len(calls))) or [])
    monkeypatch.setattr(S, "_lib_disable", lambda: LD)
    S.make_env(run=lambda cmd: calls.append(cmd), log=lambda m: None)
    assert steps and steps[0][0] == [str(tmp_path / "penv")] and steps[0][1] >= 1      # after the pip call


def test_oracle_install_runs_the_disable_for_the_environments_it_can_run_in(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_HOME", str(tmp_path / "zh"))
    S = _load_pkg("crissa_oracle.setup", None, ROOT / "modules" / "oracle")
    import crissa_library_disable as LD
    steps = []
    monkeypatch.setattr(LD, "install_step", lambda prefixes, log=print, **kw: steps.append([str(p) for p in prefixes]) or [])
    monkeypatch.setattr(S, "_lib_disable", lambda: LD)
    monkeypatch.setattr(S, "LANDMARKER", tmp_path / "lm.task")
    (tmp_path / "lm.task").write_text("x")
    monkeypatch.setattr(S, "AURAFACE", tmp_path / "af.onnx")
    S.install(fetch=lambda *a: None, env={}, log=lambda m: None)
    assert steps and str(tmp_path / "zh" / "presence" / "env") in steps[0] and str(Path(sys.prefix)) in steps[0]


# ---- vendoring and the words ----------------------------------------------------------------------------------------

def test_the_standalone_modules_carry_the_helper_through_the_vendor_map():
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8"))["packages"]
    for name, mod in (("crissa-presence", "presence"), ("crissa-oracle", "oracle")):
        v = pk[name]["vendor"]
        assert v.get("lib/crissa_library_disable.py") == "modules/%s/crissa_%s/crissa_library_disable.py" % (mod, mod)


def test_the_switch_words_name_both_libraries_and_the_restore():
    why = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))["why"]["CRISSA_LIBRARY_TELEMETRY"]
    docs = json.loads((ROOT / "config" / "crissa-public-templates" / "config-docs.json").read_text(encoding="utf-8"))
    row = next(v["CRISSA_LIBRARY_TELEMETRY"] for v in docs.values() if isinstance(v, dict) and "CRISSA_LIBRARY_TELEMETRY" in v)
    for text in (why, row["what"]):
        low = text.lower()
        assert "onnxruntime" in low and "mediapipe" in low and "play.googleapis.com" in text
        assert "0.10.21" not in text                       # the old "the kit pins the build before it" sentence is gone
    assert "--restore" in why and "do not start" in why.lower()


def test_every_known_build_row_is_well_formed_and_the_1_2_3_row_is_the_measured_one():
    for name, row in L.TABLE.items():
        assert len(row["original"]) == len(row["disabled"]) == 64 and row["original"] != row["disabled"]
        assert 0 < row["offset"] and row["offset"] + 31 <= row["size"]
    r = L.TABLE["mediapipe-1.2.3-linux-x86_64"]
    assert (r["size"], r["offset"]) == (127908512, 10095632) and r["original"].startswith("7ce8b231")
