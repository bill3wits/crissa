"""Item 7 (95's queue, 12-05): the browser Wall's text box shows her road's notes and keeps his words, so "wall" may
join the bridge's allow-list (R1): a look / busy / hunting answer puts his line back in the box and shows its note (not
"Not asked (409)"); a sent turn shows the road's note (Guest mode) or "Asked."."""
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[1] / "display" / "crissa-wall.html").read_text(encoding="utf-8")


def _handler() -> str:
    a = PAGE.index('$("say").addEventListener("keydown"')
    return PAGE[a:PAGE.index("catch (e)", a)]


def test_a_look_or_busy_answer_keeps_his_words_and_shows_its_note():
    h = _handler()
    assert "j.look || j.busy" in h and '$("say").value = text' in h
    assert h.index("j.look || j.busy") < h.index("!r.ok")


def test_a_sent_turn_shows_the_roads_note():
    assert 'msg(j.note || "Asked.")' in _handler()
