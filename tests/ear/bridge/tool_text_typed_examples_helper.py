"""Report-only helper (b30 12-18 talkfix): lists every typed example value left in a tool text the brain is sent.
Run: python3 tests/ear/bridge/tool_text_typed_examples_helper.py  (prints file-or-module: tool.path: text)."""
from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "modules" / "ear"), str(ROOT / "lib")]

EXAMPLE = re.compile(r"(\be\.g\.|\bfor example\b|\bsuch as\b|\blike ['\"])[^)]*", re.I)
VALUE = re.compile(r"\d|['\"]|\.(?:pdf|xlsx|docx|odp|txt|csv)\b", re.I)


def _walk(node, path=""):
    if isinstance(node, dict):
        d = node.get("description")
        if isinstance(d, str):
            yield path, d
        for k, v in node.items():
            yield from _walk(v, path + "." + str(k) if path else str(k))
    elif isinstance(node, (list, tuple)):
        for i, v in enumerate(node):
            yield from _walk(v, "%s[%d]" % (path, i))


def _schemas():
    pkg = ROOT / "modules" / "ear" / "crissa_bridge"
    for f in sorted(pkg.glob("*.py")):
        try:
            m = importlib.import_module("crissa_bridge." + f.stem)
        except (Exception, SystemExit):                                   # noqa: BLE001
            continue
        for k, v in vars(m).items():
            seq = v if isinstance(v, (list, tuple)) else [v]
            for s in seq:
                if isinstance(s, dict) and isinstance(s.get("function"), dict) and s["function"].get("name"):
                    yield f.name + ":" + k, s["function"]["name"], s
    for f in sorted((ROOT / "modules" / "tools").glob("*/tool.json")):
        try:
            yield str(f.relative_to(ROOT)), f.parent.name, json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                   # noqa: BLE001
            pass


def typed_examples() -> list[tuple[str, str, str]]:
    out, seen = [], set()
    for src, name, schema in _schemas():
        for path, text in _walk(schema):
            m = EXAMPLE.search(text)
            if m and VALUE.search(m.group(0)) and (name, path, text) not in seen:
                seen.add((name, path, text))
                out.append((src, "%s.%s" % (name, path), text))
    return out


def test_report_only_list_of_typed_examples(capsys):
    rows = typed_examples()
    with capsys.disabled():
        for r in rows:
            print("TYPED-EXAMPLE %s | %s | %s" % r)
    assert isinstance(rows, list)


if __name__ == "__main__":
    for r in typed_examples():
        print("%s | %s | %s" % r)
