"""The lead-in is not said twice: when her answer after the tools was empty the intro line stands in as the reply, so
reply == clause; EAR_BRIDGE_LEAD_IN_REST must then add nothing (demo cases run5, 4 doubled lines)."""
import pytest

from crissa_bridge import rehearsal_fixes as rf

CASES = [
    "Pulling up that sample lease for you now.",
    "Pulling up that sample lease for you.",
    "Pulling up the sample lease from your files now.",
    "Pulling up that sample lease for you.",
]


@pytest.mark.parametrize("line", CASES)
def test_reply_equal_to_the_lead_in_adds_nothing(monkeypatch, line):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    assert rf.rest_after_lead_in(line, line, line, "") == ""
    assert rf.rest_after_lead_in(line.rstrip("."), line, line, "") == ""      # punctuation-blind


def test_a_real_answer_after_the_lead_in_is_still_spoken(monkeypatch):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    a = "The rent is 2,400 dollars a month."
    assert rf.rest_after_lead_in(a, CASES[0], CASES[0], "") == a


# her model's OWN opening clause ("I'm looking for ...") followed by a different final answer (demo run9): the answer is
# spoken; a reworded copy of the same sentence (todo) is still not said again.
OWN = [
    ("I'm looking for the sample lease in your files.",
     "The sample lease is for 14 Harbor Street, Suite 2, at $2,400 a month for three years starting March 1, 2027."),
    ("I'm pulling up the sample lease now.",
     "The sample lease is for 14 Harbor Street, Suite 2, between Harbor Street Holdings as landlord and Lantern Books as tenant."),
]


@pytest.mark.parametrize("clause,reply", OWN)
def test_a_different_answer_after_her_own_clause_is_spoken(monkeypatch, clause, reply):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    monkeypatch.setenv(rf.OWN_CLAUSE_ENV, "1")
    assert rf.rest_after_lead_in(reply, clause, "", "") == reply


def test_a_reworded_copy_of_her_own_clause_is_not_said_again(monkeypatch):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    monkeypatch.setenv(rf.OWN_CLAUSE_ENV, "1")
    c = 'Got it — added "Call the landlord about the roof" to your to-do list.'
    r = "Got it, added Call the landlord about the roof to your to-do list."
    assert rf.rest_after_lead_in(r, c, "", "") == ""


@pytest.mark.parametrize("clause,reply", OWN)
def test_own_clause_switch_off_is_the_round_3_behaviour(monkeypatch, clause, reply):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    monkeypatch.delenv(rf.OWN_CLAUSE_ENV, raising=False)
    assert rf.rest_after_lead_in(reply, clause, "", "") == ""
    monkeypatch.setenv(rf.OWN_CLAUSE_ENV, "0")
    assert rf.rest_after_lead_in(reply, clause, "", "") == ""


RESTATED = [
    ('Got it — added "Call the landlord about the roof" to your to-do list.', "Got it, added Call the landlord about the roof to your to-do list."),
    ('Got it, I\'ve added "Call the landlord about the roof" to your to-do list.', "Got it, I've added Call the landlord about the roof to your to-do list."),
]


@pytest.mark.parametrize("clause,reply", RESTATED)
def test_a_restatement_is_refused_with_the_switch_on(monkeypatch, clause, reply):
    monkeypatch.setenv(rf.LEAD_IN_ENV, "1")
    monkeypatch.setenv(rf.OWN_CLAUSE_ENV, "1")
    assert rf.rest_after_lead_in(reply, clause, "", "") == ""
