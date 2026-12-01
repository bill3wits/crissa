"""S1 stage 1 (2026-11-07): FACE_BANKS from the installed libraries' packs, switch CRISSA_LIBRARY_HOTSWAP (default OFF)."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_library_banks as LB  # noqa: E402
import crissa_hub_install as HI  # noqa: E402

COND = (ROOT / "scripts" / "house-conductor.py").read_text()


def _lib(ld, key, **pack):
    d = ld / key
    d.mkdir(parents=True)
    (d / "inventory.json").write_text("{}")
    (d / "pack.json").write_text(json.dumps(dict(schema="x", key=key, **pack)))
    return d


def test_off_is_the_env_table_exactly(tmp_path, monkeypatch):
    monkeypatch.delenv(LB.SWITCH, raising=False)
    ld = tmp_path / "libraries"
    _lib(ld, "bash-visit", face="bash")
    env = {"lila": tmp_path / "lila-poses"}
    assert LB.build(env, tmp_path / "pose", ld) == env


def test_on_with_no_face_is_identical(tmp_path, monkeypatch):
    monkeypatch.setenv(LB.SWITCH, "1")
    ld = tmp_path / "libraries"
    _lib(ld, "crissa-mobile", kind="agent")
    _lib(ld, "denim")
    env = {"lila": tmp_path / "lila-poses"}
    assert LB.build(env, tmp_path / "pose", ld) == env
    assert LB.build({}, tmp_path / "pose", tmp_path / "nothing") == {}


def test_on_adds_a_face_and_env_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(LB.SWITCH, "1")
    ld = tmp_path / "libraries"
    b = _lib(ld, "bash-visit", face="Bash")
    _lib(ld, "lila-visit", face="lila")
    env = {"lila": tmp_path / "lila-poses"}
    got = LB.build(env, tmp_path / "pose", ld)
    assert got == {"lila": tmp_path / "lila-poses", "bash": b}


def test_worn_library_never_a_bank_and_bad_packs_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv(LB.SWITCH, "1")
    ld = tmp_path / "libraries"
    w = _lib(ld, "worn", face="worn")
    _lib(ld, "bad-face", face="../x")
    (ld / "junk").mkdir()
    (ld / "junk" / "pack.json").write_text("{nope")
    assert LB.build({}, w, ld) == {}


def test_rescan_picks_up_a_pack_installed_later(tmp_path, monkeypatch):
    monkeypatch.setenv(LB.SWITCH, "1")
    ld = tmp_path / "libraries"
    ld.mkdir()
    assert LB.build({}, tmp_path / "pose", ld) == {}
    d = _lib(ld, "visit", face="bash")
    assert LB.build({}, tmp_path / "pose", ld) == {"bash": d}


def test_install_writes_the_new_fields_only_when_given(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "inventory.json").write_text("{}")
    plain = HI.install(src, "plain", home=tmp_path / "h", now=0)["receipt"]
    assert not {"kind", "face", "host", "clips", "seal"} & set(plain)
    r = HI.install(src, "visit", home=tmp_path / "h", now=0, kind="visitor", face="Bash",
                   host={"key": "crissa-desk-v2"}, clips={"talk": ["a"]})["receipt"]
    assert (r["kind"], r["face"], r["host"], r["clips"]) == ("visitor", "bash", {"key": "crissa-desk-v2"}, {"talk": ["a"]})
    with pytest.raises(HI.Refused):
        HI.install(src, "v2", home=tmp_path / "h", kind="nonsense")
    with pytest.raises(HI.Refused):
        HI.install(src, "v3", home=tmp_path / "h", face="../x")


def test_conductor_wiring_is_pinned():
    assert COND.count("def rescan_face_banks(") == 1
    assert COND.count('if head == "/v1/library" and body.get("rescan") and crissa_library_banks.enabled():') == 1
    # the boot call is switch-guarded; off, FACE_BANKS is the env loop's table untouched
    assert re.search(r"if crissa_library_banks\.enabled\(\):\n    rescan_face_banks\(\)", COND)
    # the rescan verb sits BEFORE the library-sync gate that also owns /v1/library
    assert COND.index('body.get("rescan")') < COND.index('if head in ("/v1/library", "/v1/library/sync")')


def test_snapshot_is_taken_after_the_lila_lips_bank(tmp_path, monkeypatch):
    """review 1c 11-07: a pack-shaped env (not IS_HOUSE) adds FACE_BANKS['lila'] in the LIPS block; the rescan must keep it."""
    # source order: the Lila block, THEN the snapshot, rescan def and boot call
    assert COND.index('FACE_BANKS["lila"] = _LILA_BANK') < COND.index("_ENV_FACE_BANKS: dict[str, Path] = dict(FACE_BANKS)")
    assert COND.index("def rescan_face_banks(") < COND.index("\nif crissa_library_banks.enabled():\n    rescan_face_banks()")
    # behaviour: a table that already holds her bank survives every rescan, with and without a pack face
    monkeypatch.setenv(LB.SWITCH, "1")
    ld = tmp_path / "libraries"
    lila = tmp_path / "lila-poses"
    snapshot = {"lila": lila}
    assert LB.build(snapshot, tmp_path / "pose", ld) == snapshot
    d = _lib(ld, "visit", face="bash")
    assert LB.build(snapshot, tmp_path / "pose", ld) == {"lila": lila, "bash": d}
    # a pack naming her face never replaces the lips bank
    _lib(ld, "lila-pack", face="lila")
    assert LB.build(snapshot, tmp_path / "pose", ld)["lila"] == lila


def test_rescan_leaves_the_lips_only_set_alone():
    body = COND[COND.index("def rescan_face_banks("):COND.index("\nif crissa_library_banks.enabled():\n    rescan_face_banks()")]
    assert "LIPS_ONLY_BANKS" not in body
