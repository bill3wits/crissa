"""b31 S78 (rides on CRISSA_FIX_ROWS_FIX_LINE, 0 | 1, ships 0): the fix lines of the hold kinds that told the brain which answer to give, reworded as FACTS.

The checker's own fix line of these holds (a period-join gap, a limit sum against a verdict, a struck clause, a standard met by a figure, a change
cell, a date) says what to set or write, in the words of a typed field or a tool. The row-fix ask shows another line instead (fix_line_shown): the
fact the kit found (figures, clause, document), and what would prove the row. It never says which answer to keep or give, never names a tool, a
switch or a typed field, and asks ('say whether ...') where the answer is the brain's. Every line is composed from data the hold already has; the
writers pass it in. The old line stays as it was (the status sentence and the whole-list ask read it)."""
from __future__ import annotations


def period_verdict(field, led, sched, col, n, total, first, last, net) -> str:
    return ("%s: the row's verdict reads that the standard is met, and comparing %s with %s period by period in the column %s finds %s of %s periods "
            "that differ (%s to %s), a net difference of %s; say whether the verdict stands in the light of those periods, and give the figures in "
            "the two documents it rests on" % (field, led, sched, col, n, total, first, last, net))


def period_check_missing(field, led, sched, col, n, total, net) -> str:
    return ("%s: comparing %s with %s period by period in the column %s finds %s of %s periods that differ, a net difference of %s, and nothing in "
            "the row shows that comparison; say whether the row accounts for those periods, and give the figures in the two documents that show it"
            % (field, led, sched, col, n, total, net))


def period_count(field, led, sched, got, n, labels) -> str:
    return ("%s: the row counts %s periods that differ; comparing %s with %s period by period finds %s (%s); say which periods the row counts, and "
            "give the figures in the two documents that show them" % (field, got, led, sched, n, ", ".join(str(x) for x in labels)))


def period_figure(field, led, sched, got, net) -> str:
    return ("%s: the row gives a net difference of %s; comparing %s with %s period by period finds %s; say how the row's figure follows from the "
            "two documents' figures, period by period" % (field, got, led, sched, net))


def period_wrong_count(field, wrong, total, led, sched, n, first, last, net, per) -> str:
    return ("%s: the row reports %s, which is %s for each of all %s periods; comparing %s with %s period by period finds that only %s periods "
            "(%s to %s) differ, a net difference of %s; say which periods the row's figure covers, and give the figures in the two documents it rests "
            "on" % (field, wrong, per, total, led, sched, n, first, last, net))


def period_missing(field, led, sched, col, n, first, last, net) -> str:
    return ("%s: comparing %s with %s period by period in the column %s finds %s periods (%s to %s) that differ, a net difference of %s, and no "
            "figure of the row equals that difference; say whether the row accounts for those periods, and give the figures in the two documents it "
            "rests on" % (field, led, sched, col, n, first, last, net))


def limit_verdict(field, outside, value, value_unit, kind, limit, limit_unit) -> str:
    head = "%s: the row's own limit sum puts %s %s against a limit of %s %s %s and finds it " % (
        field, value, value_unit, str(kind).replace("_", " "), limit, limit_unit)
    if outside:
        return (head + "outside the limit, while the row's verdict reads that the standard is met; say whether the verdict stands, and give, "
                "between double quotation marks, the words of the standard and of the clause that decide it, letter for letter")
    return (head + "inside the limit, while the row's verdict reads that the standard is not met and no other unmet requirement is recorded for "
            "the row; say whether the verdict stands, and give, between double quotation marks, the words that decide it, letter for letter, from "
            "the clause or from the other requirement that is unmet")


def struck_meets(field, clause, file) -> str:
    return ("%s: the row's verdict reads that the standard is met, and clause %s of %s was deleted in full by a tracked change, with no accepted "
            "text left in its place; say whether the verdict rests on text that is in force, and give, between double quotation marks, the words "
            "it rests on, letter for letter" % (field, clause, file))


def struck_change(field, clause, file) -> str:
    return ("%s: the row's change cell reports no change, and clause %s of %s was deleted in full by a tracked change; say whether that deletion "
            "is the change this cell is to report, and give it as the file lists it" % (field, clause, file))


def limit_contradicted(field, figures, kinds) -> str:
    ks = " and ".join(str(k).replace("_", " ") for k in (kinds or []))
    return ("%s: two sums of the same figures (%s%s) say opposite things about which way this row's standard runs; what settles it is the "
            "standard's own words on the direction of its limit, which a person reads and rules on" % (field, figures, ("; " + ks) if ks else ""))


def standard_met(field, stated, figure, file, place, other) -> str:
    return ("%s: the row states %s, worked out from the row's own figure %s, and a document (%s, %s) states that same figure %s itself%s; name the "
            "clause of the contract that states its figure and give, between double quotation marks, its words letter for letter, then say how %s "
            "follows from them" % (field, stated, figure, file, place, figure, ("; the other figure, %s" % other) if other else "", stated))


def change_says_none(cell, at, kind, text) -> str:
    return ("%s: the cell says Not stated, and the file's list of changes holds, at %s, this change: %s \"%s\"; say whether that change belongs to "
            "this row's clause, and what the cell then says of it, in the file's own words" % (cell, at, kind, text))


def change_not_traced(cell, why) -> str:
    return ("%s: the cell does not trace to the file's list of changes: %s; a change cell is proved by a change that the file's list of changes "
            "holds, in the file's words; say which listed change the cell rests on, or whether the list holds none for this row's clause" % (cell, why))


def date_count(field, words) -> str:
    return ("%s: the row says %s; no document read states that count, and none of the dates worked out in this job gives it; what proves it is the "
            "words of a document that state it, or the two dates it is counted between, each with the document it comes from; say which"
            % (field, words))


def date_day(field, shown) -> str:
    return ("%s: the row says %s; no document read states that date, and none of the dates worked out in this job gives it; what proves it is the "
            "words of a document that state it, or the date it is counted from and the period counted, each with the document it comes from; "
            "say which" % (field, shown))
