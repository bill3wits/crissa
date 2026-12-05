"""Demo mode v2: only his recorded voice asking her for things (build 25, 2026-12-04).

HIS WORDS 12-04: "Let's make that demo just my voice asking for these actions. This format confuses her. She doesn't
know she is in a demo. Sounds like narrator is talking to a third party so confuses her. She needs to just be treated
like I am asking these things."

So the lap has no announcer, no narration, no glass notes, no scripted read beats and no cue / still / synth beats.
Each beat is one recording of HIS voice, delivered to the ear's own speech-to-text route (the route his live speech
takes: the turn carries his voice print, so Secure / User mode sees him), then the lap waits for her whole reply. She
answers with her real brain and tools. Grading is silent, from the ear log: nothing is said about it and nothing is
put on the glass (a page she shows is her own and closes as usual).

Beats live in config/crissa-demo-his-voice.json (the owner edits it). A recording is
<lines dir>/his-voice/<beat id>.wav unless the beat names a path. A beat with no recording is skipped with a plain log
line; `scripts/xspaces-live.py --recordings` lists what is missing and where each file goes. Nothing here records.

Switch: CRISSA_DEMO_HIS_VOICE (CRISSA_DEMO_HIS_VOICE in a kit), default ON when the demo itself is on; 0 = the old lap.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import demo_lines
import xspaces_live as live

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "crissa-demo-his-voice.json"
_OFF = ("0", "off", "false", "no")


def on(env: dict | None = None) -> bool:
    e = os.environ if env is None else env
    for name in ("CRISSA_DEMO_HIS_VOICE", "CRISSA_DEMO_HIS_VOICE"):
        if str(e.get(name, "")).strip().lower() in _OFF:
            return False
    return True


def settings(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG).read_text(encoding="utf-8"))


def recordings_dir() -> Path:
    """His recordings stay on his machine: his state folder, never the kit, a worktree or a fixture."""
    return demo_lines.lines_dir() / "his-voice"


def search_dirs() -> list[Path]:
    """Where a recording is looked for: the state folder first, then ~/Desktop/crissa-demo/his-voice."""
    return [recordings_dir(), Path("~/Desktop/crissa-demo/his-voice").expanduser()]


def recording_path(beat: dict) -> Path:
    raw = str(beat.get("recording") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_absolute():
            return p
        name = p
    else:
        name = Path(f"{beat['id']}.wav")
    for d in search_dirs():
        if (d / name).is_file():
            return d / name
    return recordings_dir() / name


def load_recording(beat: dict) -> tuple[bytes, int] | None:
    return demo_lines.read_wav(recording_path(beat))


def missing(cfg: dict | None = None) -> list[dict]:
    """Beats whose recording is not there yet: [{id, ask, path}]."""
    cfg = cfg or settings()
    return [{"id": b["id"], "ask": b.get("ask", ""), "path": str(recording_path(b))}
            for b in cfg.get("beats") or [] if load_recording(b) is None]


class EarLogTail:
    """New rows of the ear's own log since the last poll (heard, dispatch, display_tool, own_tool, reply ...)."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.pos = self.path.stat().st_size if self.path.is_file() else 0

    def poll(self) -> list[dict]:
        if not self.path.is_file():
            return []
        with self.path.open(encoding="utf-8", errors="replace") as fh:
            fh.seek(self.pos)
            data = fh.read()
            self.pos = fh.tell()
        rows = []
        for line in data.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows


class Room:
    """What the lap may touch. Tests pass fakes. There is deliberately no say / play / show_note / cue here."""

    def __init__(self, **kw):
        self.open_session = kw.get("open_session") or (lambda: None)
        self.close_session = kw.get("close_session") or (lambda: None)
        self.post = kw.get("post") or (lambda pcm, rate: None)          # the ear's speech-to-text route
        self.idle = kw.get("idle") or (lambda: "")                      # '' = nothing on air and no turn running
        self.poll = kw.get("poll") or (lambda: [])                      # new ear-log rows
        self.killed = kw.get("killed") or (lambda: False)
        self.load = kw.get("load") or load_recording
        self.sleep = kw.get("sleep") or time.sleep
        self.now = kw.get("now") or time.time
        self.log = kw.get("log") or (lambda *a: None)


def _wait_idle(room: Room, limit: float) -> str:
    waited = 0.0
    why = room.idle()
    while why and waited < limit:
        room.sleep(0.5)
        waited += 0.5
        why = room.idle()
    return why


def _wait_reply(room: Room, limit: float) -> tuple[str, int, list[dict]]:
    """Rows until her reply row lands (or the limit). Returns (reply text, ms from now, every row seen)."""
    t0 = room.now()
    seen: list[dict] = []
    while True:
        rows = room.poll()
        seen += rows
        for r in rows:
            if r.get("event") == "reply" and r.get("reply"):
                return str(r["reply"]), int((room.now() - t0) * 1000), seen
        if room.now() - t0 >= limit:
            return "", int((room.now() - t0) * 1000), seen
        room.sleep(0.25)


def grade(expect: dict, rows: list[dict], reply: str) -> dict:
    """Silent checks on what the ear log shows. Never spoken, never put on the glass."""
    names = [str(r.get("name") or "") for r in rows if r.get("event") in ("display_tool", "own_tool")]
    events = [str(r.get("event") or "") for r in rows]
    checks: dict[str, bool] = {}
    if expect.get("display"):
        checks["display_called"] = "display_tool" in events
    if expect.get("read_shown"):
        shown = events.index("display_tool") if "display_tool" in events else -1
        read = next((i for i, e in enumerate(events) if e in ("read_from_shown", "shown_read_asked")), -1)
        checks["shown_before_read"] = shown >= 0 and read > shown
    for t in expect.get("tools") or []:
        checks[f"tool_{t}"] = t in names
    if expect.get("tools_any"):
        checks["tool_any"] = any(t in names for t in expect["tools_any"])
    for ev in expect.get("events") or []:
        checks[f"event_{ev}"] = ev in events
    checks["answered"] = bool(reply)
    return {"checks": checks, "ok": all(checks.values()), "tools": names}


def run_lap(cfg: dict | None = None, room: Room | None = None, *, out_dir: Path | None = None,
            only: list[str] | None = None) -> dict:
    cfg = cfg or settings()
    room = room or Room()
    day = time.strftime("%Y-%m-%d")
    stamp = time.strftime("%H%M%S")
    d = Path(out_dir or live.OUT_DIR) / day
    d.mkdir(parents=True, exist_ok=True)
    ledger = d / f"his-voice-{stamp}.jsonl"
    default_limit = float(cfg.get("reply_limit_s", 90))
    idle_limit = float(cfg.get("idle_wait_s", 120))
    rows_out: list[dict] = []
    stop = "complete"

    def write(row: dict) -> None:
        rows_out.append(row)
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")

    try:
        for beat in cfg.get("beats") or []:
            if only and beat.get("id") not in only:
                continue
            if room.killed():            # the kill file stops the lap at a beat boundary, never mid-reply
                stop = "kill file"
                room.log("kill file: stopping at a beat boundary")
                break
            got = room.load(beat)
            if got is None:
                room.log(f"{beat['id']}: skipped, no recording at {recording_path(beat)}")
                write({"beat": beat["id"], "skipped": "no recording", "ok": False, "path": str(recording_path(beat))})
                continue
            pcm, rate = got
            why = _wait_idle(room, idle_limit)
            if why:
                room.log(f"{beat['id']}: not asked, she was not idle ({why})")
                write({"beat": beat["id"], "skipped": "not idle", "ok": False, "why": why})
                continue
            room.poll()                   # rows before this ask belong to nobody
            try:
                room.open_session()
                room.post(pcm, rate)
            except Exception as exc:  # noqa: BLE001 - the post is the turn; a failure is the grade
                write({"beat": beat["id"], "ok": False, "why": f"ear post: {type(exc).__name__}"})
                continue
            limit = float(beat.get("limit_s") or default_limit)
            reply, ms, rows = _wait_reply(room, limit)
            if not reply:
                room.log(f"{beat['id']}: no reply within {limit:.0f} s (not retried)")
            g = grade(beat.get("expect") or {}, rows, reply)
            write({"beat": beat["id"], "ask": beat.get("ask", ""), "ms": ms, "spoken": reply[:240], **g})
            # her whole reply must finish before the next ask: the idle gate at the top of the next beat
            room.sleep(float(cfg.get("gap_s", 1.0)))
    finally:
        try:
            room.close_session()
        except Exception:  # noqa: BLE001
            pass
    return {"stop": stop, "ledger": str(ledger), "rows": rows_out, "stamp": stamp}


def _tokens(text: str) -> list[str]:
    import re
    return re.findall(r"[a-z0-9']+", text.lower())


def check_take(beat: dict, transcribe, *, sim_min: float = 0.5, min_overlap: float = 0.7) -> dict:
    """THE MEASURED CHECK for one take, run BEFORE he is asked to listen to a lap. It does not make a turn: `transcribe`
    is the STT's offline file route (POST <stt>/v1/file {"path"} -> text, person_id, stamp), so nothing reaches her
    ear and nothing is played. Per take it reports what the ear would have heard (text and its word overlap with the
    beat's ask) and whether voice ID passed (a person_id, and the stamp's voice similarity when the STT gives one).
    Returns {beat, path, heard, overlap, person_id, voice_sim, voice_id_ok, text_ok, ok, why}."""
    path = recording_path(beat)
    if load_recording(beat) is None:
        return {"beat": beat["id"], "path": str(path), "ok": False, "why": "no recording"}
    try:
        got = transcribe(str(path)) or {}
    except Exception as exc:  # noqa: BLE001
        return {"beat": beat["id"], "path": str(path), "ok": False, "why": f"stt: {type(exc).__name__}"}
    heard = str(got.get("text") or "").strip()
    want = _tokens(str(beat.get("ask") or ""))
    have = set(_tokens(heard))
    overlap = (sum(1 for w in want if w in have) / len(want)) if want else 0.0
    stamp = got.get("stamp") if isinstance(got.get("stamp"), dict) else {}
    sim = stamp.get("voice_emb_sim", stamp.get("self_sim"))
    pid = got.get("person_id")
    id_ok = bool(pid) and (sim is None or float(sim) >= sim_min)
    text_ok = overlap >= min_overlap
    why = "" if (id_ok and text_ok) else ("voice ID did not pass" if not id_ok else "the ear heard other words")
    return {"beat": beat["id"], "path": str(path), "heard": heard, "overlap": round(overlap, 2), "person_id": pid,
            "voice_sim": sim, "voice_id_ok": id_ok, "text_ok": text_ok, "ok": id_ok and text_ok, "why": why}
