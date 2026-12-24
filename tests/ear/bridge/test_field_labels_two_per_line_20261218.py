"""Acceptance (12-18): a template title line holding TWO placeholders ('Property: {{property_name}} | Address: {{property_address}}')
gave BOTH fields the label 'Property Address' (the line with the placeholders cut out); the helpers were then asked for 'Property
Address' twice and never for the property's name, which the memo filled 'Not stated' (2 of 2 IC memo runs). A line with several
placeholders labels none of them while a line of their own exists; with no other line, the words just before each placeholder."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib", ROOT / "tests" / "ear" / "bridge"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from test_job_chain_20261216 import jc  # noqa: E402,F401
from crissa_bridge import job_chain  # noqa: E402


def test_a_title_line_with_two_placeholders_does_not_label_the_table_rows(jc):
    (jc / "documents" / "ic-template.md").write_text(
        "Property: {{property_name}} | Address: {{property_address}}\n| Property Name | {{property_name}} |\n| Address | {{property_address}} |\n")
    assert job_chain.field_labels("ic-template.md") == {"property_name": "Property Name", "property_address": "Address"}


def test_with_only_the_title_line_each_field_takes_the_words_before_it(jc):
    (jc / "documents" / "title-template.md").write_text("Property: {{property_name}} | Address: {{property_address}}\n")
    assert job_chain.field_labels("title-template.md") == {"property_name": "Property", "property_address": "Address"}
