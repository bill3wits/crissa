"""Landing 2, files 4-5 (the stock persona and the phone server): both put their persona through crissa_home.agent_text; with no worn
agent they are the file's / the constant's own words; a stored stock persona is still not 'his own' when an agent is worn."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import crissa_agent as za  # noqa: E402
import crissa_home as zh  # noqa: E402

HE = {"id": "bash", "name": "Bash", "pronoun": {"subject": "he", "object": "him", "possessive": "his"}}


def test_with_no_worn_agent_the_stock_persona_is_the_file_byte_for_byte(monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: None)
    raw = (ROOT / "avatars" / "crissa" / "persona.md").read_text(encoding="utf-8").strip()
    assert za.stock_persona() == raw == za.stock_persona(worded=False)


def test_a_worn_agent_is_named_in_the_stock_persona(monkeypatch):
    monkeypatch.setattr(zh, "_worn_agent", lambda: HE)
    t = za.stock_persona()
    assert t.startswith("You are Bash, an avatar on the user's screen.") and "You are Bash in every turn" in t and "Crissa" not in t
    assert za.stock_persona(worded=False).startswith("You are Crissa")


def test_a_stored_stock_persona_is_never_taken_for_the_users_own(monkeypatch):
    for worn in (None, HE):
        monkeypatch.setattr(zh, "_worn_agent", lambda w=worn: w)
        assert za.own_prompt({"system_prompt": za.stock_persona(worded=False)}) == ""
        assert za.own_prompt({"system_prompt": za.stock_persona()}) == ""
        assert za.own_prompt({"system_prompt": "You are my pirate."}) == "You are my pirate."


def _phone():
    spec = importlib.util.spec_from_file_location("phone_app_server_t", ROOT / "scripts" / "phone-app-server.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_phone_servers_persona_is_worded_and_unchanged_with_none_worn(monkeypatch):
    m = _phone()
    monkeypatch.setattr(zh, "_worn_agent", lambda: None)
    assert m._worded(m.PERSONA) == m.PERSONA
    monkeypatch.setattr(zh, "_worn_agent", lambda: HE)
    assert m._worded(m.PERSONA).startswith("You are Bash, a warm, quick-witted assistant who lives on the user's phone")
