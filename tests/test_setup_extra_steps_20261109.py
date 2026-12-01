"""Start at power-on, Your phone, Security: three walked Setup steps after Your hours (the User 2026-11-09), Security On
pre-selected on a high-end machine with a turning camera and applied after her loops are built plus a delay."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_home as zh  # noqa: E402
import crissa_init as zi  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _home(tmp_path, *, motor=True, tier="local", permission="allow"):
    (tmp_path / "presence").mkdir(parents=True, exist_ok=True)
    (tmp_path / "presence" / "camera-kind.json").write_text(json.dumps({"kind": "motor" if motor else "fixed", "fixed": not motor}))
    (tmp_path / "machine.json").write_text(json.dumps({"tier": tier, "permission": permission}))
    return tmp_path


def _not_house(monkeypatch):
    monkeypatch.setattr(zh, "is_house", lambda *a, **k: False)
    monkeypatch.setattr(zi.crissa_home, "is_house", lambda *a, **k: False)
    for k in ("CRISSA_SECURITY_HIGH_END_ON", "CRISSA_SECURITY_AFTER_LOADING", "CRISSA_SETUP_EXTRA_STEPS",
              "CRISSA_SECURITY_DEFAULT_IDONLY", "CRISSA_LAPTOP_SECURITY_OFF", "CRISSA_SECURITY_DELAY_S", "CRISSA_SECURITY_MAX_WAIT_S"):
        monkeypatch.delenv(k, raising=False)


# ── the default ─────────────────────────────────────────────────────────────────────────────────────────────────────
def test_on_is_preselected_only_with_a_turning_camera_and_a_high_end_machine(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    assert zh.security_setup_default(home_dir=_home(tmp_path)) == "on"
    d = tmp_path / "fixed"
    assert zh.security_setup_default(home_dir=_home(d, motor=False)) == zh.security_default(home_dir=d), "a fixed camera: the old default"
    d2 = tmp_path / "split"
    assert zh.security_setup_default(home_dir=_home(d2, tier="split")) == zh.security_default(home_dir=d2)
    d3 = tmp_path / "skipped"
    assert zh.security_setup_default(home_dir=_home(d3, tier="", permission="skip")) == zh.security_default(home_dir=d3), \
        "a skipped check measured nothing: not high-end"
    monkeypatch.setenv("CRISSA_SECURITY_HIGH_END_ON", "0")
    assert zh.security_setup_default(home_dir=_home(tmp_path / "k")) == zh.security_default(home_dir=tmp_path / "k")


# ── applied after loading ───────────────────────────────────────────────────────────────────────────────────────────
def _loading(monkeypatch, done_at, home=None):
    """The mouth-patch build as its own progress.json says: running (this process's pid) until `done_at`, then done."""
    import os as _os
    state = {"done_at": done_at}
    real = zh.loading_finished

    def fake(home_dir=None, now=None):
        d = Path(home_dir) / "cache" / "mouth-patch" / "p"
        d.mkdir(parents=True, exist_ok=True)
        t = now if now is not None else 0.0
        (d / "progress.json").write_text(json.dumps({"total": 10, "jobs_done": 1, "done": t >= state["done_at"], "stopped": "",
                                                     "pid": _os.getpid(), "at": 1.0}))
        return real(home_dir, now)
    monkeypatch.setattr(zh, "loading_finished", fake)


def test_a_chosen_on_waits_for_the_loops_then_the_delay(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    h = _home(tmp_path)
    _loading(monkeypatch, done_at=3000.0)
    got = zh.security_choose("on", home_dir=h, now=1000.0)
    assert got == {"ok": True, "mode": "on", "pending": True} and not (h / "security.json").exists()
    assert "10 minutes after Crissa finishes loading" in zh.security_pending_line(h)
    assert zh.security_pending_tick(h, now=2000.0) == "waiting" and not (h / "security.json").exists(), "loops still building"
    assert zh.security_pending_tick(h, now=3000.0) == "waiting", "loops done: the delay starts now"
    assert zh.security_pending_tick(h, now=3599.0) == "waiting"
    assert zh.security_pending_tick(h, now=3600.0) == "applied:on"
    rec = json.loads((h / "security.json").read_text())
    assert rec["mode"] == "on" and rec["by"] == "Setup (after loading)" and not zh.security_pending(h)


def test_the_hard_cap_applies_it_even_if_the_build_never_ends(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    h = _home(tmp_path)
    _loading(monkeypatch, done_at=1e12)
    zh.security_choose("on", home_dir=h, now=0.0)
    assert zh.security_pending_tick(h, now=5399.0) == "waiting"
    assert zh.security_pending_tick(h, now=5400.0) == "applied:on", "90 minutes at the latest"


def test_no_build_at_all_counts_as_loaded(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    h = _home(tmp_path)                                   # no cache/mouth-patch folder at all
    zh.security_choose("on", home_dir=h, now=0.0)
    assert zh.security_pending_tick(h, now=100.0) == "waiting" and zh.security_pending_tick(h, now=700.0) == "applied:on"


def test_a_persons_own_choice_since_then_cancels_it(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    h = _home(tmp_path)
    _loading(monkeypatch, done_at=1.0)
    zh.security_choose("on", home_dir=h, now=10.0)
    (h / "security.json").write_text(json.dumps({"mode": "off", "by": "the menu", "at": 20.0}))
    assert zh.security_pending_tick(h, now=5000.0) == "cancelled" and not zh.security_pending(h)
    assert json.loads((h / "security.json").read_text())["mode"] == "off"


def test_off_and_id_only_are_written_at_once_and_the_kill_writes_everything_at_once(tmp_path, monkeypatch):
    _not_house(monkeypatch)
    h = _home(tmp_path)
    assert zh.security_choose("id_only", home_dir=h)["pending"] is False and json.loads((h / "security.json").read_text())["mode"] == "id_only"
    monkeypatch.setenv("CRISSA_SECURITY_AFTER_LOADING", "0")
    assert zh.security_choose("on", home_dir=h)["pending"] is False and json.loads((h / "security.json").read_text())["mode"] == "on"
    assert not zh.security_pending(h)


# ── the steps ───────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_walk_is_six_steps_off_and_nine_on(monkeypatch):
    _not_house(monkeypatch)
    monkeypatch.setattr(zi, "one_page_on", lambda st=None: True)
    on = [s["id"] for s in zi.steps()]
    assert on[-3:] == ["power_on", "phone", "security"] and on.index("hours") == len(on) - 4
    monkeypatch.setenv("CRISSA_SETUP_EXTRA_STEPS", "0")
    off = [s["id"] for s in zi.steps()]
    assert off == on[:-3] and "power_on" not in off, "the kill is the old walk"
    monkeypatch.delenv("CRISSA_SETUP_EXTRA_STEPS")
    monkeypatch.setattr(zi, "one_page_on", lambda st=None: False)
    assert "security" not in [s["id"] for s in zi.steps()], "the card walk has no extra steps"
    monkeypatch.setattr(zi, "one_page_on", lambda st=None: True)
    monkeypatch.setattr(zi.crissa_home, "is_house", lambda *a, **k: True)
    assert "security" not in [s["id"] for s in zi.steps()], "never on the house"


def _record(monkeypatch):
    rec = {"extra": {}}
    monkeypatch.setattr(zi, "_mutate", lambda rid, fn: (fn(rec), rec)[1])
    adv = []
    monkeypatch.setattr(zi, "_advance", lambda rid, expect=None: adv.append(expect))
    return rec, adv


def test_a_step_records_its_answer_and_moves_on_and_writes_nothing(monkeypatch, tmp_path):
    _not_house(monkeypatch)
    rec, adv = _record(monkeypatch)
    wrote = []
    monkeypatch.setattr(zi, "login", lambda on: wrote.append(("login", on)) or {"ok": True})
    monkeypatch.setattr(zh, "security_choose", lambda *a, **k: wrote.append(("sec", a)) or {"ok": True, "pending": True})
    assert zi.choice_act("r", "power_on", {"verb": "set", "value": "on"}) == {"ok": True}
    assert rec["extra"]["power_on"]["state"] == "saved" and rec["extra"]["power_on"]["value"] == "on" and adv == ["power_on"]
    assert zi.choice_act("r", "phone", {"verb": "skip"}) == {"ok": True} and rec["extra"]["phone"]["state"] == "skipped"
    monkeypatch.setattr(zi, "_home", lambda: _home(tmp_path))
    assert zi.choice_act("r", "security", {"verb": "set", "value": "on"}) == {"ok": True}
    assert zi.choice_act("r", "security", {"verb": "set", "value": "bogus"})["ok"] is False
    assert zi.choice_act("r", "power_on", {"verb": "set", "value": "maybe"})["ok"] is False
    assert wrote == [], "a step only RECORDS: nothing is written until Setup finishes"


def test_only_a_finished_setup_writes_the_choices_and_a_skip_writes_nothing(monkeypatch):
    _not_house(monkeypatch)
    wrote = []
    monkeypatch.setattr(zi, "login", lambda on: wrote.append(("login", on)) or {"ok": True})
    monkeypatch.setattr(zh, "security_choose", lambda m, **k: wrote.append(("sec", m)) or {"ok": True, "pending": True})
    zi.extra_apply({"extra": {"power_on": {"state": "saved", "value": "on"}, "phone": {"state": "saved", "value": "allowed"},
                              "security": {"state": "saved", "value": "on"}}})
    assert wrote == [("login", True), ("sec", "on")]
    wrote.clear()
    zi.extra_apply({"extra": {"power_on": {"state": "skipped"}, "security": {"state": "skipped"}}})
    zi.extra_apply({})
    assert wrote == [], "Skip: power-on stays off, the security default stands"
    src = (ROOT / "lib" / "crissa_init.py").read_text(encoding="utf-8")
    fin = src.split("def _finish(run_id: str, landing: bool = True) -> None:", 1)[1].split("\ndef ", 1)[0]
    assert "extra_apply(st)" in fin
    assert src.count("extra_apply(") == 2, "only _finish (and its definition) applies them: a cancel never does"


def test_the_phone_step_is_skipped_when_there_is_nothing_to_allow(monkeypatch):
    _not_house(monkeypatch)
    monkeypatch.setattr(zi, "phone_access_view", lambda: None)
    rec, adv = _record(monkeypatch)
    zi.choice_enter("r", "phone")
    assert rec["extra"]["phone"]["state"] == "skipped" and adv == ["phone"]


def test_the_security_card_preselects_and_names_the_delay(monkeypatch, tmp_path):
    _not_house(monkeypatch)
    monkeypatch.setattr(zi, "_home", lambda: _home(tmp_path))
    c = zi.extra_card("security")
    vals = [o["value"] for o in c["options"]]
    assert c["default"] == "on" and "on" in vals and "id_only" in vals and "off" in vals and "secure" in vals
    assert c["note"] == "Security turns on 10 minutes after Crissa finishes loading her loops."
    d = tmp_path / "fixed"
    monkeypatch.setattr(zi, "_home", lambda: _home(d, motor=False))
    vals = [o["value"] for o in zi.extra_card("security")["options"]]
    assert "secure" not in vals and "double_secure" not in vals, "Secure only on a camera that turns"


def test_the_power_on_card_defaults_to_off(monkeypatch):
    _not_house(monkeypatch)
    monkeypatch.setattr(zi, "login_view", lambda: {"on": False, "label": "Start Crissa when this computer turns on", "why": "x"})
    c = zi.extra_card("power_on")
    assert c["default"] == "off" and [o["value"] for o in c["options"]] == ["on", "off"]


# ── the page ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_page_has_the_three_sections_the_post_and_the_checkbox_fix():
    html = (ROOT / "display" / "crissa-init.html").read_text(encoding="utf-8")
    for sid in ("power_on", "phone", "security"):
        assert '{ id: "%s"' % sid in html
    assert 'act("choice", { verb: "set", value: picked.v })' in html and 'act("choice", { verb: "skip" })' in html
    assert '/v1/phone/allow' in html.split("function opExtra", 1)[1]
    assert 'input[type="checkbox"], input[type="radio"] { width: auto;' in html, "the box keeps its own size, beside its label"
    assert html.index('input, select { width: 100%') < html.index('input[type="checkbox"], input[type="radio"]'), "after the generic rule"
    assert "((snap.one_page || {}).extra || {}).on" in html, "no sections without the steps"


def test_the_watch_looks_at_the_pending_answer(tmp_path, monkeypatch):
    import crissa_watch
    calls = []
    monkeypatch.setattr(zh, "security_pending_tick", lambda home, t: calls.append(t) or "applied:on")
    logs = []
    w = crissa_watch.Watch({}, None, cfg={"restart": []}, home=tmp_path, log=logs.append, now=lambda: 1000.0)
    w._security_after(1000.0)
    w._security_after(1030.0)
    w._security_after(1061.0)
    assert calls == [1000.0, 1061.0], "one look a minute"
    assert any("Security after loading: applied:on" in str(x) for x in logs)
