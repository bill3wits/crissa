"""Build 29 part N: THE RENDER PAGE'S VERSION LOOKUP WAITS FOR A PRESS (owner's rule 12-12: nothing phones out by itself).
A counting fake stands in for the one real read (ru.http_fetch); no test opens a connection."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_render_page as rp  # noqa: E402
import crissa_render_updates as ru  # noqa: E402

HTML = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
ON = {"CRISSA_RENDER_UPDATES": "1", "CRISSA_OFFLINE": "0", "CRISSA_SEARCH_KILL": "0"}


class Counter:
    def __init__(self):
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        if "huggingface" in url:
            return {"sha": "abcdef0123456789"}
        return [{"name": "v0.50.0"}, {"name": "v0.49.0"}]


@pytest.fixture
def net(monkeypatch):
    c = Counter()
    monkeypatch.setattr(ru, "http_fetch", c)
    return c


def _env(**kw):
    return dict(ON, **kw)


def test_building_the_view_many_times_fetches_nothing(tmp_path, net):
    for _ in range(5):
        v = rp.view(tmp_path, env=_env(), free=100.0)
    assert net.urls == []
    assert v["updates"][0]["words"] == "Latest not read"
    assert v["updates_control"] == {"shown": True, "checked": "Not checked yet.", "refused": ""}


def test_one_press_is_one_round_of_lookups_then_the_view_shows_it(tmp_path, net):
    got = rp.act("check_updates", {}, tmp_path, _env())
    assert got["ok"] and "v0.50.0" in got["note"]
    assert len(net.urls) == len(ru.units()) + len(ru.engine_units()) and net.urls
    n = len(net.urls)
    v = rp.view(tmp_path, env=_env(), free=100.0)
    assert len(net.urls) == n                                   # the view read the saved cache only
    assert v["updates"][0]["latest"] == "v0.50.0"
    assert v["updates_control"]["checked"].startswith("Last checked ")


def test_a_second_press_looks_again_even_with_a_warm_cache(tmp_path, net):
    rp.act("check_updates", {}, tmp_path, _env())
    n = len(net.urls)
    rp.act("check_updates", {}, tmp_path, _env())
    assert len(net.urls) == 2 * n


def test_a_press_by_the_agent_is_refused_and_looks_nowhere(tmp_path, net):
    got = rp.act("check_updates", {"by": "crissa"}, tmp_path, _env())
    assert not got["ok"] and net.urls == []


def test_offline_mode_refuses_even_on_a_press(tmp_path, net):
    got = rp.act("check_updates", {}, tmp_path, _env(CRISSA_OFFLINE="1"))
    assert not got["ok"] and "Offline mode" in got["error"] and net.urls == []
    assert rp.view(tmp_path, env=_env(CRISSA_OFFLINE="1"), free=100.0)["updates_control"]["refused"].startswith("Offline mode")


def test_kill_search_refuses_even_on_a_press(tmp_path, net):
    got = rp.act("check_updates", {}, tmp_path, _env(CRISSA_SEARCH_KILL="1"))
    assert not got["ok"] and "Kill-search" in got["error"] and net.urls == []


def test_the_lookup_switch_off_shows_no_control_and_looks_nowhere(tmp_path, net):
    env = _env(CRISSA_RENDER_UPDATES="0")
    got = rp.act("check_updates", {}, tmp_path, env)
    assert not got["ok"] and net.urls == []
    assert rp.view(tmp_path, env=env, free=100.0)["updates_control"]["shown"] is False
    assert net.urls == []


def test_on_press_off_is_the_old_behaviour_the_view_looks(tmp_path, net):
    env = _env(CRISSA_RENDER_UPDATES_ON_PRESS="0")
    v = rp.view(tmp_path, env=env, free=100.0)
    assert net.urls and v["updates"][0]["latest"] == "v0.50.0"
    assert v["updates_control"]["shown"] is False


def test_the_old_behaviour_still_refuses_offline(tmp_path, net):
    rp.view(tmp_path, env=_env(CRISSA_RENDER_UPDATES_ON_PRESS="0", CRISSA_OFFLINE="1"), free=100.0)
    assert net.urls == []


def test_the_newest_runner_finder_does_not_look_without_a_press(tmp_path, net):
    import crissa_render_newest as nw
    nw.row_for(tmp_path, _env())
    assert net.urls == []


def test_a_press_of_update_is_a_press_and_may_look_once(tmp_path, net):
    ru.update_refusal("comfyui", tmp_path, env=_env())
    assert len(net.urls) == 1


def test_the_agents_own_update_action_looks_nowhere(tmp_path, net):
    """(the foreman's read-back) only a person's press may look outside: the agent's Update reads the saved answer."""
    rp.act("update", {"id": "comfyui", "by": "crissa"}, tmp_path, _env())
    ru.update_refusal("comfyui", tmp_path, env=_env(), press=False)
    assert net.urls == []


def test_the_page_has_the_key_and_its_hover():
    assert 'id="upcheckkey"' in HTML and ">Check for updates<" in HTML
    assert 'act("check_updates")' in HTML and "Nothing is looked up until you press" in HTML
