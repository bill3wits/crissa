#!/usr/bin/env python3
"""HER STORED LINES (builder S for foreman ff, 2026-11-29; share DESIGN-20261129-stored-lines.md). His words, after he passed
the stall films: "Can the out of compute give notice to get one last 'hang on for me' in there before stall clip?" and "just
'okay thanks' from her". A short line drawn LIVE costs the card a cold first chunk and two tail chunks (about 3.6 s) at the
very moment the card is short, so these lines are drawn ONCE ahead, while the drawing service is idle, and kept:

    <CRISSA_HOME>/flashhead/stored-lines/<library>/<id>/   line.wav, sheet.json, pics/0000.jpg ..., manifest.json

The manifest holds the sha256 of the library's flashhead.json, its ro000 still (the plate, listen-loop frame 0), her voice
setting (agent.json "tts"), the service config and the pictures: any change makes the line INVALID and `make` draws it
again when idle. house-speak plays them (HOUSE_SPEAK_STORED_NOTICE=1) around a stall; the player's slot shows their
pictures from disk with no call to the service.

HOW A LINE IS MADE: her voice by house-speak in render-only mode (HOUSE_SPEAK_RENDER_ONLY=1, HOUSE_SPEAK_BUFFER=1, --out),
its mouth sheet caught by a listener this tool opens on a free loopback port (nothing reaches her glass); then the running
service draws it as a scheduled line named stored:<library>/<id>, from the anchor ro000 with the plate's loop clock at
frame 0, marked "stored" so ANY real line takes the card from it at once (the tool then leaves it for later). Only while
the service is idle: nothing of hers in hand or queued and no chunk drawn for IDLE_S. Never during a conversation.

usage: flashhead-stored-lines.py make [--group notice|back|wake] | list | check     (--home DIR, default CRISSA_HOME)
Lines: config <home>/flashhead/stored-lines.json {"notice": [...], "back": [...], "wake": [...]} else DEFAULT_LINES.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_LINES = {
    "notice": ["Hang on for me."],
    "back": ["Okay, thanks."],
    "wake": ["Hey.", "Hi.", "What's up?", "Yes?", "Hey, what can I do for you?"],
}
GROUPS = ("notice", "back", "wake")
PREFIX = "stored:"
START_ANCHOR = "ro000"
IDLE_S = 5.0                 # no chunk drawn for this long, nothing in hand: the service is idle
DRAW_TIMEOUT_S = 60.0
CHUNK_S = 28 / 25.0
ROW_SAMPLES = 24000


def say(event: str, **kv) -> None:
    print(json.dumps({"t": round(time.time(), 3), "tool": "stored-lines", "event": event, **kv}), flush=True)


# ---- where things are ---------------------------------------------------------------------------------------------------

def home_dir() -> Path:
    if os.environ.get("CRISSA_HOME"):
        return Path(os.environ["CRISSA_HOME"]).expanduser()
    lib = HERE.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import crissa_home  # noqa: PLC0415
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def service_cfg(home: Path) -> dict:
    return _read_json(Path(home) / "flashhead" / "service.json")


def library_of(home: Path) -> Path | None:
    lib = str(service_cfg(home).get("library") or "")
    return Path(lib) if lib else None


def service_url(home: Path, env=None) -> str:
    """This kit's drawing service, found the way the kit's own launcher and house-speak find it (builder S 11-29, the
    pre-check of candidate B: the tool read service.json's port, 8392, and asked HIS live Wall's service on a kit that runs
    with a port offset): HOUSE_FLASHHEAD_URL, else the shared port table (CRISSA_PORT_FLASHHEAD, else 8392 +
    CRISSA_PORT_OFFSET), else service.json's own host and port."""
    return service_address(home, env)[0]


def service_address(home: Path, env=None) -> tuple[str, str]:
    """(url, where it came from)."""
    e = os.environ if env is None else env
    v = str(e.get("HOUSE_FLASHHEAD_URL") or "").strip()
    if v:
        return v.rstrip("/"), "HOUSE_FLASHHEAD_URL"
    lib = HERE.parent / "lib"
    if str(lib) not in sys.path:
        sys.path.insert(0, str(lib))
    try:
        import crissa_ports  # noqa: PLC0415
        return crissa_ports.url("flashhead", e), "the port table (offset %d)" % crissa_ports.offset(e)
    except Exception:  # noqa: BLE001 - no table beside this script: the config's own port
        pass
    cfg = service_cfg(home)
    host, port = str(cfg.get("host") or "localhost"), cfg.get("port")
    return ("http://%s:%s" % (host, port), "service.json") if port else ("", "nowhere")


def own_service(health: dict, library) -> tuple[bool, str]:
    """Is the service that answered THIS kit's (it names the library this kit's service.json names)?"""
    if not isinstance(health, dict):
        return False, "no answer"
    got = health.get("library")
    if got is None:
        return False, ("this is not my kit's service: it does not say which library it draws (an older kit's service, "
                       "or another kit's)")
    try:
        same = Path(str(got)).resolve() == Path(str(library)).resolve()
    except OSError:
        same = str(got) == str(library)
    if not same:
        return False, "this is not my kit's service: it draws %s, my kit's library is %s" % (got, library)
    return True, "my kit's service"


def lines_config(home: Path, env=None) -> dict:
    d = _read_json(Path(home) / "flashhead" / "stored-lines.json")
    e = os.environ if env is None else env
    out = {}
    for g in GROUPS:
        v = d.get(g)
        if isinstance(v, list) and v:
            items = [str(x).strip() for x in v if str(x).strip()]
        elif g == "wake":
            raw = str(e.get("EAR_BRIDGE_WAKE_SHORT_LINES", "") or "").strip()
            if raw and raw.lower() != "default":
                items = list(dict.fromkeys(x.strip() for x in raw.split("|") if x.strip()))
            else:
                items = list(DEFAULT_LINES[g])
        else:
            items = list(DEFAULT_LINES[g])
        out[g] = items or list(DEFAULT_LINES[g])
    return out


def line_id(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:32] or "line"
    return "%s-%s" % (slug, hashlib.sha256(text.encode("utf-8")).hexdigest()[:8])


def root(home: Path) -> Path:
    return Path(home) / "flashhead" / "stored-lines"


def line_dir(home: Path, library: Path, text: str) -> Path:
    return root(home) / Path(library).name / line_id(text)


def stored_name(library: Path, text: str) -> str:
    return "%s%s/%s" % (PREFIX, Path(library).name, line_id(text))


def dir_of_name(home: Path, name: str) -> Path | None:
    """stored:<library>/<id> -> its folder (None for any other name)."""
    if not str(name).startswith(PREFIX):
        return None
    rest = str(name)[len(PREFIX):]
    if rest.count("/") != 1 or ".." in rest:
        return None
    return root(home) / rest


# ---- what makes a stored line valid -------------------------------------------------------------------------------------

def _sha_file(p) -> str:
    try:
        return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def _sha_obj(o) -> str:
    return hashlib.sha256(json.dumps(o, sort_keys=True).encode("utf-8")).hexdigest()


def start_still(library: Path) -> Path | None:
    an = (_read_json(Path(library) / "flashhead.json").get("anchors") or {})
    v = an.get(START_ANCHOR) if isinstance(an, dict) else None
    return (Path(library) / str(v)) if v else None


def plate_clock(library: Path) -> dict | None:
    """The plate the anchors are frames of (flashhead.json loop_anchors.loop), frame 0 (at is filled in by the caller)."""
    la = _read_json(Path(library) / "flashhead.json").get("loop_anchors") or {}
    if not isinstance(la, dict) or not la.get("loop"):
        return None
    try:
        frames = int(la.get("frames") or 240)
    except (TypeError, ValueError):
        frames = 240
    return {"key": str(la["loop"]), "frame": 0, "fps": 24.0, "frames": frames}


def fingerprint(home: Path, library: Path) -> dict:
    still = start_still(library)
    svc = dict(service_cfg(home))
    svc.pop("config_file", None)
    return {"library": _sha_file(Path(library) / "flashhead.json"),
            "start_still": _sha_file(still) if still else "",
            "voice": _sha_obj(_read_json(Path(home) / "agent.json").get("tts") or {}),
            "service": _sha_obj(svc)}


def _pics_sha(d: Path) -> str:
    h = hashlib.sha256()
    for p in sorted((d / "pics").glob("*.jpg")):
        h.update(p.read_bytes())
    return h.hexdigest()


def check_line(home: Path, library: Path, text: str, deep: bool = True) -> tuple[bool, str, dict]:
    """(valid, why, record). The record is what house-speak and the slot need: name, dir, text, sound_s, fps, n."""
    d = line_dir(home, library, text)
    m = _read_json(d / "manifest.json")
    if not m:
        return False, "not made yet", {}
    if m.get("text") != text:
        return False, "made for other words", {}
    fp = fingerprint(home, library)
    for k, v in fp.items():
        if (m.get("fingerprint") or {}).get(k) != v:
            return False, "the %s changed since it was made" % k, {}
    if not (d / "line.wav").is_file() or not (d / "sheet.json").is_file():
        return False, "its sound or sheet is missing", {}
    if deep and m.get("pictures_sha") != _pics_sha(d):
        return False, "its pictures changed", {}
    rec = {"name": stored_name(library, text), "dir": str(d), "text": text, "group": m.get("group"),
           "sound_s": float(m.get("sound_s") or 0.0), "fps": float(m.get("fps") or 25.0), "n": int(m.get("n") or 0),
           "wav": str(d / "line.wav"), "sheet": str(d / "sheet.json")}
    return True, "valid", rec


def valid_lines(home: Path | None = None, deep: bool = False) -> dict:
    """{"notice": [record, ...], "back": [...]} of the lines valid for the installed library now ({} groups when none)."""
    home = Path(home) if home is not None else home_dir()
    library = library_of(home)
    out = {g: [] for g in GROUPS}
    if library is None:
        return out
    for g, texts in lines_config(home).items():
        for t in texts:
            ok, _why, rec = check_line(home, library, t, deep=deep)
            if ok:
                out[g].append(rec)
    return out


def pick_line(recs: list, group: str, home: Path | None = None, rng=None) -> dict | None:
    """One of a group, at random, never the one played last time when there is another (kept in last.json)."""
    if not recs:
        return None
    home = Path(home) if home is not None else home_dir()
    p = root(home) / "last.json"
    last = _read_json(p).get(group)
    pool = [r for r in recs if r["name"] != last] or list(recs)
    rec = (rng or random).choice(pool)
    try:
        d = _read_json(p)
        d[group] = rec["name"]
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass
    return rec


# ---- making one ---------------------------------------------------------------------------------------------------------

def _http(url: str, body: dict | None = None, timeout: float = 2.0) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def service_idle(health: dict, idle_s: float = IDLE_S) -> tuple[bool, str]:
    if not isinstance(health, dict) or not health.get("ready"):
        return False, "the drawing service is not ready"
    if health.get("in_hand") is None:
        return False, "the drawing service is too old to say whether it is idle"
    if health.get("in_hand"):
        return False, "a line of hers is in hand or queued"
    i = health.get("idle_s")
    if i is not None and float(i) < idle_s:
        return False, "the last chunk was drawn %.1f s ago" % float(i)
    return True, "idle"


class _Catch(BaseHTTPRequestHandler):
    """Catches house-speak's mouth sheet (render only) so nothing reaches her glass."""
    items: list = []

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = None
        if self.path.startswith("/v1/mouth") and isinstance(body, dict):
            type(self).items.append(body)
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def do_GET(self):  # noqa: N802
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        return


def make_voice(text: str, wav: Path) -> tuple[bytes, int, list]:
    """Her voice for `text` by house-speak in render-only mode; its sheet caught here. (pcm s16le, rate, sheet items)."""
    class C(_Catch):
        items = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), C)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    env = dict(os.environ, HOUSE_SPEAK_RENDER_ONLY="1", HOUSE_SPEAK_BUFFER="1", VO_MOUTH_URL=base + "/v1/mouth",
               HOUSE_CONDUCTOR=base, HOUSE_FLASHHEAD_URL="", HOUSE_SPEAK_ANNOUNCED="0", HOUSE_VOICE_CACHE_URL="",
               HOUSE_HEAR_HEALTH_URL="", HOUSE_SPEAK_STORED_NOTICE="0", HOUSE_SPEAK_STORED_WAKE_ACK="0")
    try:
        r = subprocess.run([sys.executable, str(HERE / "house-speak.py"), "--text", text, "--out", str(wav)],
                           env=env, capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not wav.is_file():
            raise RuntimeError("house-speak did not make her voice: %s" % ((r.stderr or r.stdout)[-300:]))
    finally:
        srv.shutdown()
    with wave.open(str(wav), "rb") as w:
        sr, pcm = w.getframerate(), w.readframes(w.getnframes())
    return pcm, sr, list(C.items)


def sheet_rel(items: list) -> list:
    """The caught sheet with each item's pts0 made relative to the first (the line's stamp = her first sound minus the
    sheet lead); its sound rows (pcm16) dropped: one road, the drawn head has its own pictures."""
    stamps = [float(i["pts0"]) for i in items if isinstance(i, dict) and i.get("pts0") is not None]
    if not stamps:
        return []
    base = min(stamps)
    out = []
    for i in items:
        if not isinstance(i, dict) or i.get("pts0") is None:
            continue
        j = {k: v for k, v in i.items() if k not in ("pcm16", "pts0")}
        j["pts0_rel"] = round(float(i["pts0"]) - base, 4)
        out.append(j)
    return out


def draw(url: str, name: str, pcm: bytes, sr: int, library: Path, clock=time.time, sleep=time.sleep,
         http=_http, tails: int = 2) -> tuple[list, str]:
    """Draw the line through the running service: (pictures [(k, jpg bytes)], "" | why it stopped)."""
    t0 = clock() + 0.3
    n = len(pcm) // 2
    rows = [[round(t0 + i / float(sr), 4), base64.b64encode(pcm[2 * i:2 * min(n, i + ROW_SAMPLES)]).decode("ascii")]
            for i in range(0, n, ROW_SAMPLES)]
    clock_ = plate_clock(library) or {}
    body = {"line": name, "t0": t0, "sr": sr, "rows": rows, "anchor": START_ANCHOR, "stored": True,
            "expected_t0": t0, **({"loop_clock": dict(clock_, at=round(t0, 4))} if clock_ else {})}
    try:
        http(url + "/line/feed", body)
        http(url + "/line/end", {"line": name, "sound_s": round(n / float(sr), 4)})
    except urllib.error.HTTPError as e:
        return [], "refused: %s" % e
    want = (int(math.ceil(n / float(sr) / CHUNK_S - 1e-9)) + tails) * 28
    pics: dict = {}
    t_end = clock() + DRAW_TIMEOUT_S
    last_new = clock()
    while clock() < t_end:
        got = http("%s/pictures?line=%s&after=%d" % (url, name, max(pics) if pics else -1))
        if got.get("note") == "not the line in hand":
            return [], "a real line took the card: left for later"
        for p in got.get("pictures") or []:
            pics[int(p["k"])] = base64.b64decode(p["jpg"])
        if got.get("pictures"):
            last_new = clock()
        if len(pics) >= want or (pics and clock() - last_new > 4.0):
            return sorted(pics.items()), ""
        sleep(0.2)
    return [], "the drawing took longer than %.0f s" % DRAW_TIMEOUT_S


def make_one(home: Path, group: str, text: str, url: str, voice=make_voice, http=_http, clock=time.time,
             sleep=time.sleep) -> tuple[bool, str]:
    library = library_of(home)
    if library is None:
        return False, "no library in the service config"
    if start_still(library) is None:
        return False, "the library names no %s anchor (the plate's frame 0)" % START_ANCHOR
    health = http(url + "/health")
    ok, why = own_service(health, library)
    if not ok:
        return False, "refused at %s: %s" % (url, why)
    ok, why = service_idle(health)
    if not ok:
        return False, "not idle (%s): left for later" % why
    d = line_dir(home, library, text)
    tmp = d.with_name(d.name + ".making")
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "pics").mkdir(parents=True)
    try:
        pcm, sr, items = voice(text, tmp / "line.wav")
        health = http(url + "/health")
        ok, why = own_service(health, library)
        if ok:
            ok, why = service_idle(health)
        if not ok:
            return False, "not idle after her voice was made (%s): left for later" % why
        pics, why = draw(url, stored_name(library, text), pcm, sr, library, clock=clock, sleep=sleep, http=http,
                         tails=int(service_cfg(home).get("loop_tail_chunks") or 2))
        if not pics:
            return False, why
        base = pics[0][0]
        for k, jpg in pics:
            (tmp / "pics" / ("%04d.jpg" % (k - base))).write_bytes(jpg)
        (tmp / "sheet.json").write_text(json.dumps(sheet_rel(items)), encoding="utf-8")
        man = {"text": text, "group": group, "sound_s": round(len(pcm) / 2.0 / sr, 4), "sr": sr, "fps": 25.0,
               "n": len(pics), "first_k": base, "start_anchor": START_ANCHOR, "plate": plate_clock(library),
               "fingerprint": fingerprint(home, library), "pictures_sha": _pics_sha(tmp), "made_at": round(clock(), 3)}
        (tmp / "manifest.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
        shutil.rmtree(d, ignore_errors=True)
        os.replace(tmp, d)
        return True, "made: %d pictures, %.2f s" % (len(pics), man["sound_s"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="her stored lines (drawn once while the drawing service is idle)")
    ap.add_argument("cmd", choices=("make", "list", "check"))
    ap.add_argument("--home", default="")
    ap.add_argument("--group", choices=GROUPS, default=None)
    a = ap.parse_args(argv)
    home = Path(a.home).expanduser() if a.home else home_dir()
    library = library_of(home)
    if library is None:
        say("refused", why="no library in %s" % (Path(home) / "flashhead" / "service.json"))
        return 2
    bad = 0
    url, where = service_address(home)                 # every line below names the service it asked, and why that one
    for g, texts in lines_config(home).items():
        if a.group and g != a.group:
            continue
        for t in texts:
            ok, why, _rec = check_line(home, library, t)
            if a.cmd == "make" and not ok:
                ok, why = make_one(home, g, t, url) if url else (False, "no address for the drawing service")
                say("make", group=g, text=t, ok=ok, why=why, service=url, service_from=where)
                if not ok and ("left for later" in why or "not my kit's service" in why):
                    return 3                   # busy, or not this kit's: stop, the rest waits for the next idle moment
            else:
                say("line", group=g, text=t, valid=ok, why=why, dir=str(line_dir(home, library, t)), service=url,
                    service_from=where)
            bad += 0 if ok else 1
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
