"""K4 (2026-11-25, house-rails-09; his rule "two tiered for laptop and gpu with installs depending. That test sits in
init"): Init's machine step picks her face's tier beside her voice (lib/crissa_mouth_tiers.ensure), installs the drawn
head's parts ONLY when it is chosen (house-rails-1d's crissa_flashhead_install, K5), keeps the pick in
<state home>/mouth-tier.json, and the launcher sets the player's HOUSE_W2L from it. Dark: CRISSA_MOUTH_TIER_INIT=1.
Facts and the installer are given, never probed or run: no card is touched."""
from __future__ import annotations

import json
from pathlib import Path

import crissa_mouth_tiers as MT

ROOT = Path(__file__).resolve().parents[1]


def _facts(free_gb=None, total_gb=96.0):
    gpu = {"kind": "none"} if free_gb is None else {"kind": "cuda", "name": "Test card", "total_gb": total_gb,
                                                    "free_gb": free_gb, "count": 1}
    return {"os": "linux", "arch": "x86_64", "cpu_cores": 16, "ram_gb": 64.0, "gpu": gpu, "language": {"code": "en"}}


class _Inst:
    def __init__(self, ok=True, timed=None, why=""):
        self.calls, self.ok, self.timed, self.why = [], ok, timed, why

    def install(self, home, tier, settings):
        self.calls.append(tier)
        self.settings = settings
        return {"ok": self.ok, "why": self.why, "timed_chunk_s": self.timed}


def test_a_laptop_gets_tiles_and_nothing_is_installed(tmp_path):
    inst = _Inst()
    r = MT.ensure(tmp_path, facts=_facts(None), env={}, installer=inst)
    assert r["tier"] == "tiles" and r["conductor"] == "off" and inst.calls == []
    assert json.loads((tmp_path / "mouth-tier.json").read_text())["tier"] == "tiles"
    assert r["say"] and r["say"][0].startswith("face: ")


def test_a_card_with_room_installs_the_drawn_head_and_its_timed_chunk_can_lift_it_to_full(tmp_path):
    inst = _Inst(ok=True, timed=0.85)
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=inst)
    assert inst.calls == ["flashhead"]                     # chosen first without the timed fact: the light route
    assert r["tier"] == "flashhead-full" and r["conductor"] == "flashhead"
    assert r["facts"][MT.TIMED_FACT] == 0.85


def test_a_slow_timed_chunk_keeps_the_light_route(tmp_path):
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=_Inst(ok=True, timed=1.2))
    assert r["tier"] == "flashhead"


def test_a_failed_install_falls_to_tiles_with_the_reason(tmp_path):
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=_Inst(ok=False, why="the weights did not verify"))
    assert r["tier"] == "tiles" and r["conductor"] == "off" and r["named_by"] == "install"
    assert "the weights did not verify" in r["why"] and "flashhead" in r["passed_over"]


def test_no_installer_in_the_kit_falls_to_tiles(tmp_path, monkeypatch):
    monkeypatch.setattr(MT, "_installer", lambda: None)
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={})
    assert r["tier"] == "tiles" and "not in this kit" in r["why"]


def test_the_saved_pick_is_kept_and_nothing_runs_again(tmp_path):
    MT.ensure(tmp_path, facts=_facts(None), env={}, installer=_Inst())
    inst = _Inst()
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=inst)
    assert r["tier"] == "tiles" and inst.calls == []
    r = MT.ensure(tmp_path, reprobe=True, facts=_facts(40.0), env={}, installer=inst)
    assert r["tier"] == "flashhead" and inst.calls == ["flashhead"]


def test_the_launcher_sets_house_w2l_only_when_wired_and_never_over_the_environment(tmp_path):
    MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=_Inst(ok=True))
    assert MT.player_env(tmp_path, env={}) == {}                                      # dark
    on = {"CRISSA_MOUTH_TIER_INIT": "1"}
    assert MT.player_env(tmp_path, env=on) == {"HOUSE_W2L": "flashhead"}
    assert MT.player_env(tmp_path, env=dict(on, HOUSE_W2L="off")) == {}               # his hand wins
    assert MT.player_env(tmp_path / "none", env=on) == {}                             # no pick yet


def test_init_and_the_launcher_are_wired_dark():
    init = (ROOT / "lib" / "crissa_init.py").read_text()
    voice = init.split("    def voice(retry: bool = False) -> dict[str, Any]:", 1)[1].split("\n    def done", 1)[0]
    assert voice.index("_mutate(run_id, _vt)") < voice.index("_mouth_tier(run_id)")
    mt = init.split("def _mouth_tier(run_id: str) -> dict:", 1)[1].split("\ndef ", 1)[0]
    assert "if not MT.wired() or _is_house_install():" in mt and 'start("flashhead")' in mt
    launcher = (ROOT / "scripts" / "crissa.py").read_text()
    assert "crissa_mouth_tiers.player_env(crissa_home.HOME, env_in)" in launcher
    for f in ("config/init-sequence-pack.json", "modules/id/config/init-sequence.json"):
        assert "then her face's tier (lib/crissa_mouth_tiers.ensure" in (ROOT / f).read_text()


def test_init_mouth_step_is_off_by_default(monkeypatch):
    import crissa_init
    monkeypatch.delenv("CRISSA_MOUTH_TIER_INIT", raising=False)
    called = []
    monkeypatch.setattr(MT, "ensure", lambda *a, **k: called.append(1) or {})
    assert crissa_init._mouth_tier("run") == {} and called == []


class _Lane:
    def lane(self, home, port):
        return {"name": "flashhead", "argv": ["py", "flashhead-service.py"], "env": {"X": "1"}, "port": port}

    def launch_env(self, home, port=None):
        return {"player": {"HOUSE_W2L": "flashhead", "HOUSE_FLASHHEAD_URL": "http://127.0.0.1:8392"},
                "speak": {"HOUSE_SPEAK_FLASHHEAD_READY": "1"}, "bridge": {"EAR_BRIDGE_PREPARE_HOLD": "1"}}


def test_the_launcher_gets_the_lane_and_setting_c_only_for_a_drawn_pick(tmp_path):
    on = {"CRISSA_MOUTH_TIER_INIT": "1"}
    MT.ensure(tmp_path, facts=_facts(None), env={}, installer=_Inst())
    assert MT.drawn_launch(tmp_path, 8392, env=on, installer=_Lane()) == {"lane": None, "env": {}}      # tiles
    MT.ensure(tmp_path, reprobe=True, facts=_facts(40.0), env={}, installer=_Inst(ok=True))
    assert MT.drawn_launch(tmp_path, 8392, env={}, installer=_Lane()) == {"lane": None, "env": {}}      # dark
    got = MT.drawn_launch(tmp_path, 8392, env=on, installer=_Lane())
    assert got["lane"]["port"] == 8392 and got["env"]["bridge"] == {"EAR_BRIDGE_PREPARE_HOLD": "1"}


def test_the_port_the_ready_time_and_the_launcher_wiring():
    import crissa_ports
    import crissa_procs
    assert crissa_ports.DEFAULTS["flashhead"] == 8392 and crissa_ports.port("flashhead", {"CRISSA_PORT_OFFSET": "100"}) == 8492
    assert crissa_procs.READY_S["flashhead"] == 300.0 and "flashhead" in crissa_procs.LABELS
    src = (ROOT / "scripts" / "crissa.py").read_text()
    assert 'drawn = crissa_mouth_tiers.drawn_launch(crissa_home.HOME, ports.get("flashhead"), env_in)' in src
    assert 'kids.append(dict(drawn["lane"], name="flashhead"))' in src
    assert 'table.mark("flashhead", state="waiting"' in src
    assert 'if name == "flashhead" and name not in g.specs and act in ("start", "restart"):' in src


def test_after_install_player_and_bridge_restart_only_once_ready_and_quiet(monkeypatch):
    import crissa_init
    monkeypatch.setattr(crissa_init, "_mutate", lambda run_id, fn: None)
    asked = []
    seq = {"h": [False, False, True], "q": [False, True]}
    r = crissa_init._drawn_head_takes_over(
        "run", health=lambda: seq["h"].pop(0), quiet=lambda: seq["q"].pop(0),
        request=lambda n: asked.append(n) or {"ok": True}, sleep=lambda s: None)
    assert r == "restarted player, bridge" and asked == ["player", "bridge"]
    asked.clear()
    r = crissa_init._drawn_head_takes_over("run", health=lambda: False, quiet=lambda: True,
                                           request=lambda n: asked.append(n), sleep=lambda s: None, ready_wait_s=0.0)
    assert r == "not ready" and asked == []
    r = crissa_init._drawn_head_takes_over("run", health=lambda: True, quiet=lambda: False,
                                           request=lambda n: asked.append(n), sleep=lambda s: None, quiet_wait_s=0.0)
    assert r == "never quiet" and asked == []


def test_the_worn_library_reaches_the_installer(tmp_path):
    inst = _Inst(ok=True)
    MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=inst, library="/libs/crissa-mobile")
    assert inst.settings["library"] == "/libs/crissa-mobile" and inst.settings["size"] == 448


class _Conf(_Inst):
    def __init__(self, timed):
        super().__init__(ok=True, timed=timed)
        self.configured = []

    def configure(self, home, tier, settings):
        self.configured.append((tier, settings.get("library")))
        return {"ok": True, "tier": tier, "changed": True}


def test_full_winning_after_the_timing_rewrites_the_service_config(tmp_path):
    """1d, his live 1.0.18: install() wrote the first pick's (FIT's) config, the timing let FULL win, and nothing
    rewrote it: the service ran the light decoder. configure() now gets the tier settled on."""
    inst = _Conf(timed=0.808)
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=inst, library="/libs/m")
    assert inst.calls == ["flashhead"] and inst.configured == [("flashhead-full", "/libs/m")]
    assert r["tier"] == "flashhead-full" and r["configure"]["changed"] is True


def test_no_tier_change_no_configure(tmp_path):
    inst = _Conf(timed=1.2)                                     # too slow for FULL: FIT stays, its config stands
    r = MT.ensure(tmp_path, facts=_facts(40.0), env={}, installer=inst)
    assert r["tier"] == "flashhead" and inst.configured == [] and r["configure"] is None


def test_a_changed_config_restarts_the_lane_and_the_launcher_plans_it_on_a_restart():
    init = (ROOT / "lib" / "crissa_init.py").read_text()
    assert 'crissa_procs.request(_home(), "flashhead", "restart")' in init
    src = (ROOT / "scripts" / "crissa.py").read_text()
    assert 'if name == "flashhead" and name not in g.specs and act in ("start", "restart"):' in src


def test_the_bridge_carries_the_speak_switches_too(monkeypatch):
    """(opus 11-27, 1.0.19 live "all tiles") her replies are spoken by the BRIDGE's house-speak: the speak switches
    (ready / join / pad overlap) must reach the bridge as well as the player, or every reply runs on the fixed lead."""
    import importlib.util
    from types import SimpleNamespace
    import crissa_mouth_tiers
    spec = importlib.util.spec_from_file_location("crissa_launcher_seam", ROOT / "scripts" / "crissa.py")
    z = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(z)
    env = {"player": {"HOUSE_W2L": "flashhead"},
           "speak": {"HOUSE_SPEAK_FLASHHEAD_READY": "1", "HOUSE_SPEAK_FLASHHEAD_JOIN": "1",
                     "HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP": "1"},
           "bridge": {"EAR_BRIDGE_PREPARE_HOLD": "1"}}
    monkeypatch.setattr(crissa_mouth_tiers, "drawn_launch", lambda *a, **k: {"lane": None, "env": env})
    monkeypatch.setattr(z, "ear_module", lambda a, env_in: ROOT / "modules" / "ear")
    a = SimpleNamespace(face="crissa", audio_at="page", port_offset=0, voice=ROOT / "modules" / "voice", with_asr=True,
                        with_aligner=False)
    by = {k["name"]: k for k in z.plan(a, env_in={})["children"]}
    for key in ("HOUSE_SPEAK_FLASHHEAD_READY", "HOUSE_SPEAK_FLASHHEAD_JOIN", "HOUSE_SPEAK_FLASHHEAD_PAD_OVERLAP",
                "EAR_BRIDGE_PREPARE_HOLD"):
        assert by["bridge"]["env"].get(key) == "1", key
    assert by["player"]["env"].get("HOUSE_SPEAK_FLASHHEAD_JOIN") == "1"
    off = {k["name"]: k for k in z.plan(a, env_in={"HOUSE_SPEAK_FLASHHEAD_JOIN": "0"})["children"]}
    assert "HOUSE_SPEAK_FLASHHEAD_JOIN" not in off["bridge"]["env"] or off["bridge"]["env"]["HOUSE_SPEAK_FLASHHEAD_JOIN"] == "0"
