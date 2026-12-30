"""b31 L6 (render-room): the step-down the Render page promises. On a Draw that does not fit, ONE key, "Rest the face and the
brain for this draw": the face stops, then the brain, each by its own road; one picture; the drawn face starts first and the
brain LAST; a failed bring-back is said plainly on the page. Behind CRISSA_RENDER_REST_FOR_DRAW (ships 0: the page reads
exactly as before; report = the press says what it would do and stops nothing; 1 = it acts).

STAND-INS ONLY: every road is walked on a recording world; no launcher is asked, no command is run, no card is read, no
engine is started. The belt: CRISSA_RENDER_REST_LIVE_ROADS=0 for the whole file (the real world then refuses every act)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import crissa_render_comfy  # noqa: E402
import crissa_render_page as rp  # noqa: E402
import crissa_render_rest as rest  # noqa: E402

PAGE = (ROOT / "display" / "crissa-render.html").read_text(encoding="utf-8")
PNG = rp.stub_png(7, 32, 20)
ENV = {"CRISSA_RENDER_COMFY": "1", "CRISSA_RENDER_COMFY_RUNNER": "/bin/true", "CRISSA_RENDER_FACE_GIB": "13"}
ON = dict(ENV, CRISSA_RENDER_REST_FOR_DRAW="1")
REPORT = dict(ENV, CRISSA_RENDER_REST_FOR_DRAW="report")
START = ["docker", "start", "my-brain"]
STOP = ["docker", "stop", "my-brain"]


class World:
    """A recording stand-in for everything the rest touches: the launcher's request road, commands, the brain's and the
    face's answers, the card, the clock. `log` is the order of acts."""

    def __init__(self, home, *, face=True, brain_file=True, stop_key=None, url="http://127.0.0.1:8000/v1",
                 unit_file=False, unit_running=False, free_after=60.0, free_now=6.0):
        self.home = Path(home)
        self.log = []
        self.face_up = face
        self.brain_up = True
        self.t = 5000.0
        self.url = url
        self._unit_file, self._unit_running = unit_file, unit_running
        self.free_after, self.free_now = free_after, free_now
        self.fail = set()               # "face stop", "face start", "face ready", "brain stop", "brain start", "brain answers"
        self.started = False            # a brain start command has been run ("brain answers" = it never answers after one)
        self.has_face = face
        if brain_file:
            body = {"command": START}
            if stop_key is not None:
                body["stop"] = stop_key
            (self.home / "brain-start.json").write_text(json.dumps(body))

    # ---- reads
    def table(self):
        kids = {"player": {"name": "player", "state": "running", "pid": 11}}
        if self.has_face:
            kids["flashhead"] = {"name": "flashhead", "state": "running" if self.face_up else "stopped", "pid": 12, "port": 38123}
        return {"launcher": {"pid": 10, "state": "running", "beat": self.t}, "children": kids}

    def launcher_alive(self, tab):
        return True, ""

    def unit_file(self, unit):
        return self._unit_file

    def unit_running(self, unit):
        return self._unit_running

    def brain_url(self):
        return self.url

    def brain_answers(self, url):
        return self.brain_up and not ("brain answers" in self.fail and self.started)

    def face_ready(self, url):
        return self.face_up and "face ready" not in self.fail

    def card_free(self):
        return self.free_now if (self.face_up or self.brain_up) else self.free_after

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s

    # ---- acts
    def request(self, piece, action):
        self.log.append("%s %s" % ("face" if piece == "flashhead" else piece, action))
        key = "face " + action
        if key in self.fail:
            self._done = {"state": "done", "ok": False, "job": "j1", "note": "flashhead fell over before :38123 answered: out of memory"}
        else:
            self.face_up = action == "start"
            self._done = {"state": "done", "ok": True, "job": "j1", "note": "flashhead %s" % ("stopped" if action == "stop" else "restarted")}
        return {"ok": True, "job": "j1", "proc": piece}

    def report(self, piece, job):
        return self._done

    def run(self, argv, timeout):
        word = "stop" if "stop" in argv else "start"
        self.log.append("brain %s: %s" % (word, " ".join(argv)))
        if "brain " + word in self.fail:
            return 1, "Error response from daemon: no such container"
        self.brain_up = word == "start"
        self.started = self.started or word == "start"
        return 0, ""


@pytest.fixture(autouse=True)
def _fenced(monkeypatch, tmp_path):
    monkeypatch.setenv("CRISSA_RENDER_REST_LIVE_ROADS", "0")           # the belt: the real world refuses every act
    monkeypatch.setenv("CRISSA_SYSTEMD_USER_DIR", str(tmp_path / "no-units"))
    monkeypatch.setenv("CRISSA_SYSTEMD_EXTRA_DIRS", "")
    monkeypatch.setattr(rp, "SPAWN", lambda fn: fn())                  # the job runs at once, on this thread
    monkeypatch.setattr(rp, "ON_AIR", lambda: "")
    monkeypatch.setattr(rp, "_agent_name", lambda: "Crissa")
    monkeypatch.setattr(rest, "_PLAN_KEPT", {}, raising=False)
    yield


def _rig(tmp_path, monkeypatch, world=None, **kw):
    w = world or World(tmp_path, **kw)
    monkeypatch.setattr(rest, "world", lambda home=None, env=None, card_free=None: w)
    drew = []

    def run_job(row, values, work, env=None, log=None):
        w.log.append("draw %s" % row["id"])
        drew.append((w.face_up, w.brain_up))
        return [PNG]
    monkeypatch.setattr(crissa_render_comfy, "run_job", run_job)
    rp.save(dict(rp._blank(), engine="sdxl", brief="a quiet desk at dawn"), tmp_path)
    w.drew = drew
    return w


def _view(tmp_path, env, free=6.0):
    return rp.view(tmp_path, env=env, free=free, updates=[], engine_updates=[])


# ---- the switch off: exactly as before ---------------------------------------------------------------------------------
def test_off_is_the_shipped_value_and_the_page_reads_as_before(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    assert rest.mode({}) == "off" and rest.mode({"CRISSA_RENDER_REST_FOR_DRAW": "0"}) == "off"
    v = _view(tmp_path, ENV)
    assert "rest" not in v
    row = next(e for e in v["engines"] if e["id"] == "sdxl")
    assert "rest" not in row and row["fit"] == "face" and row["can_rest"] is False
    assert row["why"] == ("Not enough room on the card now: the local brain and the agent's face hold it, and this page "
                          "cannot step them down yet.")
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ENV, free=6.0)
    assert got == {"ok": False, "error": "unknown render action"}
    assert rp.act("rest_back", {}, tmp_path, env=ENV, free=6.0) == {"ok": False, "error": "unknown render action"}
    got = rp.act("make", {"brief": "x"}, tmp_path, env=ENV, free=6.0)
    assert got["ok"] is False and got["error"] == "Not enough room on the card now: SDXL needs 10 GB + 4 GB headroom, 6 GB free."
    assert w.log == []                                                 # nothing asked, nothing run
    assert not (tmp_path / "render" / "rest.json").exists()


# ---- the roads: ONE function names them --------------------------------------------------------------------------------
def test_roads_today_the_launchers_piece_and_the_brains_start_file(tmp_path):
    w = World(tmp_path)
    p = rest.roads(tmp_path, ON, w)
    assert p["problem"] == ""
    assert p["face"]["stop"] == {"kind": "launcher", "piece": "flashhead", "action": "stop"}
    assert p["face"]["start"] == {"kind": "launcher", "piece": "flashhead", "action": "start"}
    assert p["brain"]["start"] == {"kind": "command", "argv": START}
    assert p["brain"]["stop"] == {"kind": "command", "argv": STOP}        # worked out from `docker start NAME`
    assert w.log == []                                                 # naming the roads walks none of them


def test_a_stop_command_named_in_the_start_file_wins(tmp_path):
    w = World(tmp_path, stop_key=["my-brain-ctl", "down"])
    assert rest.roads(tmp_path, ON, w)["brain"]["stop"] == {"kind": "command", "argv": ["my-brain-ctl", "down"]}


def test_a_start_command_whose_stop_cannot_be_told_is_a_plain_problem(tmp_path):
    w = World(tmp_path, brain_file=False)
    (tmp_path / "brain-start.json").write_text(json.dumps({"command": ["/opt/brain/run.sh"]}))
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "brain-start.json" in p["problem"] and '"stop"' in p["problem"]


def test_the_brain_service_is_the_road_when_it_runs(tmp_path):
    w = World(tmp_path, unit_file=True, unit_running=True)
    p = rest.roads(tmp_path, ON, w)
    unit = rest.brain_unit(ON)
    assert p["brain"]["stop"]["argv"] == ["systemctl", "--user", "stop", unit]
    assert p["brain"]["start"]["argv"] == ["systemctl", "--user", "start", unit]


def test_the_brain_unit_is_the_pickers_own():
    import crissa_brain_picker
    assert rest.brain_unit({}) == crissa_brain_picker.LANE["unit"]


def test_a_brain_on_another_computer_is_never_touched(tmp_path):
    w = World(tmp_path, url="http://10.0.0.7:8000/v1")
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and p["problem"] == "" and "not on this computer" in p["brain_note"]
    assert p["face"] is not None


def test_a_local_brain_nothing_can_stop_is_a_plain_problem(tmp_path):
    w = World(tmp_path, brain_file=False)
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "brain-start.json" in p["problem"]


def test_a_brain_that_is_not_up_is_not_rested_so_it_is_not_started_after(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.brain_up = False                                                  # the person had stopped the brain by hand
    p = rest.roads(tmp_path, ON, w)
    assert p["brain"] is None and "No brain answers" in p["brain_note"] and p["face"] is not None and p["problem"] == ""
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert w.log == ["face stop", "draw sdxl", "face start"]           # the brain is left as it was: down


def test_no_drawn_face_here_means_only_the_brain_rests(tmp_path):
    w = World(tmp_path, face=False)
    p = rest.roads(tmp_path, ON, w)
    assert p["face"] is None and p["problem"] == "" and p["brain"] is not None


# ---- the key on the page -------------------------------------------------------------------------------------------------
def test_one_key_is_offered_on_a_draw_that_does_not_fit(tmp_path, monkeypatch):
    _rig(tmp_path, monkeypatch)
    v = _view(tmp_path, ON)
    r = v["rest"]
    assert r["label"] == "Rest the face and the brain for this draw" and r["offer"] is True and r["mode"] == "act"
    h = r["hover"]
    assert "Crissa's drawn face" in h and "docker stop my-brain" in h              # what stops, by which road
    assert "come back" in h and "face first" in h and "brain last" in h           # and that both come back, in order
    assert "cannot answer" in h
    row = next(e for e in v["engines"] if e["id"] == "sdxl")
    assert row["rest"] is True and "Rest the face and the brain for this draw" in row["why"]
    assert "cannot step them down yet" not in row["why"]
    got = rp.act("make", {"brief": "x"}, tmp_path, env=ON, free=6.0)              # Send still refuses, and names the key
    assert got["ok"] is False and "Rest the face and the brain for this draw" in got["error"]


def test_no_key_when_the_draw_fits(tmp_path, monkeypatch):
    _rig(tmp_path, monkeypatch)
    v = _view(tmp_path, ON, free=40.0)
    assert v["rest"]["offer"] is False and v["rest"]["why"] == ""
    assert "rest" not in next(e for e in v["engines"] if e["id"] == "sdxl")


def test_the_key_is_grey_with_the_reason_when_a_road_is_missing(tmp_path, monkeypatch):
    _rig(tmp_path, monkeypatch, brain_file=False)
    r = _view(tmp_path, ON)["rest"]
    assert r["offer"] is False and "brain-start.json" in r["why"]
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is False and "brain-start.json" in got["error"]


def test_no_pronoun_in_any_text_a_person_reads(tmp_path, monkeypatch):
    import re
    w = _rig(tmp_path, monkeypatch)
    v = _view(tmp_path, ON)
    texts = [v["rest"]["label"], v["rest"]["hover"], next(e for e in v["engines"] if e["id"] == "sdxl")["why"]]
    w.fail.add("face start")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    texts.append(_view(tmp_path, ON)["rest"]["words"])
    for t in texts:
        assert t and not re.search(r"\b(her|she|hers)\b", t, re.I), t


def test_the_page_has_the_one_key_and_shows_it_only_with_the_view_block():
    assert 'id="rest"' in PAGE and 'id="restback"' in PAGE and 'id="restrow" hidden' in PAGE
    assert "v.rest" in PAGE and '"rest_draw"' in PAGE and '"rest_back"' in PAGE
    assert "e.rest === true" in PAGE                                    # a row that can rest is selectable


# ---- the press: the order ------------------------------------------------------------------------------------------------
def test_the_press_stops_face_then_brain_draws_then_face_first_brain_last(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    got = rp.act("rest_draw", {"brief": "a quiet desk at dawn"}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is True and got["queued"] is True and got["rest"] is True
    assert w.log == ["face stop", "brain stop: docker stop my-brain", "draw sdxl", "face start",
                     "brain start: docker start my-brain"]
    assert w.drew == [(False, False)]                                   # both were down while it drew
    d = rp.load(tmp_path)
    assert d["job"] is None and len(d["versions"]) == 1 and d["error"] == ""
    rec = rest.read_record(tmp_path)
    assert rec["state"] == "back" and rec["down"] == []
    r = _view(tmp_path, ON, free=6.0)["rest"]
    assert "back" in r["words"] and r["back_key"] is False and r["running"] is False


def test_the_good_news_does_not_stay_on_the_page_for_ever(tmp_path, monkeypatch):
    _rig(tmp_path, monkeypatch)
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert "are back" in _view(tmp_path, ON)["rest"]["words"]
    monkeypatch.setattr(rp, "SESSION", "a-later-player-run")
    assert _view(tmp_path, ON)["rest"]["words"] == ""


def test_the_brain_is_started_only_after_the_face_is_ready(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    seen = []
    real_ready, real_run = w.face_ready, w.run
    polls = {"n": 0}

    def ready(url):
        polls["n"] += 1
        return real_ready(url) and polls["n"] >= 3                     # the port answers before the face has loaded

    def run(argv, timeout):
        if "start" in argv:
            seen.append(polls["n"])
        return real_run(argv, timeout)
    w.face_ready, w.run = ready, run
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert seen == [3]


def test_the_job_holds_the_page_until_both_are_back(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    during = []
    real_request = w.request

    def request(piece, action):
        if action == "start":
            d = rp.load(tmp_path)
            during.append((bool(d["job"]), len(d["versions"])))
            during.append(rp.act("make", {"brief": "y"}, tmp_path, env=ON, free=60.0))
        return real_request(piece, action)
    w.request = request
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert during[0] == (True, 1)                                       # the picture has landed, the job still holds
    assert during[1]["ok"] is False and "One picture at a time" in during[1]["error"]
    assert w.log.count("draw sdxl") == 1


def test_it_waits_for_the_line_on_the_air_before_anything_stops(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    air = {"n": 0}

    def on_air():
        air["n"] += 1
        assert w.log == []                                              # nothing has been stopped while a line is on the air
        return "a line is on the air" if air["n"] < 3 else ""
    monkeypatch.setattr(rp, "ON_AIR", on_air)
    monkeypatch.setattr(rp, "_sleep", lambda s: None)
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert air["n"] >= 3 and w.log[0] == "face stop"


def test_only_a_person_may_press_it(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    got = rp.act("rest_draw", {"brief": "x", "by": "crissa"}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is False and "person" in got["error"] and w.log == []


def test_a_draw_that_fits_needs_no_rest(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=40.0)
    assert got["ok"] is True and w.log == ["draw sdxl"]


def test_report_only_says_what_it_would_do_and_stops_nothing(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    v = _view(tmp_path, REPORT)
    assert v["rest"]["mode"] == "report" and v["rest"]["offer"] is True
    got = rp.act("rest_draw", {"brief": "x"}, tmp_path, env=REPORT, free=6.0)
    assert got["ok"] is True and got["report"] is True and "queued" not in got
    assert got["note"].startswith("Report only") and "docker stop my-brain" in got["note"] and "Nothing was stopped" in got["note"]
    assert w.log == [] and rp.load(tmp_path)["job"] is None
    assert "rest: report" in (tmp_path / "render" / "comfy.log").read_text()
    assert rest.read_record(tmp_path)["state"] == "report"


# ---- what can go wrong, said plainly ---------------------------------------------------------------------------------------
def test_a_face_that_does_not_come_back_is_said_plainly_and_the_brain_still_starts(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.add("face start")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert w.log[-1] == "brain start: docker start my-brain"           # the agent can answer again, on tiles
    r = _view(tmp_path, ON)["rest"]
    assert "drawn face did not come back" in r["words"] and "out of memory" in r["words"]
    assert r["back_key"] is True and r["back_label"] == "Bring them back"
    assert rest.read_record(tmp_path)["down"] == ["face"]
    assert rp.load(tmp_path)["job"] is None and len(rp.load(tmp_path)["versions"]) == 1      # the picture is kept


def test_a_brain_that_does_not_come_back_is_said_plainly_with_its_command(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.add("brain start")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    r = _view(tmp_path, ON)["rest"]
    assert "brain did not come back" in r["words"] and "docker start my-brain" in r["words"] and "no such container" in r["words"]
    assert r["back_key"] is True and rest.read_record(tmp_path)["down"] == ["brain"]


def test_a_brain_started_that_never_answers_is_said_plainly(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.add("brain answers")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=dict(ON, CRISSA_RENDER_REST_BRAIN_WAIT_S="30"), free=6.0)
    r = _view(tmp_path, ON)["rest"]
    assert "has not answered" in r["words"] and r["back_key"] is True


def test_bring_them_back_tries_again_face_first(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.update({"face start", "brain start"})
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert sorted(rest.read_record(tmp_path)["down"]) == ["brain", "face"]
    w.fail.clear()
    del w.log[:]
    got = rp.act("rest_back", {}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is True
    assert w.log == ["face start", "brain start: docker start my-brain"]
    r = _view(tmp_path, ON)["rest"]
    assert r["back_key"] is False and "back" in r["words"] and rest.read_record(tmp_path)["down"] == []


def test_bring_them_back_with_nothing_resting_says_so(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    got = rp.act("rest_back", {}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is False and "Nothing is resting" in got["error"] and w.log == []


def test_a_face_that_will_not_stop_leaves_the_brain_alone(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.add("face stop")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert w.log == ["face stop"]                                       # no brain stop, no draw
    d = rp.load(tmp_path)
    assert d["job"] is None and d["versions"] == [] and "drawn face did not stop" in d["error"]


def test_a_brain_that_will_not_stop_brings_the_face_back(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    w.fail.add("brain stop")
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert w.log == ["face stop", "brain stop: docker stop my-brain", "face start"]
    d = rp.load(tmp_path)
    assert d["versions"] == [] and "brain did not stop" in d["error"] and "no such container" in d["error"]
    assert rest.read_record(tmp_path)["down"] == []


def test_no_room_even_with_both_resting_draws_nothing_and_brings_both_back(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch, free_after=9.0)
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=dict(ON, CRISSA_RENDER_REST_ROOM_WAIT_S="20"), free=6.0)
    assert w.log == ["face stop", "brain stop: docker stop my-brain", "face start", "brain start: docker start my-brain"]
    d = rp.load(tmp_path)
    assert d["versions"] == [] and "9 GB" in d["error"] and "Nothing was drawn" in d["error"]


def test_a_failed_draw_still_brings_both_back(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)

    def run_job(row, values, work, env=None, log=None):
        w.log.append("draw failed")
        raise RuntimeError("ComfyUI did not come up")
    monkeypatch.setattr(crissa_render_comfy, "run_job", run_job)
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=ON, free=6.0)
    assert w.log[-2:] == ["face start", "brain start: docker start my-brain"]
    assert "ComfyUI did not come up" in rp.load(tmp_path)["error"] and rest.read_record(tmp_path)["state"] == "back"


def test_a_player_restart_mid_rest_is_said_plainly_with_the_key(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    rest.write_record(tmp_path, {"state": "resting", "session": "an-earlier-player-run", "pid": 999999, "engine": "sdxl",
                                 "down": ["face", "brain"], "words": "Drawing on SDXL."})
    w.face_up = w.brain_up = False
    r = _view(tmp_path, ON)["rest"]
    assert r["running"] is False and r["back_key"] is True
    assert "player restarted" in r["words"] and "Bring them back" in r["words"]
    got = rp.act("rest_back", {}, tmp_path, env=ON, free=6.0)
    assert got["ok"] is True and w.log == ["face start", "brain start: docker start my-brain"]


def test_the_face_hold_spans_the_rest_until_the_face_is_back(tmp_path, monkeypatch):
    w = _rig(tmp_path, monkeypatch)
    held = []
    real_request, real_run = w.request, w.run

    def request(piece, action):
        held.append(("face " + action, bool(rp.face_hold(tmp_path))))
        return real_request(piece, action)

    def run(argv, timeout):
        held.append(("brain " + ("stop" if "stop" in argv else "start"), bool(rp.face_hold(tmp_path))))
        return real_run(argv, timeout)
    w.request, w.run = request, run
    rp.act("rest_draw", {"brief": "x"}, tmp_path, env=dict(ON, CRISSA_RENDER_FACE_HOLD="1"), free=6.0)
    assert held == [("face stop", True), ("brain stop", True), ("face start", True), ("brain start", False)]
    assert rp.face_hold(tmp_path) is None


# ---- the belt ----------------------------------------------------------------------------------------------------------------
def test_the_real_world_refuses_every_act_when_fenced(tmp_path):
    w = rest.World(tmp_path, {"CRISSA_RENDER_REST_LIVE_ROADS": "0"})
    assert w.request("flashhead", "stop")["ok"] is False
    code, out = w.run(["/bin/echo", "x"], 5.0)
    assert code != 0 and "fenced" in out


def test_the_new_file_is_in_the_package_list():
    d = json.loads((ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8"))
    core = d["packages"]["crissa-avatar"]
    assert "crissa_render_rest.py" in core["lib"] and "crissa_render_rest.py" in core["lib_why"]


def test_the_wall_defaults_ship_it_off():
    d = json.loads((ROOT / "config" / "crissa-wall-defaults.json").read_text(encoding="utf-8"))
    assert d["env"]["CRISSA_RENDER_REST_FOR_DRAW"] == "0" and "CRISSA_RENDER_REST_FOR_DRAW" in d["why"]
