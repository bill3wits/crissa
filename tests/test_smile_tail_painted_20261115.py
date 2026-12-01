"""House-rails-da 2026-11-15: a line's [smile] tail is PAINTED with the library's series cell - the two filmed-rest branches stand aside while _smile
names a tile (the first library with a series cell showed 'speech: filmed rest (idle_rest off)' on every tail row and never wore the smile)."""
from pathlib import Path

COND = (Path(__file__).resolve().parents[1] / "scripts" / "house-conductor.py").read_text()


def test_both_filmed_rest_branches_stand_aside_for_the_smile():
    assert 'if klass == "rest" and not MOUTH_IDLE_REST and not _smile:' in COND
    assert 'and not MOUTH_IDLE_REST and MOUTH_REST_OPEN_FILMED and not _smile' in COND


def test_the_smile_is_decided_before_them():
    i_smile = COND.index("_smile = (self._sheet_smile(pl)")
    assert i_smile < COND.index('if klass == "rest" and not MOUTH_IDLE_REST and not _smile:')
    assert i_smile < COND.index('and not MOUTH_IDLE_REST and MOUTH_REST_OPEN_FILMED and not _smile')
