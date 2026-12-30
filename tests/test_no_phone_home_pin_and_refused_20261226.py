"""b31 S48: the face library is pinned to a build the kit knows wherever the kit installs it; a refused lane reads as 'refused' with its
plain why; the start gate drilled on a scratch launcher group with stand-in programs and stand-in library files. Nothing real starts,
no call goes out."""
from __future__ import annotations

import hashlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_library_disable as L  # noqa: E402
import crissa_procs as P  # noqa: E402

REL = Path("lib/python3.12/site-packages/mediapipe/tasks/c/libmediapipe.so")

# Builds of the 0.x line carry NO libmediapipe.so (the reporter lives only in that file of the 1.x wheels); the id module's pin is
# one of them. Checked on the owner's id environment 26 Dec (no libmediapipe.so under it). A build named here is not in TABLE on purpose.
NO_SHARED_FILE_BUILDS = {"0.10.21"}


def _table_versions() -> set:
    return {re.match(r"mediapipe-(\d[\d.]*)-", k).group(1) for k in L.TABLE}


def _install_roads() -> list:
    """[(where, spec)] for every place the kit's own files name the mediapipe package for an install."""
    roads = []
    for f in sorted((ROOT / "modules").glob("*/*/setup.py")):
        for m in re.finditer(r"""["']mediapipe([^"']*)["']""", f.read_text(encoding="utf-8")):
            roads.append((str(f.relative_to(ROOT)), m.group(1)))
    for f in sorted((ROOT / "modules").glob("*/locks/*")):
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^mediapipe(\S*?)(?:\s|\\|$)", line)
            if m:
                roads.append((str(f.relative_to(ROOT)), m.group(1)))
    for f in sorted((ROOT / "scripts").glob("*")):
        if f.suffix in (".sh", ".py") and f.is_file():
            for m in re.finditer(r"""pip3?\s+install[^\n"']*\bmediapipe([=<>~!][^\s"']*)?""", f.read_text(encoding="utf-8", errors="ignore")):
                roads.append((str(f.relative_to(ROOT)), m.group(1) or ""))
    return roads


def test_every_install_road_names_mediapipe_at_one_exact_version_the_table_knows():
    roads = _install_roads()
    assert len(roads) >= 8, roads                      # the scan found the oracle, presence (fallback, .in, locks) and id roads
    known = _table_versions()
    bad = []
    for where, spec in roads:
        m = re.fullmatch(r"==(\d[\w.]*)", spec)
        if not m or (m.group(1) not in known and m.group(1) not in NO_SHARED_FILE_BUILDS):
            bad.append((where, spec or "(no version)"))
    assert not bad, "install roads naming a mediapipe build with no TABLE row: %s" % bad


def test_the_oracle_pins_the_build_the_owners_player_holds():
    sys.path.insert(0, str(ROOT / "modules" / "oracle"))
    for k in [k for k in sys.modules if k.startswith("crissa_oracle")]:
        del sys.modules[k]
    import importlib
    S = importlib.import_module("crissa_oracle.setup")
    assert "mediapipe==1.2.3" in S.PACKAGES and "mediapipe" not in S.PACKAGES


def test_presence_stays_at_its_locks_build_on_every_road():
    sys.path.insert(0, str(ROOT / "modules" / "presence"))
    for k in [k for k in sys.modules if k.startswith("crissa_presence")]:
        del sys.modules[k]
    import importlib
    S = importlib.import_module("crissa_presence.setup")
    assert "mediapipe==1.1.0" in S.pins()


# ---- the refused state on the panel's table -------------------------------------------------------------------------------

WHY = "This face library's usage reporting could not be disabled on this build (/x/libmediapipe.so): the face programs do not start until it is, unless you turn CRISSA_LIBRARY_TELEMETRY on."


def test_a_refused_lane_is_drawn_as_refused_with_its_why_not_as_exited():
    t = P.tile("presence", {"state": "refused", "why": WHY}, True, "")
    assert t["sub"] == "refused" and t["note"] == WHY
    assert t["health"] == "bad" and t["active"] == "failed"      # a lane that is not running and needs a look
    assert "exited" not in t["sub"] and "exited" not in t["note"]


def test_a_refused_lane_with_a_gone_launcher_keeps_the_launchers_words():
    t = P.tile("oracle", {"state": "refused", "why": WHY}, False, "launcher gone")
    assert t["active"] == "inactive" and WHY in t["note"]


# ---- the start gate drilled on a scratch launcher group --------------------------------------------------------------------

def _launcher():
    spec = importlib.util.spec_from_file_location("crissa_launcher_s48", ROOT / "scripts" / "crissa.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _standin_table(path, state):
    """A stand-in libmediapipe.so in `state` and the table row that knows it. Returns (table, original body)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = bytearray(b"\x07" * 4096)
    off = 1000
    body[off:off + 31] = L.HOST_OLD
    new = bytes(body[:off]) + L.HOST_NEW + bytes(body[off + 31:])
    table = {"standin-1.0": {"file": "x", "original": hashlib.sha256(bytes(body)).hexdigest(), "offset": off, "size": 4096,
                             "disabled": hashlib.sha256(new).hexdigest()}}
    if state == "disabled":
        path.write_bytes(new)
    elif state == "original":
        path.write_bytes(bytes(body))
    else:                                              # an unknown build: the address is not where the table says
        junk = bytearray(b"\x09" * 4096)
        path.write_bytes(bytes(junk))
    path.chmod(0o755)
    return table, bytes(body)


def _drill(tmp_path, monkeypatch, state, switch=None):
    launcher = _launcher()
    home = tmp_path / "home"
    (home / "logs").mkdir(parents=True)
    so = home / "presence" / "env" / REL
    table, body = _standin_table(so, state)
    monkeypatch.setattr(L, "TABLE", table)
    if switch is None:
        monkeypatch.delenv("CRISSA_LIBRARY_TELEMETRY", raising=False)
    else:
        monkeypatch.setenv("CRISSA_LIBRARY_TELEMETRY", switch)
    tab = P.Table(home)
    g = launcher.Group(home / "logs", tab)
    started = []
    g._spawn_popen = lambda name, argv, env, port, log: started.append(name) or "proc"          # a stand-in program
    return g, tab, started, home, so, body


@pytest.mark.parametrize("lane", ["presence", "oracle"])
def test_drill_disabled_starts(tmp_path, monkeypatch, lane):
    g, tab, started, home, so, body = _drill(tmp_path, monkeypatch, "disabled")
    disabled = so.read_bytes()
    assert g.spawn(lane, ["python", "x.py"], {}, 1) == "proc"
    assert started == [lane] and so.read_bytes() == disabled


@pytest.mark.parametrize("lane", ["presence", "oracle"])
def test_drill_original_is_closed_then_starts(tmp_path, monkeypatch, lane):
    g, tab, started, home, so, body = _drill(tmp_path, monkeypatch, "original")
    assert g.spawn(lane, ["python", "x.py"], {}, 1) == "proc"
    assert started == [lane] and L.state(so) == "disabled" and so.read_bytes() != body


@pytest.mark.parametrize("lane", ["presence", "oracle"])
def test_drill_unknown_is_not_started_and_the_table_says_why(tmp_path, monkeypatch, lane):
    g, tab, started, home, so, body = _drill(tmp_path, monkeypatch, "unknown")
    before = so.read_bytes()
    assert g.spawn(lane, ["python", "x.py"], {}, 1) is None
    assert started == [] and so.read_bytes() == before
    c = tab.child(lane)
    assert c["state"] == "refused" and "usage reporting could not be disabled" in c["why"]
    view = P.view(home)                                # what the panel's table then draws
    t = [t for t in view["tiles"] if t["proc"] == lane][0]
    assert t["sub"] == "refused" and "face programs do not start" in t["note"]
    assert "usage reporting could not be disabled" in (home / "logs" / ("%s.log" % lane)).read_text()


@pytest.mark.parametrize("lane", ["presence", "oracle"])
def test_drill_with_the_users_switch_the_original_is_put_back_and_starts(tmp_path, monkeypatch, lane):
    g, tab, started, home, so, body = _drill(tmp_path, monkeypatch, "disabled", switch="1")
    assert L.state(so) == "disabled"
    # the kept original is needed to put it back: the apply made it when the file was closed by the kit; make it the same way here
    so.write_bytes(body)
    assert L.apply(so) == "done" and L.state(so) == "disabled"
    assert g.spawn(lane, ["python", "x.py"], {}, 1) == "proc"
    assert started == [lane] and so.read_bytes() == body
    # and an unknown build never blocks with the switch on
    g2, tab2, started2, home2, so2, body2 = _drill(tmp_path / "b", monkeypatch, "unknown", switch="1")
    assert g2.spawn(lane, ["python", "x.py"], {}, 1) == "proc" and started2 == [lane]
