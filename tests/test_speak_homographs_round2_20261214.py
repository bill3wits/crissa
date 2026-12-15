"""HER HOMOGRAPHS, ROUND 2 (12-14, his words: 'we really need to teach her past tense of Live and read and likely lead';
'lead for the substance'). The table does the work (config/speak-homographs.json; lib/speakable.apply_homographs):
READ is past ('red') by a past-time word or a narrative past verb in the clause; the verb LIVE is short i ('liv', 'livd',
'livz'), the adjective long ('lyve'), the noun 'lives' long ('lyvz'); LEAD the substance is 'led'. Off = the text as it is."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import speakable as S  # noqa: E402

READ = [
    ("I read it yesterday.", "I red it yesterday."),
    ("She read the lease two days ago.", "She red the lease two days ago."),
    ("We read the memo last night.", "We red the memo last night."),
    ("He opened the folder and read the letter.", "He opened the folder and red the letter."),
    ("And he read the letter aloud to them.", "And he red the letter aloud to them."),
    ("They read what she wrote.", "They red what she wrote."),
    ("I read it before.", "I red it before."),
    ("We read it once.", "We red it once."),
    ("He took the file and read it.", "He took the file and red it."),
    # stays 'reed'
    ("Read the memo we sent.", "Reed the memo we sent."),
    ("I will read it tomorrow.", "I will reed it tomorrow."),
    ("I'll read what he said.", "I'll reed what he said."),
    ("Can you read what he wrote?", "Can you reed what he wrote?"),
    ("Did you read it yesterday?", "Did you reed it yesterday?"),
    ("Please read the report that was filed.", "Please reed the report that was filed."),
    ("I want to read what she said.", "I want to reed what she said."),
    ("Let me read it before we go.", "Let me reed it before we go."),
    ("I am going to read it once.", "I am going to reed it once."),
    ("I read the news every morning.", "I reed the news every morning."),
    ("Read it before signing.", "Reed it before signing."),
    ("I have read it.", "I have red it."),
    ("Shall I read it to you?", "Shall I reed it to you?"),
]

LIVE = [
    ("I live in Denver.", "I liv in Denver."),
    ("They live with friends.", "They liv with friends."),
    ("You can live there for free.", "You can liv there for free."),
    ("They lived there forty years.", "They livd there forty years."),
    ("He lived in Ohio.", "He livd in Ohio."),
    ("She lives in Dallas.", "She livz in Dallas."),
    ("The tenant lives on site.", "The tenant livz on site."),
    ("Their lives changed.", "Their lyvz changed."),
    ("A cat has nine lives.", "A cat has nine lyvz."),
    ("The program saved lives.", "The program saved lyvz."),
    ("A live wire.", "A lyve wire."),
    ("We are live on air now.", "We are lyve on air now."),
    ("Go live now.", "Go lyve now."),
    ("The living room is large.", "The living room is large."),
]

LEAD = [
    ("The pipes have lead paint on them.", "The pipes have led paint on them."),
    ("Lead-based paint was found.", "Led-based paint was found."),
    ("The building has lead pipes.", "The building has led pipes."),
    ("There are lead levels above the limit.", "There are led levels above the limit."),
    ("The report names lead poisoning as a risk.", "The report names led poisoning as a risk."),
    ("A lead abatement plan is required.", "A led abatement plan is required."),
    ("The unit is lead-free.", "The unit is led-free."),
    ("We found traces of lead in the soil.", "We found traces of led in the soil."),
    ("They tested for lead and copper.", "They tested for led and copper."),
    ("The lead hazard disclosure is signed.", "The led hazard disclosure is signed."),
    ("Lead in the water was low.", "Led in the water was low."),
    # stays as written (the verb / the noun that is not the metal)
    ("Take the lead on this deal.", "Take the lead on this deal."),
    ("She will lead the team.", "She will lead the team."),
    ("A sales lead came in.", "A sales lead came in."),
    ("The lead time is six weeks.", "The lead time is six weeks."),
    ("The lead investor signed.", "The lead investor signed."),
]


@pytest.mark.parametrize("src,want", READ + LIVE + LEAD)
def test_round_two(monkeypatch, src, want):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_speech(src) == want


def test_off_is_today(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "0")
    for src, _ in READ + LIVE + LEAD:
        assert S.for_speech(src) == src


def test_display_keeps_the_real_spelling(monkeypatch):
    monkeypatch.setenv("HOUSE_SPEAK_HOMOGRAPHS", "1")
    assert S.for_display("They lived there. Lead paint.") == "They lived there. Lead paint."
