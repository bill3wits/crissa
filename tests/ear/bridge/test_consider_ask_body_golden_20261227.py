"""S83 mend F6 (12-27): the request body of the bridge's real turn reading, built for a local brain, is the base literal key for key and
in order, at both values of the two new switches. Nothing reaches a server."""
from __future__ import annotations

import pytest

from crissa_bridge import consider
from crissa_bridge import ear_bridge as B

LOCAL = "http://127.0.0.1:1/v1/chat/completions"


@pytest.mark.parametrize("rows", ["0", "1"])
@pytest.mark.parametrize("bridge", ["0", "1"])
def test_the_consider_ask_body_for_a_local_brain_is_the_base_literal(monkeypatch, rows, bridge):
    monkeypatch.setenv("CRISSA_BRAIN_ROWS_EXTRA", rows)
    monkeypatch.setenv("CRISSA_BRAIN_TEST_AS_BRIDGE", bridge)
    monkeypatch.setattr(B, "_gateway", lambda p="crissa": {"url": LOCAL, "key": "", "model": "ops", "profile": p})
    seen = []
    monkeypatch.setattr(B.reasoning_first, "side_ask", lambda post, payload, *a, **k: seen.append(payload) or "{}")
    msgs = consider.messages("keep reading Genesis, please", "Hey.")
    B._consider_ask(msgs)
    want = {"model": "ops", "messages": msgs, "max_tokens": consider.MAX_TOKENS, "temperature": 0.0,
            "chat_template_kwargs": {"enable_thinking": False}}
    B.shape_payload(want, LOCAL)
    assert len(seen) == 1 and list(seen[0].items()) == list(want.items())
