"""12-05: the glass's drive hits file (<HOUSE_WALL_QT_HITS>.black) is rewritten in place several times a second while a
drive reads it; a read could land on an empty or half-written file (the room drive died on such a read at 13:43 and
hung the stamp). The write is now a temp file in the same folder + os.replace: a reader beside the writer never sees
a torn file. No Qt: BlackHost._report runs on a stand-in self."""
import json, sys, threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import wall_qt_black as B  # noqa: E402


class _W:
    def __init__(self, vis=True):
        self._v = vis

    def geometry(self):
        return SimpleNamespace(x=lambda: 1, y=lambda: 2, width=lambda: 3, height=lambda: 4)

    def isVisible(self):
        return self._v


def _stand_in():
    panel = _W()
    panel.slot, panel.anchor, panel._layout = "face", (600, 1080), []
    return SimpleNamespace(state="face" + "x" * 200000, wall_key=_W(), panel=panel,
                           ui=SimpleNamespace(showing=lambda: False), _uni=None, full=False, fill=True,
                           pref=lambda: {"ft_size": 1.0}, _letter_painted=lambda: False)


def test_a_reader_beside_the_writer_never_sees_a_torn_hits_file(tmp_path, monkeypatch):
    base = tmp_path / "hits"
    monkeypatch.setenv("HOUSE_WALL_QT_HITS", str(base))
    me = _stand_in()
    B.BlackHost._report(me)                      # the file exists before the reader starts
    stop, torn, reads = threading.Event(), [], [0]

    def reader():
        f = Path(str(base) + ".black")
        while not stop.is_set():
            try:
                json.loads(f.read_text())
            except ValueError as e:
                torn.append(str(e)[:60])
            reads[0] += 1

    t = threading.Thread(target=reader)
    t.start()
    try:
        for _ in range(400):
            B.BlackHost._report(me)
    finally:
        stop.set()
        t.join()
    assert reads[0] > 50
    assert not torn, "%d of %d reads saw a torn or empty hits file: %s" % (len(torn), reads[0], torn[:3])
    assert json.loads(Path(str(base) + ".black").read_text())["slot"] == "face"
    assert not [p for p in tmp_path.iterdir() if p.name != "hits.black"], "a temp file was left behind"
