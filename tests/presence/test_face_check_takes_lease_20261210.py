"""A security face check may borrow the camera (12-08, laid by hand on the owner's install, ported 12-10).

A face check (owners security_face_check, visit_lamp_click) asks for a lease with take=true. It takes over a lease an
ordinary owner holds, looks, and the finally gives the camera back. It never takes Setup's door step or a keep owner's
lease. Every other owner, and every ask without take, is refused exactly as before. No camera, no port: the lease
functions are driven in process and the seat shot's first post is captured.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "modules", "presence"))

import pytest  # noqa: E402


@pytest.fixture
def g():
    from crissa_presence import grabber as gm

    gm.resume_watchdogs(force=True)
    gm._lease = None
    yield gm
    gm._lease = None
    gm.resume_watchdogs(force=True)


def test_without_take_a_held_lease_refuses_as_before(g):
    assert g.acquire_lease("room_sweep", 30)["ok"]
    got = g.acquire_lease("security_face_check", 60)
    assert got["ok"] is False and got["error"] == "camera_leased" and got["owner"] == "room_sweep"
    assert "took" not in got
    assert g.lease_state()["owner"] == "room_sweep"


def test_take_borrows_an_ordinary_owners_lease_and_gives_it_back(g):
    assert g.acquire_lease("room_sweep", 30)["ok"]
    got = g.acquire_lease("security_face_check", 60, take=True)
    assert got["ok"] is True and got["took"] == "room_sweep" and got["owner"] == "security_face_check"
    assert g.lease_state()["owner"] == "security_face_check"
    assert g.release_lease(got["lease_id"])["released"] is True
    assert g.lease_state() is None


def test_take_never_takes_setups_door_step(g):
    assert g.acquire_lease("setup-door", 30)["ok"]
    got = g.acquire_lease("security_face_check", 60, take=True)
    assert got["ok"] is False and got["error"] == "camera_leased" and got["owner"] == "setup-door"
    assert g.lease_state()["owner"] == "setup-door"


def test_take_never_takes_any_keep_owner(g, monkeypatch):
    monkeypatch.setenv("RAIL_CAMERA_LEASE_KEEP", "setup-door,custom-keep")
    assert g.acquire_lease("custom-keep", 30)["ok"]
    got = g.acquire_lease("visit_lamp_click", 60, take=True)
    assert got["ok"] is False and got["owner"] == "custom-keep"


def test_take_on_a_free_camera_is_a_plain_grant(g):
    got = g.acquire_lease("security_face_check", 60, take=True)
    assert got["ok"] is True and got["took"] is None


def test_a_grant_without_take_has_the_old_keys(g):
    got = g.acquire_lease("room_sweep", 30)
    assert sorted(got) == ["lease_id", "ok", "owner", "renewed", "ttl_sec", "until"]


def test_the_route_passes_take_through():
    import inspect
    from crissa_presence import grabber as gm

    src = inspect.getsource(gm)
    assert 'take=bool(body.get("take"))' in src


@pytest.mark.parametrize("owner,want", [("security_face_check", True), ("visit_lamp_click", True),
                                        ("seat_shot", None), ("room_sweep", None)])
def test_seat_shot_asks_with_take_only_for_the_face_check_owners(monkeypatch, owner, want):
    from crissa_presence import room_sweep as rs, seat_shot as ss

    posted = []

    def fake_post(path, body, timeout=0):
        posted.append((path, dict(body)))
        return {"ok": False, "error": "camera_leased"}

    monkeypatch.setattr(rs, "_post", fake_post)
    from crissa_presence import camera_token as ct
    monkeypatch.setattr(ct, "borrowed", lambda: None)
    out = ss.shot_at(0, 0, owner=owner)
    assert out["error"] == "camera_leased"
    path, body = posted[0]
    assert path == "/v1/lease" and body.get("take") is want
