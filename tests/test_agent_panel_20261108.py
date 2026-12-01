"""Landing 4 (the Control Panel's agent card): dark behind CRISSA_AGENT_PANEL (+ CRISSA_AGENT_RECORD); with one agent installed it
draws nothing new; a pick wears the agent's library and writes agent-pick.json; Crissa's library clears it; a flavor pick inside the
worn agent keeps the agent; the 1.0.5 offer rule is lifted only while the card is on."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_agent_record as ar  # noqa: E402
import crissa_avatar as av  # noqa: E402
import crissa_home  # noqa: E402

BASH = {"schema": "crissa-agent/1", "id": "bash", "name": "Bash", "pronoun": {"subject": "he", "object": "him", "possessive": "his"},
        "voice": {"sex": "m", "pocket": {"stock": "charles"}}, "profile": {"name": "bash-front"}}


def _lib(home, key, agent_block=None, flavor="original", agent="crissa"):
    d = home / "libraries" / key
    d.mkdir(parents=True)
    (d / "inventory.json").write_text(json.dumps({"agent": agent, "clips": {}}))
    lj = {"name": key, "agent": agent_block} if agent_block else {"name": key}
    lj["flavor"] = flavor
    (d / "library.json").write_text(json.dumps(lj))
    (d / "pack.json").write_text("{}")
    return d


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda *a, **k: False)
    monkeypatch.setattr(crissa_home, "HOME", tmp_path)
    monkeypatch.setattr(av, "running_face", lambda home=None: "")
    monkeypatch.setattr(av, "is_built", lambda d, env=None: True)
    for k in ("CRISSA_AGENT_RECORD", "CRISSA_AGENT_PANEL"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


def _on(monkeypatch):
    monkeypatch.setenv("CRISSA_AGENT_RECORD", "1")
    monkeypatch.setenv("CRISSA_AGENT_PANEL", "1")


def _status(home):
    return av.status(root=home, home=home)


def test_off_status_has_no_agent_keys_and_the_offer_rule_stands(env):
    _lib(env, "crissa-a")
    s = _status(env)
    assert "agents" not in s and "agent_card" not in s and av.agent_panel_on() is False


def test_one_agent_installed_the_card_draws_nothing(env, monkeypatch):
    _on(monkeypatch)
    _lib(env, "crissa-a")
    _lib(env, "crissa-b", flavor="denim")
    s = _status(env)
    assert [a["id"] for a in s["agents"]] == ["crissa"] and s["agent_card"] is False


def test_two_agents_make_the_card_and_say_voice_and_wake(env, monkeypatch):
    _on(monkeypatch)
    _lib(env, "crissa-a")
    _lib(env, "bash-a", BASH, agent="bash")
    s = _status(env)
    assert s["agent_card"] is True and [a["id"] for a in s["agents"]] == ["crissa", "bash"]
    bash = s["agents"][1]
    assert bash["name"] == "Bash" and bash["voice"] == "his voice" and "not wakeable by name" in bash["wake"]


def test_wearing_a_bash_library_writes_the_pick_and_crissas_clears_it(env, monkeypatch):
    _on(monkeypatch)
    _lib(env, "crissa-a")
    _lib(env, "bash-a", BASH, agent="bash")
    class P:
        @staticmethod
        def request(home, name, act): return {"ok": True}
    r = av.wear("bash-a", "the Control Panel", env, P, root=env)
    assert r["ok"] and r["agent_pick"]["agent"] == "bash"
    assert ar.read_pick(env)["agent"] == "bash" and ar.read_pick(env)["library"] == "bash-a"
    r2 = av.wear("crissa-a", "the Control Panel", env, P, root=env)
    assert r2["ok"] and ar.read_pick(env) == {} and not ar.pick_path(env).exists(), "Crissa = no pick file"


def test_library_for_agent_prefers_the_worn_flavor_then_original(env, monkeypatch):
    _on(monkeypatch)
    _lib(env, "bash-z", BASH, flavor="night", agent="bash")
    _lib(env, "bash-a", BASH, flavor="original", agent="bash")
    _lib(env, "crissa-a")
    assert av.library_for_agent("bash", root=env, home=env) == "bash-a"
    av.choose("bash-z", root=env, home=env)
    assert av.library_for_agent("bash", root=env, home=env) == "bash-z", "a flavor already worn stays"
    assert av.library_for_agent("nobody", root=env, home=env) == ""


def test_the_offer_rule_is_lifted_only_while_the_card_is_on(env, monkeypatch):
    _lib(env, "bash-a", BASH, agent="bash")
    r_off = av.offer_rule(env)
    assert r_off["agents"] == {"crissa"} or r_off["agents"] is not None
    _on(monkeypatch)
    assert av.offer_rule(env)["agents"] is None


def test_the_panel_server_takes_an_agent_pick_through_the_one_wear_path():
    src = (ROOT / "scripts" / "crissa-panel-server.py").read_text()
    i = src.index("def avatar_set(")
    seg = src[i:i + 1800]
    assert 'library_for_agent(str(body["agent"])' in seg and "avatar_wear(key" in seg and "the agent card is off" in seg


def test_the_page_draws_the_card_only_when_the_state_says_so():
    h = (ROOT / "display" / "crissa-panel.html").read_text()
    assert "if(!a || !a.agent_card" in h and 'JSON.stringify(agent?{agent:key}:{key:key})' in h and "data-agent-go" in h
