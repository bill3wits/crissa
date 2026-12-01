"""SPEECH HOLDS (lib/speech_hold, house-rails-opus 2026-11-16; the User 06:10 "throw a pause past 30d ... see how it flows for her to resume"):
fragments at sentence + comma breaks, one piece between two holds, a hold where a piece would run into a span (her voice's start-up counted),
the resume styles, off by default."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import speech_hold as SH  # noqa: E402


def test_fragments_keep_every_word_and_its_punctuation():
    t = "I was thinking about the plan, and honestly, I believe we can finish it by Friday. If not, Monday!"
    fr = SH.fragments(t)
    assert fr == ["I was thinking about the plan,", "and honestly,", "I believe we can finish it by Friday.", "If not,", "Monday!"]
    assert " ".join(fr).split() == t.split()


def test_one_piece_when_nothing_is_in_the_way():
    fr = SH.fragments("I was thinking about the plan, and honestly, I believe we can finish it by Friday.")
    pl = SH.plan(fr, [(400, 450, "turn")], 0, 24.0, lead_s=0.9)
    assert len(pl) == 1 and pl[0]["hold"] is None and pl[0]["text"] == " ".join(fr)


def test_a_hold_where_a_fragment_would_run_into_a_span():
    fr = SH.fragments("I was thinking about the plan, and honestly, I believe we can finish it by Friday.")
    pl = SH.plan(fr, [(105, 120, "smile")], 0, 24.0, lead_s=0.9)
    # from f22 (0.9 s of start-up): 22-75 and 75-100 fit before the smile; "I believe ..." would run into it, so it waits
    assert [p["hold"] for p in pl] == [None, (105, 120, "smile")]
    assert pl[0]["text"] == "I was thinking about the plan, and honestly," and pl[1]["text"] == "I believe we can finish it by Friday."


def test_the_start_up_lead_moves_the_first_word():
    fr = SH.fragments("Well, I was thinking about it.")
    assert SH.plan(fr, [(30, 60, "turn")], 0, 24.0, lead_s=0.0)[0]["hold"] is None
    assert SH.plan(fr, [(30, 60, "turn")], 0, 24.0, lead_s=0.9)[0]["hold"] is not None


def test_resume_styles():
    fr = SH.fragments("I was thinking about the plan, and honestly, I believe it.")
    piece = {"text": "and honestly, I believe it.", "frags": [1, 2], "hold": (1, 2, "turn")}
    assert SH.resume_text("continue", piece, fr, 0) == "and honestly, I believe it."
    assert SH.resume_text("restart", piece, fr, 0) == "I was thinking about the plan, and honestly, I believe it."
    # "So," is the resume (the User 09:2x); a joining word is traded for it, never doubled
    assert SH.resume_text("bridge", piece, fr, 0) == "So, honestly, I believe it."
    assert SH.resume_text("bridge", dict(piece, text="I believe it."), fr, 1) == "So, I believe it."
    assert SH.resume_text("bridge", dict(piece, text="Honestly, yes."), fr, 0) == "So, honestly, yes."
    assert SH.resume_text("bridge", dict(piece, text="So we can finish it."), fr, 0) == "So we can finish it."
    assert SH.resume_text("bridge", dict(piece, text="But then it rained."), fr, 0) == "So, then it rained."
    assert SH.resume_text("bridge", dict(piece, text="I believe it."), fr, 1, ("So,", "Now,")) == "Now, I believe it."


def test_dark_by_default_and_the_library_line(tmp_path, monkeypatch):
    monkeypatch.delenv("HOUSE_SPEECH_HOLD", raising=False)
    monkeypatch.delenv("HOUSE_SPEECH_HOLD_RESUME", raising=False)
    assert SH.on(tmp_path) is False and SH.resume_style(tmp_path) == "bridge"
    (tmp_path / "turn-fill.env").write_text("HOUSE_SPEECH_HOLD=1\nHOUSE_SPEECH_HOLD_RESUME=bridge\n")
    assert SH.on(tmp_path) is True and SH.resume_style(tmp_path) == "bridge"


def test_spans_file(tmp_path):
    (tmp_path / "clip-x.silent.json").write_text(json.dumps({"spans": [[36, 70, "turn"], [80, 136, "smile"], [5, 9]]}))
    sp = SH.load_spans(tmp_path, "clip-x.mp4")
    assert sp == [(5, 9, "hand"), (36, 70, "turn"), (80, 136, "smile")]
    assert SH.span_at(sp, 50)[2] == "turn" and SH.next_span(sp, 71, 79) is None and SH.next_span(sp, 71, 81)[2] == "smile"


def test_house_speak_is_untouched_when_off():
    src = (ROOT / "scripts" / "house-speak.py").read_text(encoding="utf-8")
    assert 'if not pose_dir or not port or not SH.on(pose_dir) or os.environ.get("HOUSE_CONDUCTOR_ROLE", "") != "bench":' in src
    assert ("held = speak_held(text, sys.argv[1:])" in src
            or "held = speak_held(text, _argv_unheld(sys.argv[1:]))" in src)    # the FlashHead branch: see below
    if "_argv_unheld(" in src:                     # it drops only --prepare-hold; any other argument list is unchanged
        i = src.index("def _argv_unheld(")
        ns = {}
        exec(src[i:src.index("\n\n\n", i)], ns)
        assert ns["_argv_unheld"](["--text", "hi", "--voice", "x"]) == ["--text", "hi", "--voice", "x"]
        assert ns["_argv_unheld"](["--text", "hi", "--prepare-hold"]) == ["--text", "hi"]


def test_a_loop_comes_round_again():
    # glance-2 2026-11-16: from f118 a 6 s piece ran off the 210-frame loop into the next pass's turn 36-70
    fr = SH.fragments("Well, I was thinking about the plan for this week, and honestly I believe we can finish it by Friday.")
    assert len(SH.plan(fr, [(36, 70, "turn")], 137, 24.0, lead_s=0.0)) == 1                  # the old plan never looked past the end
    pl = SH.plan(fr, [(36, 70, "turn")], 137, 24.0, n_frames=210, lead_s=0.0)
    assert len(pl) == 2 and pl[1]["hold"] == (36, 70, "turn")
    assert SH.wrapped([(36, 70, "turn")], 210, passes=1) == [(36, 70, "turn"), (246, 280, "turn")]


def test_a_held_piece_waits_past_the_next_span_too():
    fr = SH.fragments("Well, I was thinking about the plan for this week, and honestly I believe we can finish it by Friday.")
    pl = SH.plan(fr, [(36, 70, "turn"), (80, 136, "smile")], 0, 24.0, n_frames=210, lead_s=0.9)
    # "I was thinking ..." waits out the turn AND the smile (from f137), so "and honestly ..." runs into the next pass's turn and waits again
    assert [p["hold"] for p in pl] == [None, (36, 70, "turn"), (36, 70, "turn")]
