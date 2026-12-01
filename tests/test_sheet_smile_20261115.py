"""THE NON-VERBAL SMILE and the library's switch (lib/sheet_tags, 2026-11-15; dark: the library's HOUSE_MOUTH_SHEET_TAGS line).
The User 2026-11-15: "smile should trigger a *series of tiles* rendered anchored to her face"; "we have a flourish with crissa herself in it,
smile non-verbal is mouth tiles on that render"; the flourishes are things she does by herself through the day, never something her line cues;
"keep eveything systemic"."""
import ast
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import mouth_playlist as MP  # noqa: E402
import sheet_tags as T  # noqa: E402

SPEAK = (ROOT / "scripts" / "house-speak.py").read_text()
COND = (ROOT / "scripts" / "house-conductor.py").read_text()


def _lift(src, name, dedent=0):
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.FunctionDef) and n.name == name:
            seg = ast.get_source_segment(src, n)
            return "\n".join(l[dedent:] if l.startswith(" " * dedent) else l for l in seg.splitlines())
    raise KeyError(name)


def test_smile_is_a_span_and_a_series_and_cues_no_flourish(monkeypatch):
    assert "HOUSE_MOUTH_SMILE_CUE" not in SPEAK and "SMILE_CUE" not in COND and "sheet_smile_cue" not in SPEAK
    assert "/v1/cue" not in _lift(SPEAK, "smile_tail")
    note = T.smile_note(5.2, 1.25)
    assert note == {"emote": "smile@5.20-6.45"} and T.emote_note("smirk", 5.2, 1.25) == {"emote": "smirk@5.20-6.45"}
    assert T.emote_at(T.emote_note("frown", 5.2, 1.25), 100.0, 105.83)[0] == "frown"
    assert abs(T.smile_frac(note, 100.0, 105.2)) < 1e-6 and abs(T.smile_frac(note, 100.0, 105.825) - 0.5) < 1e-6
    assert T.smile_frac(note, 100.0, 105.19) is None and T.smile_frac(note, 100.0, 106.45) is None
    for bad in (None, {}, {"emote": ""}, {"emote": "smile@"}, {"emote": "@1-2"}, {"loud": "1-2"}):
        assert T.smile_frac(bad, 100.0, 105.5) is None
    tiles = ["t/s1.png", "t/s2.png", "t/s3.png", "t/s2.png", "t/s1.png"]                 # rest -> smile -> rest
    assert [T.series_tile(tiles, f) for f in (0.0, 0.19, 0.2, 0.5, 0.79, 0.99)] == ["t/s1.png", "t/s1.png", "t/s2.png", "t/s3.png", "t/s2.png", "t/s1.png"]
    assert T.series_tile([], 0.5) is None and T.series_tile(tiles, None) is None
    monkeypatch.delenv("HOUSE_MOUTH_SMILE_S", raising=False)
    assert T.smile_seconds() == 1.25
    monkeypatch.setenv("HOUSE_MOUTH_SMILE_S", "2")
    assert T.smile_seconds() == 2.0
    monkeypatch.setenv("HOUSE_MOUTH_SMILE_S", "90")
    assert T.smile_seconds() == 1.25                                                     # a silly value is the default


def _paint(clock, series, now=105.8, air_at=100.0, mailbox=True, monkeypatch=None, cell="smile"):
    monkeypatch.setitem(sys.modules, "mouth_playlist", types.SimpleNamespace(cell_series=lambda pl, f, c: list(series) if c == cell else []))
    box = types.SimpleNamespace(d={"clock": clock, "air_at": air_at}) if mailbox else None
    g = {"MAILBOX": box, "time": types.SimpleNamespace(time=lambda: now)}
    exec(_lift(COND, "_sheet_smile", dedent=4), g)
    return g["_sheet_smile"](types.SimpleNamespace(i=7), {})


def test_the_painter_walks_the_librarys_smile_series_inside_the_span_only(monkeypatch):
    clock = {"emote": "smile@5.20-6.45"}
    tiles = ["t/s1.png", "t/s2.png", "t/s3.png", "t/s2.png", "t/s1.png"]
    assert _paint(clock, tiles, now=105.21, monkeypatch=monkeypatch) == "t/s1.png"
    assert _paint(clock, tiles, now=105.83, monkeypatch=monkeypatch) == "t/s3.png"
    assert _paint(clock, tiles, now=106.44, monkeypatch=monkeypatch) == "t/s1.png"
    assert _paint(clock, tiles, now=104.0, monkeypatch=monkeypatch) is None          # she is still speaking
    assert _paint(clock, tiles, now=107.0, monkeypatch=monkeypatch) is None          # the smile is over
    assert _paint(clock, [], monkeypatch=monkeypatch) is None                        # a library with no smile cell: today's rest
    assert _paint({"loud": "5.2-6.4"}, tiles, monkeypatch=monkeypatch) is None       # a line with no [smile]
    assert _paint({"emote": "smirk@5.20-6.45"}, tiles, monkeypatch=monkeypatch) is None                    # a smirk never wears the smile cell
    assert _paint({"emote": "smirk@5.20-6.45"}, tiles, monkeypatch=monkeypatch, cell="smirk") == "t/s3.png"  # it wears its own
    assert _paint(clock, tiles, mailbox=False, monkeypatch=monkeypatch) is None
    assert '_smile = (self._sheet_smile(pl) if (SHEET_TAGS and klass in ("rest", "rest-open") and self.mouth.force_class is None' in COND


def test_house_speak_gives_the_smile_a_tail_of_plain_rest_rows(monkeypatch):
    class Q:
        def __init__(self):
            self.items = []

        def put_nowait(self, x):
            self.items.append(x)

    def run(smile, on=True):
        q = Q()
        g = {"_sheet_tags": (lambda: T) if on else (lambda: None), "_SHEET_SMILE": smile, "MOUTH_HOP_MS": 20.8333, "_AIR_WHO": "crissa",
             "sheet_loud_note": lambda air: {}, "split_payload": lambda p: [p]}
        exec(_lift(SPEAK, "smile_tail"), g)
        g["smile_tail"](types.SimpleNamespace(air_at=1000.0, sr=24000, _q=q), 1005.2)
        return q.items
    monkeypatch.delenv("HOUSE_MOUTH_SMILE_S", raising=False)
    (p,) = run("smile")
    assert run("frown")[0]["clock"] == {"emote": "frown@5.20-6.45"}
    assert p["air_at"] == 1000.0 and p["pts0"] == 1005.2 and p["air_until"] == 1006.45 and p["clock"] == {"emote": "smile@5.20-6.45"}
    assert len(p["rms"]) == len(p["visemes"]) == 60 and set(p["visemes"]) == {0} and set(p["rms"]) == {0.0}     # plain rest: no new id on the wire
    assert run(None) == [] and run("smile", on=False) == []                                                      # no [smile], or the switch off
    assert 'env["HOUSE_SPEAK_SMILE_TAIL"] = str(_SHEET_SMILE)' in SPEAK and 'os.environ.get("HOUSE_SPEAK_SMILE_TAIL") or None' in SPEAK
    assert "smile_tail(self, air_until)" in SPEAK


def test_sheet_tags_are_the_librarys_switch_and_ride_the_spawned_house_speak(tmp_path, monkeypatch):
    (tmp_path / "turn-fill.env").write_text("HOUSE_MOUTH_SHEET_TAGS=1   # her loud tags\nHOUSE_MOUTH_SMILE_S=1.5\n")
    monkeypatch.delenv("HOUSE_MOUTH_SHEET_TAGS", raising=False)
    monkeypatch.delenv("HOUSE_MOUTH_SMILE_S", raising=False)
    g = {"os": os, "POSE_DIR": tmp_path}
    exec(_lift(COND, "_front3d_lib_line"), g)
    line = g["_front3d_lib_line"]
    on = line("HOUSE_MOUTH_SHEET_TAGS", "0").lower() in ("1", "true", "yes", "on")
    assert on and line("HOUSE_MOUTH_SMILE_S", "") == "1.5"
    g.update(SHEET_TAGS=on, SMILE_S=line("HOUSE_MOUTH_SMILE_S", ""), EMOTES="")
    exec(_lift(COND, "sheet_tag_env"), g)
    assert g["sheet_tag_env"]() == {"HOUSE_MOUTH_SHEET_TAGS": "1", "HOUSE_MOUTH_SMILE_S": "1.5"}
    g.update(SMILE_S="")
    assert g["sheet_tag_env"]() == {"HOUSE_MOUTH_SHEET_TAGS": "1"}
    g.update(SHEET_TAGS=False)
    assert g["sheet_tag_env"]() == {}                                   # a library without the line: house-speak is told nothing
    (tmp_path / "turn-fill.env").write_text("# nothing\n")
    assert line("HOUSE_MOUTH_SHEET_TAGS", "0") == "0"
    monkeypatch.setenv("HOUSE_MOUTH_SHEET_TAGS", "1")
    assert line("HOUSE_MOUTH_SHEET_TAGS", "0") == "1"                   # the env still wins (a bench's own switch)
    assert 'SHEET_TAGS = _front3d_lib_line("HOUSE_MOUTH_SHEET_TAGS", "0")' in COND and "env.update(sheet_tag_env())" in COND
    assert COND.index("SHEET_TAGS = _front3d_lib_line(") < COND.index("LOUD_BAKE = (SHEET_TAGS or A2F_SIZE)")


def test_cell_series_returns_the_whole_ordered_list():
    pl = {"frames": [{"pitch_bin": "desk", "yaw_bin": "0"}, {"pitch_bin": "forward", "yaw_bin": "0"}],
          "index": {MP.index_key("forward", "0", "smile"): ["t/s1.png", "t/s2.png", "t/s1.png"], MP.index_key("forward", "0", "EH"): "t/eh.png"}}
    assert MP.cell_series(pl, 1, "smile") == ["t/s1.png", "t/s2.png", "t/s1.png"]
    assert MP.cell_series(pl, 0, "smile") == [] and MP.cell_series(pl, 1, "nope") == [] and MP.cell_series({}, 0, "smile") == []
    assert MP.cell_series(pl, 1, "EH") == ["t/eh.png"]


def test_emotes_are_named_by_the_library_and_a_shush_has_a_word_for_her_mouth(monkeypatch):
    """the User 2026-11-15: "smile, smirk, frown, maybe a Shh ... we can invoke in emotes straight from crissa" """
    monkeypatch.delenv("HOUSE_MOUTH_EMOTES", raising=False)
    assert T.emotes() == {"smile", "smirk", "frown"}
    assert T.pop_emote("Well, well. [smirk]") == ("Well, well.", "smirk") and T.pop_emote("No tag.") == ("No tag.", None)
    assert T.pop_smile("Thanks. [smile]") == ("Thanks.", True)
    assert T.pop_emote("Hm [pout] okay.")[1] is None                       # not in the list: left alone
    monkeypatch.setenv("HOUSE_MOUTH_EMOTES", "smile, pout")
    assert T.emotes() == {"smile", "pout"} and T.pop_emote("Hm [pout] okay.") == ("Hm okay.", "pout")
    assert T.strip("Hm [pout] okay [smirk]") == "Hm okay [smirk]"          # this library has no smirk: the tag is not ours to take
    assert "shh" in T.mouth_line("Quiet now. [shush]") and T.VOICED_TAGS["shush"] == "shh"
