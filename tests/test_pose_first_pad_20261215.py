"""12-15 run 4 'missed here': the reply's first piece in the pose needs a longer silence before its voice (schedule + fetch land first)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("hs_pad", ROOT / "scripts" / "house-speak.py")
HS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HS)


def test_pose_pad_is_longer_desk_and_switch_off_are_today():
    assert HS.announced_min_pad_s("v2-knees-loop-read", env={}) == 0.9
    assert HS.announced_min_pad_s("v2-listen-screen", env={}) == HS.ANNOUNCED_MIN_PAD_S
    assert HS.announced_min_pad_s("v2-knees-loop-read", env={"CRISSA_KNEES_FIRST_PAD_S": "0"}) == HS.ANNOUNCED_MIN_PAD_S


def test_only_a_replys_first_piece_and_the_way_up_counts_as_the_pose():
    assert HS.announced_min_pad_s("v2-knees-way-up", env={}) == 0.9                    # run 5: p1's clock still named the way-up
    assert HS.announced_min_pad_s("v2-knees-loop-read", later=True, env={}) == HS.ANNOUNCED_MIN_PAD_S   # p2 got 0.787 and a 2.85 s join
