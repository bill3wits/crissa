"""Clean House (build 28, part B4; lib/crissa_clean_house.py). TMP ROOTS ONLY: every size reader and every remover takes its
roots by injection, so nothing outside a test's own temp folder is measured or deleted."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_item_update_20261210 as T  # noqa: E402
import crissa_clean_house as ch  # noqa: E402
import crissa_item_update as iu  # noqa: E402
import crissa_render_runner as rr  # noqa: E402

NOW = T.NOW


def _w(p: Path, n: int, text=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * n)
    return p


@pytest.fixture
def world(tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    T._install(h, "v0.46.2", current="v0.46.2")
    it, w = T._item(tmp_path)
    assert iu.update(it)["ok"]                                       # v0.46.3 current, v0.46.2 previous
    T._old(h, "v0.40.0", 5000)                                       # an older version
    base = h / "render" / "runner"
    (base / "v0.45.0.tmp").mkdir()
    _w(base / "v0.45.0.tmp" / "blob", 700)
    models = h / "render" / "models"
    _w(models / "checkpoints" / "sdxl.safetensors", 4000)
    _w(models / "checkpoints" / "spare.safetensors", 3000)
    _w(models / ".partial" / "checkpoints" / "half.safetensors", 900)
    packs = h / "packs"
    _w(packs / "krew" / "v1" / "f", 600)
    _w(packs / "krew" / "v2" / "f", 650)
    (packs / "krew" / "install.json").write_text(json.dumps({"tag": "v2"}))
    _w(packs / "krew" / ".incoming-v3" / "f", 100)
    rel = tmp_path / "releases"
    for v, n in (("1.0.20", 800), ("1.0.27", 900)):
        _w(rel / ("r" + v) / "kit.tar.gz", n)
        (rel / ("r" + v) / "release.json").write_text(json.dumps({"version": v}))
    logs = h / "logs"
    old = _w(logs / "old.log", 300)
    os.utime(old, (NOW - 40 * 86400, NOW - 40 * 86400))
    new = _w(logs / "new.log", 200)
    os.utime(new, (NOW - 86400, NOW - 86400))
    audit = _w(logs / "security.jsonl", 111)
    os.utime(audit, (NOW - 90 * 86400, NOW - 90 * 86400))
    install = tmp_path / "install"
    _w(install / "VERSION", 6)
    (h / "agent.json").write_text(json.dumps({"model": "sdxl"}))
    roots = ch.Roots(home=h, items=[it], releases=rel, running_version="1.0.27", models=models, install=install,
                     config_texts=lambda: [(h / "agent.json").read_text()], now=lambda: NOW)
    return roots, tmp_path


def _by(rows):
    return {x["id"]: x for x in rows}


def test_each_row_kind_appears_with_the_right_size(world):
    roots, _ = world
    rows = _by(ch.survey(roots)["rows"])
    assert rows["version:render-runner:v0.40.0"]["bytes"] == 5000 and rows["version:render-runner:v0.40.0"]["removable"]
    assert rows["partial:runner:v0.45.0.tmp"]["bytes"] == 700
    assert rows["partial:model:checkpoints/half.safetensors"]["bytes"] == 900
    assert rows["partial:pack:krew/.incoming-v3"]["bytes"] == 100
    assert rows["pack:krew/v1"]["bytes"] == 600 and rows["pack:krew/v1"]["removable"]
    assert rows["release:r1.0.20"]["bytes"] == 800 + len(json.dumps({"version": "1.0.20"})) and rows["release:r1.0.20"]["removable"]
    assert rows["log:old.log"]["bytes"] == 300 and rows["log:old.log"]["removable"]
    assert rows["model:checkpoints/spare.safetensors"]["bytes"] == 3000
    for k in ("kind", "title", "path", "in_use", "why_kept", "removable"):
        assert k in rows["log:old.log"]


def test_kept_rows_say_why(world):
    roots, _ = world
    rows = _by(ch.survey(roots)["rows"])
    assert rows["version:render-runner:v0.46.3"]["in_use"] and not rows["version:render-runner:v0.46.3"]["removable"]
    assert "Go back" in rows["version:render-runner:v0.46.2"]["why_kept"] and not rows["version:render-runner:v0.46.2"]["removable"]
    assert not rows["pack:krew/v2"]["removable"] and rows["pack:krew/v2"]["in_use"]
    assert not rows["release:r1.0.27"]["removable"]
    assert "log:new.log" not in rows and "log:security.jsonl" not in rows


def test_old_versions_come_from_the_prune_dry_list(world, monkeypatch):
    roots, _ = world
    seen = []
    real = iu.prune_old
    monkeypatch.setattr(iu, "prune_old", lambda it, *a, **k: (seen.append(k), real(it, *a, **k))[1])
    ch.survey(roots)
    assert seen and all(not k.get("confirm") for k in seen)


def test_a_model_named_by_the_config_is_in_use_and_cannot_be_removed(world):
    roots, _ = world
    rows = _by(ch.survey(roots)["rows"])
    m = rows["model:checkpoints/sdxl.safetensors"]
    assert m["in_use"] and not m["removable"] and m["why_kept"]
    got = ch.remove(roots, [], ["model:checkpoints/sdxl.safetensors"], confirm=True)
    assert got["removed"] == [] and (roots.models / "checkpoints" / "sdxl.safetensors").is_file()


def test_an_unreadable_config_makes_every_model_in_use(world):
    roots, _ = world

    def boom():
        raise OSError("no")
    roots.config_texts = boom
    assert all(x["in_use"] for x in ch.survey(roots)["rows"] if x["kind"] == "model")


def test_models_are_never_in_the_default_selection_nor_the_freeable_total(world):
    roots, _ = world
    s = ch.survey(roots)
    sel = ch.default_selection(s["rows"])
    assert sel and not any(i.startswith("model:") for i in sel)
    assert s["models"] == 3000
    assert s["freeable"] == sum(x["bytes"] for x in s["rows"] if x["removable"] and x["kind"] != "model")


def test_a_model_is_removed_only_by_its_own_tick(world):
    roots, _ = world
    spare = roots.models / "checkpoints" / "spare.safetensors"
    got = ch.remove(roots, ["model:checkpoints/spare.safetensors"], confirm=True)      # asked as an ordinary id
    assert spare.is_file() and got["removed"] == []
    got = ch.remove(roots, [], ["model:checkpoints/spare.safetensors"], confirm=True)
    assert got["removed"] == ["model:checkpoints/spare.safetensors"] and got["freed"] == 3000 and not spare.exists()


def test_remove_removes_the_ticked_ones_and_a_second_survey_shows_the_room_freed(world):
    roots, _ = world
    before = ch.survey(roots)
    ids = ch.default_selection(before["rows"])
    got = ch.remove(roots, ids, confirm=True)
    assert got["ok"] and got["freed"] == before["freeable"] and sorted(got["removed"]) == sorted(ids)
    after = ch.survey(roots)
    assert after["freeable"] == 0 and not (roots.items[0].base / "v0.40.0").exists()
    assert (roots.items[0].base / "v0.46.3").is_dir() and (roots.items[0].base / "v0.46.2").is_dir()
    assert (roots.home / "packs" / "krew" / "install.json").is_file() and (roots.home / "agent.json").is_file()
    assert (roots.home / "logs" / "security.jsonl").is_file() and (roots.install / "VERSION").is_file()


def test_without_confirm_nothing_goes(world):
    roots, _ = world
    got = ch.remove(roots, ["log:old.log"])
    assert not got["ok"] and (roots.home / "logs" / "old.log").exists()


def test_in_use_rows_cannot_be_removed_even_if_asked(world):
    roots, _ = world
    asked = ["version:render-runner:v0.46.3", "version:render-runner:v0.46.2", "pack:krew/v2", "release:r1.0.27"]
    got = ch.remove(roots, asked, confirm=True)
    assert got["removed"] == [] and got["freed"] == 0 and len(got["lines"]) == 4
    assert (roots.items[0].base / "v0.46.3").is_dir() and (roots.home / "packs" / "krew" / "v2").is_dir()


def test_a_forged_id_is_ignored(world, tmp_path):
    roots, tp = world
    victim = _w(tp / "precious.txt", 10)
    got = ch.remove(roots, ["log:../../precious.txt", "nonsense", str(victim), "../precious.txt"], confirm=True)
    assert got["removed"] == [] and victim.exists()


def test_a_path_that_resolves_outside_the_roots_is_refused(world, tmp_path):
    roots, tp = world
    ok, why = ch._remove_path(roots, tp / "precious.txt")
    assert not ok
    victim = _w(tp / "precious.txt", 10)
    ok, why = ch._remove_path(roots, victim)
    assert not ok and "outside" in why and victim.exists()
    ok, why = ch._remove_path(roots, roots.home / "logs" / ".." / ".." / "precious.txt")
    assert not ok and victim.exists()


def test_a_symlink_is_refused_and_its_target_is_untouched(world):
    roots, tp = world
    outside = tp / "outside"
    _w(outside / "precious", 10)
    link = roots.home / "logs" / "link.log"
    link.symlink_to(outside / "precious")
    old = time.time() - 86400 * 400
    rows = _by(ch.survey(roots)["rows"])
    assert "log:link.log" not in rows
    ok, why = ch._remove_path(roots, link)
    assert not ok and "link" in why and (outside / "precious").exists() and link.is_symlink()
    dl = roots.home / "packs" / "krew" / "v9"
    dl.symlink_to(outside, target_is_directory=True)
    ok, why = ch._remove_path(roots, dl)
    assert not ok and (outside / "precious").exists()
    del old


def test_a_link_inside_a_root_pointing_out_cannot_be_walked_through(world):
    roots, tp = world
    outside = tp / "outside2"
    _w(outside / "precious", 10)
    (roots.home / "logs" / "sub").symlink_to(outside, target_is_directory=True)
    ok, why = ch._remove_path(roots, roots.home / "logs" / "sub" / "precious")
    assert not ok and (outside / "precious").exists()


def test_the_roots_themselves_the_home_and_the_install_are_never_removed(world):
    roots, _ = world
    for p in (roots.home, roots.home / "logs", roots.home / "packs", roots.items[0].base, roots.models, roots.install,
              roots.home / "agent.json", roots.home / "render"):
        ok, why = ch._remove_path(roots, p)
        assert not ok, p
    assert (roots.home / "agent.json").is_file() and roots.install.is_dir()


def test_an_install_inside_an_allowed_root_is_still_refused(world):
    roots, _ = world
    roots.install = roots.releases / "r1.0.20"
    ok, why = ch._remove_path(roots, roots.releases / "r1.0.20")
    assert not ok and "install" in why


def test_one_failure_does_not_stop_the_rest(world, monkeypatch):
    roots, _ = world
    real = ch._remove_path

    def flaky(r, p):
        if str(p).endswith("old.log"):
            return False, "it could not be removed (busy)"
        return real(r, p)
    monkeypatch.setattr(ch, "_remove_path", flaky)
    got = ch.remove(roots, ["log:old.log", "pack:krew/v1"], confirm=True)
    assert got["removed"] == ["pack:krew/v1"] and any(not l["ok"] for l in got["lines"])


def test_versions_and_partials_wait_while_the_item_is_busy(world):
    roots, tp = world
    roots.items[0].busy = lambda: "A render job is running."
    got = ch.remove(roots, ["version:render-runner:v0.40.0", "log:old.log"], confirm=True)
    assert got["removed"] == ["log:old.log"] and (roots.items[0].base / "v0.40.0").is_dir()
    assert any("render job" in l["why"] for l in got["lines"])


def test_a_build_lock_protects_an_unfinished_build(world):
    roots, _ = world
    (roots.items[0].base / "v0.45.0.build.lock").write_text(json.dumps({"pid": os.getpid(), "started": NOW}))
    assert "partial:runner:v0.45.0.tmp" not in _by(ch.survey(roots)["rows"])


def test_the_timer_switch_ships_off_and_nothing_here_reads_it():
    wd = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text())
    assert wd["env"].get("CRISSA_CLEAN_HOUSE_TIMER") == "0"
    assert "nothing is ever cleaned by itself" in wd["why"]["CRISSA_CLEAN_HOUSE_TIMER"]
    src = (ROOT / "lib" / "crissa_clean_house.py").read_text()
    assert "os.environ" not in src and "systemctl" not in src and "CRISSA_CLEAN_HOUSE_TIMER" in src
