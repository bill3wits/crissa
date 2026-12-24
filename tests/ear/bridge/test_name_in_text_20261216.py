"""12-16, his: 'can we make STT prefer Crissa over Krista, Chris, etc?' ('Thanks, Crissa' was sent to her brain as 'Thanks, Chris.').
wake.her_name_in_text writes her name where the text addresses her; a mention is never touched. Kill CRISSA_NAME_IN_TEXT=0."""
import pytest

from crissa_bridge.wake import her_name_in_text


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.delenv("CRISSA_NAME_IN_TEXT", raising=False)


@pytest.mark.parametrize("t,out", [
    ("Thanks, Chris.", "Thanks, Crissa."),
    ("Thank you, Chris.", "Thank you, Crissa."),
    ("Thanks Chris!", "Thanks Crissa!"),
    ("Hey, Krista. Could you read the memo?", "Hey, Crissa. Could you read the memo?"),
    ("Hey Krista, read it again", "Hey Crissa, read it again"),
    ("Chris, can you put that back on the screen", "Crissa, can you put that back on the screen"),
    ("Chris, please put that back on the screen for me.", "Crissa, please put that back on the screen for me."),
    ("Okay Chrissa, go on", "Okay Crissa, go on"),
    ("Okay, Chris, go on", "Okay, Crissa, go on"),
    ("And Chris, can you read that Genesis chapter again?", "And Crissa, can you read that Genesis chapter again?"),
    ("So, Christa, what time is it?", "So, Crissa, what time is it?"),
    ("Krista: read the next part", "Crissa: read the next part"),
    ("Kris?", "Crissa?"),
    ("Chris.", "Crissa."),
    ("Krista", "Crissa"),
    ("Yes, Chris", "Yes, Crissa"),
    ("That is great, Chris.", "That is great, Crissa."),
    ("Can you read that again, Krista?", "Can you read that again, Crissa?"),
    ("Hey Chrissa", "Hey Crissa"),
    ("Hey Cressa, can you read from?", "Hey Crissa, can you read from?"),
    ("Hey, Krissa! Can you read from Genesis again for me?", "Hey, Crissa! Can you read from Genesis again for me?"),
    ("Chrisa, stop", "Crissa, stop"),
    ("what about Chrysa and the file", "what about Crissa and the file"),
    ("Hi Krisa", "Hi Crissa"),
    ("Okay Kokrissa", "Okay Crissa"),
    ("CHRIS, STOP", "CRISSA, STOP"),
    ("chris, read it", "Crissa, read it"),
    ("Thanks, Crissa", "Thanks, Crissa"),
    ("Hey Crissa, what time is it?", "Hey Crissa, what time is it?"),
])
def test_addressed_name_becomes_crissa(t, out):
    assert her_name_in_text(t) == out


@pytest.mark.parametrize("t", [
    "I told Chris about it",
    "Chris is coming over",
    "And Chris is coming over",
    "So Chris went home",
    "Krista's file is on the desk",
    "Please send the file to Chris",
    "Christmas dinner is at four",
    "Christmas, then the new year",
    "The crisper drawer, the crisis",
    "Christa called yesterday",
    'The memo says "Chris, please sign here" at the bottom',
    'He wrote: "Thanks, Chris."',
    "Chris and Krista went home",
    "Hey Chris what time is it",
    "",
    "   ",
    "Read the memo",
])
def test_a_mention_is_left_alone(t):
    assert her_name_in_text(t) == t


def test_switch_off_is_unchanged(monkeypatch):
    for v in ("0", "off", "false", "no"):
        monkeypatch.setenv("CRISSA_NAME_IN_TEXT", v)
        assert her_name_in_text("Thanks, Chris.") == "Thanks, Chris."
        assert her_name_in_text("Okay Chrissa, go on") == "Okay Chrissa, go on"


def test_it_never_changes_what_wakes_her():
    # the ear's own text is what opens a turn; the rewrite is applied to the dispatch only
    from crissa_bridge.wake import wake_match
    assert not wake_match("Thanks, Chris.")["hit"]
