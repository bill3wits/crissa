"""Setup's echo check: how much of HER OWN voice reaches the ear, measured in the lines Setup says anyway.

Setup speaks scripted lines aloud. For each line it knows the text and the on-air window, so the ear's transcripts in
that window (plus TAIL_S) show what leaked back through the microphone. One line is said with echo cancellation off and
one with it on; the setting with the smaller leak is written to <state home>/echo-check.json
(`chosen_by: "setup-echo-check"`). A person's own setting (the Ears and mouth `aec`, CRISSA_EAR_AEC in the environment)
is never overridden. The ear's own-voice drop (`own_voice`) stays armed either way: this is the first layer, that the second.

LIMIT, said plainly: the transcript leak (`leak`) only counts what the ear's own-voice drop MISSES (the ear skips the house's own
voice before the ASR), so a quiet transcript is not proof of no echo. The acoustic leak is the LEVEL probe (`level_probe`,
`db_above_room`): the room's level on each source just before a line, and the same sources while it plays.

Everything that touches the machine is injected (`say`, `turns`, `apply_mode`), so a test runs it with a stub ear.
Report-only until `CRISSA_SETUP_ECHO_CHECK=1` makes the choice take effect (`apply: True`); kill `CRISSA_SETUP_ECHO_CHECK=0`.
Story: docs/plans/SHIP-VS-LOCAL.md (echo row).
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

TAIL_S = float(os.environ.get("CRISSA_SETUP_ECHO_TAIL_S", "1.5"))
MARGIN = 0.10          # "on" must beat "off" by this much of the line, or the setting stays as it was (no churn on noise)
SCHEMA = "echo_check/v1"
CHOSEN_BY = "setup-echo-check"


def mode() -> str:
    """off (killed) | report (measure and write, change nothing: the default) | apply (the choice takes effect)."""
    v = os.environ.get("CRISSA_SETUP_ECHO_CHECK", "").strip().lower()
    if v in ("0", "off", "false", "no"):
        return "off"
    if v in ("1", "on", "true", "yes", "apply"):
        return "apply"
    return "report"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", str(text or "").lower())


def leak(line: str, transcripts: list[str]) -> float:
    """Share (0..1) of the line's distinct words that reached the ASR. 0 = nothing of her came back."""
    want = set(_words(line))
    if not want:
        return 0.0
    heard = set()
    for t in transcripts:
        heard.update(_words(t))
    return round(len(want & heard) / len(want), 3)


def person_set() -> bool:
    """True when a person chose the aec setting: it is in the environment (captured from settings) and is not 'auto'."""
    return os.environ.get("CRISSA_EAR_AEC", os.environ.get("CRISSA_EAR_AEC", "auto")).strip().lower() in ("on", "off")


def choose(leak_off: float, leak_on: float, current: str = "auto") -> tuple[str, str]:
    """(setting, why). 'on' only when it beats 'off' by MARGIN; otherwise the current setting stands."""
    if leak_off - leak_on >= MARGIN:
        return "on", "echo cancel on leaked %.0f%% of her line, off %.0f%%" % (leak_on * 100, leak_off * 100)
    if leak_on - leak_off >= MARGIN:
        return "off", "echo cancel off leaked %.0f%% of her line, on %.0f%%" % (leak_off * 100, leak_on * 100)
    return current, "no clear difference (off %.0f%%, on %.0f%%): setting stays %s" % (leak_off * 100, leak_on * 100, current)


def measure_line(line: str, say: Callable[[str], tuple[float, float]], turns: Callable[[float], list[dict]],
                 sleep: Callable[[float], None] = time.sleep, probe: "Callable[[float], float | None] | None" = None) -> dict[str, Any]:
    """Say `line`; read the ear's transcripts from the start of its on-air window to its end + TAIL_S. With `probe`
    (seconds -> dB of the source the ear reads): the room just before the line, and the line's level 1.2 s into it, read
    while it plays (the ACOUSTIC leak: `above` = dB the line adds over the room)."""
    room = probe(1.0) if probe else None
    lvl = None
    if probe:
        import threading
        box: dict[str, Any] = {}
        th = threading.Thread(target=lambda: box.update(w=say(line)), daemon=True)
        th.start()
        sleep(1.2)
        lvl = probe(2.0)
        th.join(120.0)
        t0, t1 = box.get("w") or (time.time(), time.time())
    else:
        t0, t1 = say(line)
    sleep(TAIL_S)
    got = [t for t in turns(t0) if not (t.get("ts") and float(t["ts"]) > t1 + TAIL_S + 1.0)]
    texts = [str(t.get("text") or "") for t in got]
    out = {"line": line, "window": [round(t0, 2), round(t1, 2)], "heard": texts, "leak": leak(line, texts)}
    if probe:
        out.update(room_db=room, line_db=lvl, above=None if room is None or lvl is None else round(lvl - room, 1))
    return out


LEVEL_MARGIN_DB = 3.0


def choose_by_level(above_off: "float | None", above_on: "float | None", on_follows_kit_sink: bool,
                    current: str = "auto") -> "tuple[str, str]":
    """The pick by LEVEL (dB above the room in what the ear reads). The sink rule: the 'on' arm only counts when her voice
    plays on the canceller's own sink - with the voice pinned elsewhere the canceller has no reference and is worse than
    off (measured 2026-11-08: +33.9 dB against +19.5 off, and -6.3 on its own sink). None when a level could not be read."""
    if above_off is None or above_on is None:
        return current, "levels could not be read: setting stays %s" % current
    if not on_follows_kit_sink:
        return "off", ("echo cancel cannot help while her voice plays on another sink (on %+.1f dB, off %+.1f dB above the room): "
                       "unpin the voice sink to let it follow the canceller's own" % (above_on, above_off))
    if above_off - above_on >= LEVEL_MARGIN_DB:
        return "on", "echo cancel on leaves her voice %+.1f dB above the room, off %+.1f dB" % (above_on, above_off)
    if above_on - above_off >= LEVEL_MARGIN_DB:
        return "off", "echo cancel off leaves her voice %+.1f dB above the room, on %+.1f dB" % (above_off, above_on)
    return current, "no clear difference (off %+.1f dB, on %+.1f dB): setting stays %s" % (above_off, above_on, current)


def run(lines: tuple[str, str], *, say: Callable, turns: Callable, apply_mode: Callable[[str], Any],
        current: str = "auto", sleep: Callable[[float], None] = time.sleep,
        probe: "Callable[[float], float | None] | None" = None,
        on_follows_kit_sink: "Callable[[], bool] | None" = None) -> dict[str, Any]:
    """Line 0 with aec off, line 1 with aec on; the numbers and the pick. `apply_mode` restores `current` at the end.
    With `probe` the pick is by LEVEL (choose_by_level, the sink rule via `on_follows_kit_sink`); else by transcript."""
    m = mode()
    if m == "off":
        return {"schema": SCHEMA, "skipped": "switched off (CRISSA_SETUP_ECHO_CHECK=0)"}
    if person_set():
        return {"schema": SCHEMA, "skipped": "the person set the echo-cancel setting; it is never overridden"}
    out: dict[str, Any] = {"schema": SCHEMA, "at": time.time(), "tail_s": TAIL_S}
    follows = False
    try:
        apply_mode("off")
        a = measure_line(lines[0], say, turns, sleep, probe)
        apply_mode("on")
        follows = bool(on_follows_kit_sink()) if on_follows_kit_sink else False
        b = measure_line(lines[1], say, turns, sleep, probe)
    finally:
        apply_mode(current)
    if probe:
        pick, why = choose_by_level(a.get("above"), b.get("above"), follows, current)
        out.update(by="level", above_off=a.get("above"), above_on=b.get("above"), on_follows_kit_sink=follows)
    else:
        pick, why = choose(a["leak"], b["leak"], current)
        out.update(by="transcript")
    out.update(off=a, on=b, leak_off=a["leak"], leak_on=b["leak"], chosen=pick, why=why, chosen_by=CHOSEN_BY,
               applied=(m == "apply" and pick != current))
    return out


def card_line(res: dict[str, Any]) -> str:
    """One plain line for Setup's machine card."""
    if not res or res.get("skipped"):
        return ""
    if res.get("by") == "level":
        return "Echo check: %s." % res["why"]
    return "Echo check: her voice reached the microphone %.0f%% with cancel off and %.0f%% with it on; %s." % (
        res["leak_off"] * 100, res["leak_on"] * 100, res["why"])


def confirm_enrol(words_ok: bool, sim: float | None, floor: float, res: dict[str, Any]) -> dict[str, Any]:
    """After the person speaks at enrol: his words and voice must still pass with the chosen setting, or fall back."""
    ok = bool(words_ok) and (sim is None or float(sim) >= float(floor))
    if ok:
        return {"ok": True, "keep": res.get("chosen")}
    return {"ok": False, "keep": "auto", "why": "his words/voice did not pass with echo cancel %s (words ok %s, sim %s, floor %s): "
            "back to auto" % (res.get("chosen"), words_ok, sim, floor)}


def write(res: dict[str, Any], home: Path) -> Path:
    p = Path(home) / "echo-check.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


# ── the passive observer: the lines Setup really says ─────────────────────────────────────────────────────────────────
# `say()` notes where the ear's turn list stood when a line began; `_wait_said()` closes it once the line is off the air.
# `observe()` then scores each line against the turns that arrived in between (+ TAIL_S) under the CURRENT setting.
# Report-only: it writes <home>/echo-check.json {"observed": [...]} and changes nothing.
_LINES: list[dict[str, Any]] = []


def note_start(line: str, count: Callable[[], int]) -> None:
    if mode() == "off":
        return
    try:
        _LINES.append({"line": str(line), "n0": int(count()), "n1": None})
    except Exception:  # noqa: BLE001  an ear that does not answer never holds a line
        pass


def note_end(line: str, count: Callable[[], int], sleep: Callable[[float], None] = time.sleep) -> None:
    for rec in reversed(_LINES):
        if rec["line"] == str(line) and rec["n1"] is None:
            sleep(TAIL_S)
            try:
                rec["n1"] = int(count())
            except Exception:  # noqa: BLE001
                rec["n1"] = rec["n0"]
            return


def observe(turns_all: Callable[[], list[dict]], aec_state: str = "auto") -> dict[str, Any]:
    turns = turns_all()
    rows = []
    for rec in _LINES:
        if rec["n1"] is None:
            continue
        texts = [str(t.get("text") or "") for t in turns[rec["n0"]:rec["n1"]]]
        rows.append({"line": rec["line"], "heard": texts, "leak": leak(rec["line"], texts)})
    n = len(rows)
    return {"schema": SCHEMA, "observed": rows, "aec": aec_state, "lines": n,
            "mean_leak": round(sum(r["leak"] for r in rows) / n, 3) if n else None, "applied": False}


def reset() -> None:
    _LINES.clear()


# ── the level probe: the acoustic leak, not what the ASR happened to transcribe ─────────────────────────────────────────
def _rms_default(source: str, seconds: float):
    """The level of `seconds` of one source through the ear's own reader (parec); None when it cannot be read."""
    try:
        from crissa_ear import aec as _aec
        return _aec._rms_db(source, seconds)
    except Exception:  # noqa: BLE001
        return None


def level_probe(sources: dict[str, str], seconds: float, rms: Callable[[str, float], "float | None"] | None = None) -> dict[str, "float | None"]:
    """The level (dB) of each named source over the same `seconds`, read at the same time (a thread each)."""
    import threading
    fn = rms or _rms_default
    out: dict[str, "float | None"] = {}

    def one(name: str, src: str) -> None:
        out[name] = fn(src, seconds)
    ths = [threading.Thread(target=one, args=(n, s), daemon=True) for n, s in sources.items()]
    for th in ths:
        th.start()
    for th in ths:
        th.join(seconds + 5.0)
    return {n: out.get(n) for n in sources}


def db_above_room(room: dict, line: dict) -> dict[str, "float | None"]:
    """dB the line adds over the room measured just before it, per source (None where either read failed)."""
    return {n: (None if room.get(n) is None or line.get(n) is None else round(line[n] - room[n], 1)) for n in line}
