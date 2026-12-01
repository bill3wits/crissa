"""Setup's echo check (lib/crissa_echo_check.py), stubbed ear: leak, the pick, the person's setting, the kill, the confirm."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import crissa_echo_check as ec  # noqa: E402


def _env(**kv):
    for k in ("CRISSA_SETUP_ECHO_CHECK", "CRISSA_EAR_AEC", "CRISSA_EAR_AEC"):
        os.environ.pop(k, None)
    os.environ.update(kv)


def _stub(leaky_off="Hi I'm Lila. Type your name", leaky_on=""):
    state = {"mode": "auto", "log": []}

    def apply_mode(m):
        state["mode"] = m
        state["log"].append(m)

    def say(line):
        return (100.0, 103.0)

    def turns(since):
        return [{"text": leaky_off if state["mode"] == "off" else leaky_on, "ts": 101.0}] if (leaky_off if state["mode"] == "off" else leaky_on) else []
    return state, apply_mode, say, turns


LINES = ("Hi, I'm Lila. Type your name.", "Then say anything so we can see the microphone hear you.")


def test_leak_is_share_of_the_line_words():
    assert ec.leak("hello there friend", ["Hello there"]) == round(2 / 3, 3)
    assert ec.leak("", ["x"]) == 0.0
    assert ec.leak("a b", []) == 0.0


def test_picks_on_when_it_leaks_less_and_restores_current():
    _env()
    st, ap, say, turns = _stub(leaky_off=LINES[0] + " " + LINES[1], leaky_on="")
    res = ec.run(LINES, say=say, turns=turns, apply_mode=ap, sleep=lambda s: None)
    assert res["chosen"] == "on" and res["chosen_by"] == "setup-echo-check"
    assert res["leak_on"] == 0.0 and res["leak_off"] > 0.5
    assert st["mode"] == "auto"                      # restored
    assert res["applied"] is False                   # report-only is the default


def test_apply_mode_takes_effect_flag():
    _env(CRISSA_SETUP_ECHO_CHECK="1")
    st, ap, say, turns = _stub(leaky_off="hi lila type your name", leaky_on="")
    res = ec.run(LINES, say=say, turns=turns, apply_mode=ap, sleep=lambda s: None)
    assert res["applied"] is True


def test_no_clear_difference_keeps_the_setting():
    _env()
    st, ap, say, turns = _stub(leaky_off="", leaky_on="")
    res = ec.run(LINES, say=say, turns=turns, apply_mode=ap, current="auto", sleep=lambda s: None)
    assert res["chosen"] == "auto" and "no clear difference" in res["why"]


def test_person_setting_is_never_overridden():
    _env(CRISSA_EAR_AEC="off")
    st, ap, say, turns = _stub()
    res = ec.run(LINES, say=say, turns=turns, apply_mode=ap, sleep=lambda s: None)
    assert "never overridden" in res["skipped"] and st["log"] == []


def test_killed():
    _env(CRISSA_SETUP_ECHO_CHECK="0")
    st, ap, say, turns = _stub()
    assert "switched off" in ec.run(LINES, say=say, turns=turns, apply_mode=ap)["skipped"]
    assert st["log"] == []


def test_restores_even_if_the_ear_breaks():
    _env()
    st, ap, say, _ = _stub()

    def boom(since):
        raise RuntimeError("ear down")
    try:
        ec.run(LINES, say=say, turns=boom, apply_mode=ap, sleep=lambda s: None)
    except RuntimeError:
        pass
    assert st["mode"] == "auto"


def test_confirm_falls_back_and_says_so():
    res = {"chosen": "on"}
    assert ec.confirm_enrol(True, 0.55, 0.40, res) == {"ok": True, "keep": "on"}
    bad = ec.confirm_enrol(True, 0.30, 0.40, res)
    assert bad["ok"] is False and bad["keep"] == "auto" and "back to auto" in bad["why"]


def test_card_line_and_write():
    _env()
    st, ap, say, turns = _stub(leaky_off=LINES[0], leaky_on="")
    res = ec.run(LINES, say=say, turns=turns, apply_mode=ap, sleep=lambda s: None)
    assert res["leak_off"] > 0 and "Echo check:" in ec.card_line(res)
    with tempfile.TemporaryDirectory() as d:
        p = ec.write(res, Path(d))
        assert json.loads(p.read_text())["chosen_by"] == "setup-echo-check"


def test_observer_scores_the_lines_setup_really_said():
    _env()
    ec.reset()
    box = {"turns": []}
    ec.note_start("Hi, I'm Lila. Type your name.", lambda: len(box["turns"]))
    box["turns"].append({"text": "Hi, I'm Lila."})
    ec.note_end("Hi, I'm Lila. Type your name.", lambda: len(box["turns"]), sleep=lambda s: None)
    ec.note_start("Then say anything.", lambda: len(box["turns"]))
    ec.note_end("Then say anything.", lambda: len(box["turns"]), sleep=lambda s: None)
    box["turns"].append({"text": "his own words later"})            # after the line: not hers
    r = ec.observe(lambda: box["turns"], "auto")
    assert r["lines"] == 2 and r["observed"][0]["leak"] > 0.3 and r["observed"][1]["leak"] == 0.0
    assert r["applied"] is False
    ec.reset()


def test_observer_killed_notes_nothing():
    _env(CRISSA_SETUP_ECHO_CHECK="0")
    ec.reset()
    ec.note_start("x", lambda: 0)
    assert ec.observe(lambda: [])["lines"] == 0


def test_ear_force_overrides_the_setting_and_gives_it_back():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "modules" / "ear"))
    from crissa_ear import aec
    os.environ.pop("CRISSA_EAR_AEC_FORCE", None)
    os.environ["CRISSA_EAR_AEC"] = "auto"
    base = aec.setting()
    assert aec.force("off") == "off" and aec.setting() == "off"
    assert aec.force("on") == "on" and aec.setting() == "on"
    assert aec.force(None) is None and aec.setting() == base
    os.environ["CRISSA_EAR_AEC_FORCE"] = "0"
    assert aec.force("on") is None and aec.setting() == base
    os.environ.pop("CRISSA_EAR_AEC_FORCE")


def test_setup_echo_ab_is_off_by_default_and_runs_when_armed():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
    import crissa_init as zi
    _env()
    os.environ.pop("CRISSA_SETUP_ECHO_AB", None)
    assert zi.echo_ab() == {}
    os.environ["CRISSA_SETUP_ECHO_AB"] = "1"
    forced = []
    box = {"turns": [], "mode": None}

    def force(m):
        forced.append(m)
        box["mode"] = m

    def say_fn(line):
        if box["mode"] == "off":
            box["turns"].append({"text": line})        # leaks fully with the canceller off
    with tempfile.TemporaryDirectory() as d:
        was = zi._CFG.get("home")
        zi._CFG["home"] = d                              # never the live state home
        try:
            res = zi.echo_ab(say_fn=say_fn, turns_fn=lambda: list(box["turns"]), force_fn=force, wait_fn=lambda l: None, probe_fn=False)
            assert (Path(d) / "echo-check.json").is_file()
        finally:
            zi._CFG["home"] = was
            os.environ.pop("CRISSA_SETUP_ECHO_AB", None)
    assert res["leak_off"] > 0.9 and res["leak_on"] == 0.0 and res["chosen"] == "on" and res["applied"] is False
    assert forced[0] == "off" and forced[1] == "on" and forced[-1] is None     # given back at the end


def test_a_missing_echo_module_is_said_not_swallowed(monkeypatch, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
    import crissa_init as zi
    _env()
    monkeypatch.setitem(sys.modules, "crissa_echo_check", None)            # the import now raises, name = the module
    monkeypatch.setitem(zi._ECHO_STATE, "unavailable", "")
    zi._echo_note("start", "a line")
    zi._echo_note("end", "a line")
    assert zi.echo_observed_write() == {}
    out = capsys.readouterr().out
    assert out.count("echo check unavailable: crissa_echo_check missing from this build") == 1, "said once"
    assert zi.snapshot()["echo"]["unavailable"].startswith("echo check unavailable")
    monkeypatch.setenv("CRISSA_SETUP_ECHO_AB", "1")
    assert "echo check unavailable" in zi.echo_ab()["skipped"]
    monkeypatch.setitem(zi._ECHO_STATE, "unavailable", "")


def test_the_level_probe_reads_every_source_together_and_reports_db_above_the_room():
    seen = []

    def rms(src, sec):
        seen.append((src, sec))
        return {"raw": -50.0, "aec": -62.0, "dead": None}[src]
    got = ec.level_probe({"raw": "raw", "aec": "aec", "dead": "dead"}, 2.0, rms=rms)
    assert got == {"raw": -50.0, "aec": -62.0, "dead": None} and sorted(s for s, _ in seen) == ["aec", "dead", "raw"]
    room = {"raw": -60.0, "aec": -61.0, "dead": -60.0}
    assert ec.db_above_room(room, got) == {"raw": 10.0, "aec": -1.0, "dead": None}
    assert "LIMIT" in ec.__doc__ and "own-voice drop" in ec.__doc__


def test_the_pick_by_level_with_the_sink_rule():
    # measured 2026-11-08: off +19.5, on with the voice pinned elsewhere +33.9, on with the voice on the canceller's sink -6.3
    assert ec.choose_by_level(19.5, -6.3, True)[0] == "on"
    pick, why = ec.choose_by_level(19.5, 33.9, False)
    assert pick == "off" and "another sink" in why and "unpin" in why, "the 'on' arm does not count off the canceller's sink"
    assert ec.choose_by_level(10.0, 9.0, True, "auto")[0] == "auto", "inside 3 dB: no churn"
    assert ec.choose_by_level(5.0, 12.0, True)[0] == "off"
    assert ec.choose_by_level(None, 1.0, True, "auto")[0] == "auto"


def test_run_by_level_probes_the_room_before_and_the_line_while_it_plays():
    _env()
    state = {"mode": "auto"}
    levels = {"off": [-50.0, -30.0], "on": [-50.0, -56.0]}          # (room, line) per arm
    seq = {"off": iter(levels["off"]), "on": iter(levels["on"])}

    def probe(sec):
        return next(seq[state["mode"]])

    def say(line):
        return 100.0, 103.0
    res = ec.run(LINES, say=say, turns=lambda s: [], apply_mode=lambda m: state.update(mode=m), sleep=lambda s: None,
                 probe=probe, on_follows_kit_sink=lambda: True)
    assert res["by"] == "level" and res["above_off"] == 20.0 and res["above_on"] == -6.0 and res["chosen"] == "on"
    assert "Echo check:" in ec.card_line(res) and "dB" in ec.card_line(res)
    state["mode"] = "auto"
    seq = {"off": iter(levels["off"]), "on": iter(levels["on"])}
    res2 = ec.run(LINES, say=say, turns=lambda s: [], apply_mode=lambda m: state.update(mode=m), sleep=lambda s: None,
                  probe=probe, on_follows_kit_sink=lambda: False)
    assert res2["chosen"] == "off" and res2["on_follows_kit_sink"] is False
