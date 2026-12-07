"""12-07, his test of 26: 'make her answer to Chris if she doesn't'. 'Chris, read me Genesis chapter one.' woke her; 'And Chris, can
you read that Genesis chapter again? Only go to chapter two this ' (listening paused) did not: a leading 'And' was no greeting for the
address-only near-names (Chris, Christa, Krista). A leading and / so / but / well / oh / now / then / alright counts, with the name's own
comma. A mention ('And Chris is coming') still never wakes her. Kill EAR_BRIDGE_WAKE_LEAD_FILLER=0."""
import pytest

from crissa_bridge.wake import wake_match


@pytest.mark.parametrize("t,res", [
    ("Chris, read me Genesis chapter one.", "read me Genesis chapter one"),
    ("And Chris, can you read that Genesis chapter again? Only go to chapter two this ", "can you read that Genesis chapter again? Only go to chapter two this"),
    ("So, Chris, what time is it?", "what time is it?"),
    ("And hey Krista, read it again", "read it again"),
    ("Okay, Chris, go on", "go on"),
])
def test_chris_wakes_her_with_a_leading_word(t, res):
    m = wake_match(t)
    assert m["hit"] and m["profile"] == "crissa" and m["residual"].strip(" ,.-") == res.strip(" ,.-")


@pytest.mark.parametrize("t", ["And Chris is coming over", "I told Chris about it", "So Chris went home", "Chris is here", "Krista alone"])
def test_a_mention_never_wakes_her(t):
    assert not wake_match(t)["hit"]


def test_the_kill(monkeypatch):
    monkeypatch.setenv("EAR_BRIDGE_WAKE_LEAD_FILLER", "0")
    assert not wake_match("And Chris, can you read that again?")["hit"]
