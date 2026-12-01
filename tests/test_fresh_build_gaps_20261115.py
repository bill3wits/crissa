"""The two fresh-library gaps the all-switches rehearsal found (house-rails-da 2026-11-15, house-rails-49's GO):
1. a retired class's playlist slot (ER) leaves when its heir (R) holds one in the same bin - one rule, mouth_viseme.retired_slots,
   read by pose-install-picks under HOUSE_INSTALL_FOLD_RETIRED;
2. a silent film supplies no tile of its own under HOUSE_SILENT_FILM_NO_TILES: its cells come from talking takes at the bin's station,
   and a bin no talking take fills (a flourish's glance past 40 deg) is not listed. Off = byte for byte."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import mouth_playlist as MP  # noqa: E402
import mouth_viseme as MV  # noqa: E402


def test_a_retired_slot_beside_its_heir_is_named_and_one_without_is_kept():
    idx = {"forward/0/ER": "a.png", "forward/0/R": "b.png", "profile/0/ER": "c.png", "forward/0/EE": "d.png"}
    assert MV.retired_slots(idx) == {"forward/0/ER": "forward/0/R"}


def test_lib_switch_reads_the_env_then_the_library(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_X_SWITCH", raising=False)
    assert MV.lib_switch("HOUSE_X_SWITCH", tmp_path) is False
    (tmp_path / "turn-fill.env").write_text("HOUSE_X_SWITCH=1\n")
    assert MV.lib_switch("HOUSE_X_SWITCH", tmp_path) is True
    monkeypatch.setenv("HOUSE_X_SWITCH", "0")
    assert MV.lib_switch("HOUSE_X_SWITCH", tmp_path) is False


def _e(file, frame, pb, vis="", yaw=0.0):
    return {"file": file, "frame": frame, "t": frame / 24.0, "pitch_bin": pb, "yaw_bin": "0", "pose": "up", "yaw": yaw, "pitch": 0.0,
            "open": 0.2, "viseme": vis, "tile": "visemes/phoneme-map/tiles/%s_f%04d_%s_0_fc1.png" % (file[:-4], frame, pb),
            "head": {"s": 1.0}}


def _build(no_tiles):
    mine = [_e("clip-glance.mp4", i, "forward") for i in range(4)] + [_e("clip-glance.mp4", 4, "profile", yaw=-41.7)]
    donors = [_e("clip-talk.mp4", 10 + i, "forward", vis=v) for i, v in enumerate(("rest", "EE", "MBP", "R"))]
    return MP.build_playlist(clip="glance", file="clip-glance.mp4", pose="up", entries=mine, donors=donors, fps=24.0,
                             own_speaks=False, silent_no_tiles=no_tiles)


def test_a_silent_film_supplies_no_tile_and_its_unfilled_profile_bin_leaves():
    pl = _build(True)
    assert pl["bins"] == ["forward/0"]
    assert pl["index"] and all("clip-glance" not in str(t) and "/glance_" not in str(t) for t in pl["index"].values())
    assert pl["index"]["forward/0/EE"].endswith("talk_f0011_forward_0_fc1.png")
    assert not any(m.startswith("profile/") for m in pl["coverage"]["missing"])


def test_a_silent_film_keeps_its_home_bin_before_any_talking_take_is_picked():
    # rehearsal (b) rerun 2026-11-15: at the library step no donor is labelled yet; listen lost its only bin, so step 9 had nowhere to land
    mine = [_e("clip-listen.mp4", i, "forward") for i in range(4)] + [_e("clip-listen.mp4", 4, "profile", yaw=-41.7)]
    pl = MP.build_playlist(clip="listen", file="clip-listen.mp4", pose="up", entries=mine, donors=[], fps=24.0,
                           own_speaks=False, silent_no_tiles=True)
    assert pl["bins"] == ["forward/0"]
    assert pl["index"] == {} or all("/listen_" not in str(t) for t in pl["index"].values())
    assert any(m.startswith("forward/0/") for m in pl["coverage"]["missing"])


def test_off_is_the_old_rule():
    pl = _build(False)
    assert "profile/0" in pl["bins"]
    assert any("glance_f0004_profile" in str(t) for t in pl["index"].values())
    assert _build(None) == pl or os.environ.get("HOUSE_SILENT_FILM_NO_TILES") == "1"


def test_the_install_reads_the_one_rule_after_the_picks_land():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "pose-install-picks.py").read_text()
    assert 'if lib_switch("HOUSE_INSTALL_FOLD_RETIRED", pose):' in src and "retired_slots(pl.get(\"index\") or {})" in src
    assert src.index("# THE STATION ROWS (the User 2026-11-05)") < src.index('if lib_switch("HOUSE_INSTALL_FOLD_RETIRED", pose):') < src.index("if RETONE_DOWN:")
