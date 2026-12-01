"""11-28 (the User: "make the window size smaller for display tool sequence. It defaults to huge and has never manually
reduced when I click it"; "or could only double from minimum in corner"): with CRISSA_WALL_CARD_CAP=N her tile beside a
page is at most N x her corner tile, his click toggles corner <-> beside for the whole sequence, and that click is never
swallowed or taken by a hidden opened pop. Unset = round 34-37 as before."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import house_wall_ascii as A  # noqa: E402
import house_wall_ascii_render as R  # noqa: E402
import crissa_home  # noqa: E402

# his glass and the box the player gave her tonight (wall.log 11-28 01:30:59)
W, H = 3440, 1440
HIS_BOX = (713, 275, 1582, 890)


def _pack(monkeypatch):
    monkeypatch.setattr(crissa_home, "is_house", lambda: False)


def test_the_cap_reads_a_number_and_is_off_by_default(monkeypatch):
    _pack(monkeypatch)
    assert A.card_cap({}) == 0.0
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "0"}) == 0.0
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "off"}) == 0.0
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "nan"}) == 0.0
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "2"}) == 2.0
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "0.5"}) == 1.0, "never smaller than her corner"
    monkeypatch.setattr(crissa_home, "is_house", lambda: True)
    assert A.card_cap({"CRISSA_WALL_CARD_CAP": "2"}) == 0.0, "never on the house"


def test_off_is_todays_box_byte_for_byte():
    g = R.Geom(W, H)
    for mode in ("room", "ft"):
        p = {"ft_mode": mode, "ft_card_box": HIS_BOX, "ft_card_right": True}
        assert R.ft_box(g, p) == R.ft_in_box(HIS_BOX, mode, right=True)
        assert R.ft_box(g, dict(p, ft_card_cap=None)) == R.ft_box(g, p)


def test_tonights_room_tile_was_the_whole_box_and_the_cap_doubles_her_corner(monkeypatch):
    _pack(monkeypatch)
    monkeypatch.delenv("HOUSE_WALL_U_FIT", raising=False)
    g = R.Geom(W, H)
    huge = R.ft_box(g, {"ft_mode": "room", "ft_card_box": HIS_BOX, "ft_card_right": True})
    assert huge[2:] == (1582, 890), "what he saw: 1582 x 890 px"
    corner = R.ft_box(g, {"ft_mode": "room"})
    assert corner[2:] == (410, 230), "her corner on his glass (the anchors file: pip 409 x 230)"
    capped = R.ft_box(g, {"ft_mode": "room", "ft_card_box": HIS_BOX, "ft_card_right": True, "ft_card_cap": 2.0})
    assert capped[2:] == (818, 460)
    assert capped[2] <= 2 * corner[2] + 1 and capped[3] <= 2 * corner[3] + 1
    assert max(capped[2] / corner[2], capped[3] / corner[3]) > 1.95, "as big as the cap allows"
    assert abs(capped[2] / capped[3] - 16 / 9) < 0.01, "her own shape"
    bx, by, bw, bh = HIS_BOX
    assert capped[0] + capped[2] == bx + bw, "against the page, as round 37 tucked her"
    assert abs((capped[1] + capped[3] / 2) - (by + bh / 2)) <= 1, "the box's vertical centre"


def test_the_face_shape_is_capped_on_its_own_corner(monkeypatch):
    _pack(monkeypatch)
    g = R.Geom(W, H)
    corner = R.ft_box(g, {"ft_mode": "ft"})
    capped = R.ft_box(g, {"ft_mode": "ft", "ft_card_box": HIS_BOX, "ft_card_cap": 2.0})
    assert capped[3] <= 2 * corner[3] + 1 and abs(capped[2] / capped[3] - 4 / 6) < 0.01


def test_a_tile_already_inside_the_cap_is_untouched():
    box = (100, 100, 300, 200)
    tile = R.ft_in_box(box, "room")
    assert R.ft_capped(tile, box, (409, 230), 2.0) == tile
    assert R.ft_capped(tile, box, (409, 230), 0.0) == tile


def test_his_click_toggles_for_the_whole_sequence():
    # beside a page: home until the page is down
    sent, said = A.card_seq_click(None, beside_now=True, page_up=True)
    assert sent == A.SEQ_HOME and "until the page is down" in said
    # held home, a page still up (the same card or the next one): back beside
    sent2, said2 = A.card_seq_click(sent, beside_now=False, page_up=True)
    assert sent2 is None and "back beside" in said2
    # held home, no page: today's click (the corner tile opens as always)
    assert A.card_seq_click(A.SEQ_HOME, beside_now=False, page_up=False) == (A.SEQ_HOME, "")
    assert A.card_seq_click(None, beside_now=False, page_up=False) == (None, "")


def test_the_hold_lasts_across_cards_and_ends_when_the_page_is_down():
    assert A.card_seq_box(HIS_BOX, A.SEQ_HOME) == (None, A.SEQ_HOME), "a second page in the same talk: still home"
    assert A.card_seq_box(None, A.SEQ_HOME) == (None, None), "page down: the hold is over"
    assert A.card_seq_box(HIS_BOX, None) == (HIS_BOX, None)
    assert A.card_seq_box(HIS_BOX, ("card", 1.0)) == (HIS_BOX, ("card", 1.0)), "round 36's hold is left to its own rule"


def test_the_wall_is_wired():
    src = (ROOT / "lib" / "house_wall_ascii.py").read_text(encoding="utf-8")
    assert 'cb, beside["sent_home"] = card_seq_box(cb, beside["sent_home"])' in src
    assert 'out["ft_card_cap"] = cap_' in src
    assert 'new_, said_ = card_seq_click(beside.get("sent_home"), beside.get("key") is not None,' in src
    assert 'if name == "ft" and big["which"] == "ft" and not big_anim["t0"] and not in_seq_:' in src
    assert 'if name == "ft" and (big["which"] != "ft" or in_seq_) and os.environ.get("HOUSE_FT_TILE_DRAG", "1") != "0":' in src
    assert 'on her tile during a page: kept (it woke the chrome too)' in src
    # the cap's branch runs before round 36's per-card click, and only under the switch
    i_cap = src.index('if name == "ft" and card_cap() and render_beside_card_on():')
    i_r36 = src.index('if name == "ft" and beside.get("key") is not None and beside_click_wins_on():')
    assert i_cap < i_r36


def test_the_size_anchor_is_dark():
    assert R.ft_anchor_on({}) is False
    assert R.ft_anchor_on({"CRISSA_FLASHHEAD_SIZE_TIERS": "1"}) is True


# ---- item D (the User 2026-11-28: "any open window if not minimized, even if not covering any portion of her window,
# prevent minimizing"): CRISSA_WALL_ONE_CLICK_HOME=1 ------------------------------------------------------------------

def test_one_click_home_is_dark_and_a_pack_only(monkeypatch):
    _pack(monkeypatch)
    assert A.one_click_home_on({}) is False
    assert A.one_click_home_on({"CRISSA_WALL_ONE_CLICK_HOME": "1"}) is True
    monkeypatch.setattr(crissa_home, "is_house", lambda: True)
    assert A.one_click_home_on({"CRISSA_WALL_ONE_CLICK_HOME": "1"}) is False


def test_her_tile_stays_in_the_input_shape_only_while_big_or_beside_a_page():
    hs = (1195.0, 411.0, 2295.0, 1030.0)
    assert A.one_click_box("ft", None, hs) == (1195, 411, 2295, 1030), "the opened pop"
    assert A.one_click_box(None, (W, H), hs) == (1195, 411, 2295, 1030), "beside a page"
    assert A.one_click_box(None, None, hs) is None, "her corner: as today"
    assert A.one_click_box("camera", None, hs) is None
    assert A.one_click_box("ft", None, None) is None


def test_a_press_with_the_chrome_asleep_lands_on_her():
    box = (1195, 411, 2295, 1030)
    assert A.one_click_name(None, 1500, 600, box) == "ft", "no chrome hit (asleep): her tile"
    assert A.one_click_name(None, 100, 100, box) is None, "elsewhere: bare glass, as today"
    assert A.one_click_name("ft_fold", 1500, 600, box) == "ft_fold", "an awake chrome key on her keeps its press"
    assert A.one_click_name(None, 1500, 600, None) is None, "off / corner: as today"


def test_the_shrink_from_beside_a_page_runs_on_the_curve_to_her_corner(monkeypatch):
    _pack(monkeypatch)
    g = R.Geom(W, H)
    corner = R.ft_box(g, {"ft_mode": "room"})
    src = (1477, 275, 818, 460)
    p = {"ft_mode": "room", "ft_shrink_from": src}
    assert R.ft_box(g, dict(p, ft_shrink_k=0.0)) == src
    mid = R.ft_box(g, dict(p, ft_shrink_k=0.5))
    assert all(min(src[i], corner[i]) <= mid[i] <= max(src[i], corner[i]) for i in range(4))
    assert R.ft_box(g, dict(p, ft_shrink_k=1.0)) == corner, "done: her corner"
    assert R.ft_box(g, {"ft_mode": "room"}) == corner, "no shrink keys: today"


def test_one_click_home_is_wired():
    src = (ROOT / "lib" / "house_wall_ascii.py").read_text(encoding="utf-8")
    assert "name = one_click_name(name, x, y, ock_)" in src
    assert "boxes.append(ock_b)     # 11-28: her big tile takes a click with the chrome asleep" in src
    assert 'if one_click_home_on() and ock_state["k"] != (big["which"], beside.get("key"), tuple(R.HOTSPOTS.get("ft") or ())):' in src
    assert src.count("_shrink_start()") >= 3, "both beside clicks (the cap's and round 36's) shrink on the curve"
    i_wake = src.index("if click_is_wake(ui[\"armed\"], ui.get(\"armed_xy\"), x, y, time.time()):")
    assert src.index("ock_ = one_click_box(") < i_wake, "the press on her is known before the wake rule"
