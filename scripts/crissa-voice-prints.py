#!/usr/bin/env python3
"""The agent's own voices, recorded again with one command (A13, build 28).

The ear tells the agent's own echo from a person by comparing each utterance with prints of the agent's own voices
(<state home>/ear/mouths/<kind>/voice/*.json): `crissa_her_tts` (the agent's own voice), `announcer`, and `crew_tts` (the
team's voices a pack declares). A print is made by playing a few short lines through this room's speakers and recording
them with the raw microphone, so it holds the voice as this room hears it. When a mode changes the voice the agent
speaks with, the prints are stale and the echo is no longer known. This command shows where they stand and records them
again, every voice in use, one after the other, through the kit's own recording routine (the one Setup uses).

    python3 scripts/crissa-voice-prints.py status                 each voice: its prints, made with which voice, stale or not
    python3 scripts/crissa-voice-prints.py record                 record every voice in use, one after the other
    python3 scripts/crissa-voice-prints.py record --kind announcer    one voice only (repeat --kind for more)
    python3 scripts/crissa-voice-prints.py record --dry-run       say what would be rendered and played; play nothing
    python3 scripts/crissa-voice-prints.py undo                   put back the newest set that a record set aside

`record` plays the lines aloud: it refuses while the agent is speaking or a person is speaking to the agent. The prints
it replaces are kept (under voice/replaced-<time>/), the ear's report (<state home>/ear/her-prints.json) is written
again, and the ear reads the new prints on its next turn. It never touches the prints of the people enrolled at Voice ID
(<state home>/identity/people/), and it plays nothing but the lines of the voices (Setup's lip sync timing and its alert-sound loudness match are off for this run).

Exit: 0 done, 1 nothing recorded or nothing to put back, 2 refused (busy, or no recording routine here).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "lib", ROOT / "modules" / "id", ROOT / "modules" / "ear"):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

KINDS = ("crissa_her_tts", "announcer", "crew_tts")
NAME = {"crissa_her_tts": "the agent's own voice", "announcer": "the announcer", "crew_tts": "the team's voices"}
REEXEC_ENV = "CRISSA_VOICE_PRINTS_REEXEC"
_SETUP_EXTRAS = {"CRISSA_SETUP_LIPSYNC_MEASURE": "0", "CRISSA_LEVEL_MATCH": "0"}


def _home() -> Path:
    env = (os.environ.get("CRISSA_HOME") or "").strip()
    if env:
        return Path(env).expanduser()
    import crissa_home
    return Path(crissa_home.HOME)


class Deps:
    """What the command reaches: the recording routine's module, the busy probes, the site, the ear. Tests pass their own."""

    def __init__(self, mp=None, home: Path | None = None):
        self.home = home or _home()
        self._mp = mp

    @property
    def mp(self):
        if self._mp is None:
            from crissa_id.house_enroll import mouth_prints
            self._mp = mouth_prints
        return self._mp

    def site(self):
        from crissa_id.house_enroll.site import load_site
        return load_site()

    def ear_busy(self) -> str:
        """'' or why the ear is in a person's turn right now (its own status; an ear that does not answer is not busy)."""
        import urllib.request
        try:
            from crissa_id.house_enroll import voice_session
            base = voice_session._stt_base()
            with urllib.request.urlopen(base + "/v1/ear/status", timeout=2.0) as r:
                st = json.loads(r.read().decode() or "{}")
        except Exception:  # noqa: BLE001
            return ""
        ear = st.get("ear") if isinstance(st.get("ear"), dict) else st
        if ear.get("in_utterance") or ear.get("decoding"):
            return "a person is speaking to the agent right now"
        return ""

    def tell_ear(self) -> str:
        """The ear's loader follows the prints' folders and the voice record, so it reads the new prints on its next turn;
        this asks its health once so the line can say what it now sees ('' when it does not answer)."""
        import urllib.request
        try:
            from crissa_id.house_enroll import voice_session
            with urllib.request.urlopen(voice_session._stt_base() + "/health", timeout=3.0) as r:
                h = json.loads(r.read().decode() or "{}")
        except Exception:  # noqa: BLE001
            return ""
        hp = h.get("her_prints") if isinstance(h.get("her_prints"), dict) else {}
        return "the ear reports %s prints, %s in use" % (hp.get("n", "?"), hp.get("used", "?")) if hp else ""


def busy_reason(deps: Deps, now: float | None = None) -> str:
    """'' when it is quiet enough to play lines aloud, else why not."""
    now = time.time() if now is None else now
    try:
        g = json.loads((deps.home / "house-tts-gate.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        g = {}
    if g.get("speaking") or float(g.get("air_until") or 0.0) > now - 2.0:
        return "the agent is speaking right now"
    return deps.ear_busy()


def kinds_in_use(deps: Deps) -> list[str]:
    mp = deps.mp
    return ["crissa_her_tts", "announcer"] + (["crew_tts"] if mp.crew_speakers(deps.home) else [])


def _voice_dir(deps: Deps, kind: str) -> Path:
    return Path(deps.mp.mouths_root()) / kind / "voice"


def _prints(deps: Deps, kind: str) -> list[dict]:
    out = []
    d = _voice_dir(deps, kind)
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict):
            out.append(dict(rec, _file=f.name))
    return out


def _context(deps: Deps) -> dict:
    hp = deps.mp.her_prints()
    try:
        return dict(hp.context_now(fresh=True, home=deps.home)) if hp is not None else {}
    except Exception:  # noqa: BLE001
        return {}


def status(deps: Deps) -> dict:
    """{kind: {n, made_with, stale, replaced, words}}, plus the voice now. Plain words, nothing said about the User's own prints."""
    mp, hp = deps.mp, deps.mp.her_prints()
    ctx = _context(deps)
    use = kinds_in_use(deps)
    out: dict = {"now": ctx.get("engine") or ctx.get("tier") or "", "kinds": {}}
    for kind in KINDS:
        recs = _prints(deps, kind)
        d = _voice_dir(deps, kind)
        replaced = sorted(x.name for x in d.glob("replaced-*") if x.is_dir()) if d.is_dir() else []
        made = sorted({(hp.made_engine(r) if hp is not None else "") or "not recorded" for r in recs})
        stale = [(r["_file"], hp.stale_why(r, ctx).replace("her voice", "the agent's voice"))
                 for r in recs if hp is not None and hp.stale_why(r, ctx)]
        voices = sorted({str((r.get("context") or {}).get("voice") or "") for r in recs} - {""})
        row = {"n": len(recs), "made_with": made, "stale": stale, "replaced": replaced, "in_use": kind in use,
               "voices": voices}
        if kind == "crew_tts" and kind not in use:
            row["words"] = ("no pack declares a team voice here, so there is nothing to record%s"
                            % ("; %d earlier prints sit there" % len(recs) if recs else ""))
        elif not recs:
            row["words"] = "no prints: the ear cannot tell this voice's echo from a person; record them"
        elif stale:
            row["words"] = "%d prints made with %s, stale (%s); record them again" % (
                len(recs), "/".join(made), stale[0][1])
        else:
            row["words"] = "%d prints made with %s%s; they hold for the voice the agent speaks with now (%s)" % (
                len(recs), "/".join(made), " (" + ", ".join(voices) + ")" if voices else "", out["now"] or "unknown")
        out["kinds"][kind] = row
    tier = str(ctx.get("tier") or "")
    if tier and out["now"] and tier != out["now"]:
        out["note"] = ("the voice record names %s, the agent speaks with %s (its own setting names it); the prints follow "
                       "the voice it speaks with" % (tier, out["now"]))
    return out


def _lines(mp, kind: str, speaker: str) -> tuple:
    return tuple(mp.LINES[kind][1])


def _voice_words(engine, speaker: str, kind: str) -> str:
    """The voice this speaker has on this engine, from the tier table's own plan (no sound): e.g. "Pocket's eve". A team member is
    said through the speak path, whose engine is agent.json's, so the plan is read for THAT engine, never the Init plan's face_voices."""
    if not engine or kind != "crew_tts":
        return ""
    try:
        import crissa_voice_tiers as VT
        return str(VT._plan_face(str(engine), str(speaker), "en").get("voice") or "")
    except Exception:  # noqa: BLE001 - the engine's name stands
        return ""


def dry_run(deps: Deps, kinds: list[str]) -> list[str]:
    mp = deps.mp
    ctx = _context(deps)
    out = []
    for kind in kinds:
        if kind == "crew_tts":
            names, notes = mp.crew_speakers_notes(deps.home)
            out.extend(notes)
            if not names:
                out.append("%s: no pack declares a team voice here: skipped" % NAME[kind])
                continue
            speakers = names
        else:
            speakers = [mp.LINES[kind][0]]
        for sp in speakers:
            eng = ctx.get("engine") if kind != "announcer" else (ctx.get("announcer") or ctx.get("engine"))
            say = _voice_words(eng, sp, kind) or eng or "?"
            for t in _lines(mp, kind, sp):
                out.append("%s [%s, voice %s]: would render and play: %r" % (NAME[kind], sp, say, t))
    out.append("nothing was played or recorded")
    return out


def refresh_report(deps: Deps) -> dict:
    """The ear's report (ear/her-prints.json) written again from the folders, as the ear reads them."""
    hp = deps.mp.her_prints()
    if hp is None:
        return {}
    ctx = _context(deps)
    found, used, stale = [], [], []
    for kind in KINDS:
        for r in _prints(deps, kind):
            r.setdefault("person_id", kind)
            why = hp.stale_why(r, ctx) if hp.stale_check_on() else ""
            if why:
                stale.append(dict(r, _stale=why))
            else:
                used.append(r)
            found.append(r)
    return hp.write_report(found, used, stale, ctx)


def record(deps: Deps, kinds: list[str]) -> tuple[int, list[str]]:
    why = busy_reason(deps)
    if why:
        return 2, ["refused: %s. Nothing was played." % why]
    try:
        site = deps.site()
        from crissa_id.house_enroll.person import private_umask
        private_umask()
    except Exception as e:  # noqa: BLE001
        return 2, ["refused: this computer has no recording routine here (%s)" % type(e).__name__]
    # the routine also times the speakers for the Lip sync slider and plays the computer's alert once to match loudness
    # (Setup's extras); this command makes prints and nothing else, so both stay off for its run
    held = {k: os.environ.get(k) for k in _SETUP_EXTRAS}
    os.environ.update(_SETUP_EXTRAS)
    try:
        got = deps.mp.run_mouths(site, ids=tuple(kinds))
    finally:
        for k, v in held.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    saved = got.get("saved") or {}
    lines = ["%s: %d prints saved%s" % (NAME[k], saved.get(k, 0),
                                        "" if saved.get(k) else " (nothing was heard: the earlier prints stay)")
             for k in kinds if k in saved]
    if got.get("why"):
        lines.append(str(got["why"]))
    rep = refresh_report(deps)
    if rep:
        lines.append("report written: %d prints, %d in use, %d stale" % (rep.get("n", 0), rep.get("used", 0),
                                                                        len(rep.get("stale") or [])))
    heard = deps.tell_ear()
    lines.append(heard or "the ear reads the new prints on its next turn")
    return (0 if any(saved.values()) else 1), lines


def undo(deps: Deps, kinds: list[str]) -> tuple[int, list[str]]:
    """Put back the newest set a record set aside: the prints that record made go to undone-<time>/, the set aside come back."""
    out, done = [], 0
    for kind in kinds:
        d = _voice_dir(deps, kind)
        shelves = sorted(x for x in d.glob("replaced-*") if x.is_dir() and any(x.glob("*.json"))) if d.is_dir() else []
        if not shelves:
            out.append("%s: nothing set aside to put back" % NAME[kind])
            continue
        shelf = shelves[-1]
        stamp = shelf.name[len("replaced-"):]
        mine = [f for f in sorted(d.glob("*.json"))
                if _label_stamp(f) == stamp]
        away = d / ("undone-%s" % time.strftime("%Y%m%d-%H%M%S"))
        if mine:
            away.mkdir(parents=True, exist_ok=True)
            for f in mine:
                shutil.move(str(f), str(away / f.name))
        back = 0
        for f in sorted(shelf.glob("*.json")):
            shutil.move(str(f), str(d / f.name))
            back += 1
        try:
            shelf.rmdir()
        except OSError:
            pass
        out.append("%s: %d prints put back from %s, %d of the last record kept in %s" % (
            NAME[kind], back, shelf.name, len(mine), away.name if mine else "-"))
        done += back
    if done:
        rep = refresh_report(deps)
        if rep:
            out.append("report written: %d prints, %d in use, %d stale" % (rep.get("n", 0), rep.get("used", 0),
                                                                          len(rep.get("stale") or [])))
    return (0 if done else 1), out


def _label_stamp(f: Path) -> str:
    try:
        lab = str(json.loads(f.read_text(encoding="utf-8")).get("label") or "")
    except (OSError, ValueError):
        return ""
    m = re.match(r"^setup_mouths (\d{8}-\d{6})\b", lab)
    return m.group(1) if m else ""


def _say_status(st: dict) -> list[str]:
    out = ["the agent speaks with: %s" % (st.get("now") or "unknown")]
    for kind in KINDS:
        row = st["kinds"][kind]
        out.append("%-24s %s%s" % (NAME[kind] + ":", row["words"], "  [%d set aside]" % len(row["replaced"])
                                   if row["replaced"] else ""))
    if st.get("note"):
        out.append("note: " + st["note"])
    return out


def main(argv=None, deps: Deps | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("status", "record", "undo"):
        p = sub.add_parser(name)
        p.add_argument("--kind", action="append", choices=KINDS, help="one voice (repeat for more); default: every voice in use")
        p.add_argument("--json", action="store_true")
        if name == "record":
            p.add_argument("--dry-run", action="store_true", help="say what would be rendered and played; play nothing")
    a = ap.parse_args(argv)
    try:
        deps = deps or Deps()
        deps.mp                                      # the recording routine loads here (it needs the id module's packages)
    except ImportError:
        envpy = Path(_home()) / "id" / "env" / "bin" / "python"
        if os.environ.get(REEXEC_ENV) != "1" and envpy.is_file() and Path(sys.executable) != envpy:
            os.environ[REEXEC_ENV] = "1"
            os.execv(str(envpy), [str(envpy), str(Path(__file__).resolve()), *(argv if argv is not None else sys.argv[1:])])
        print("refused: the recording routine is not installed here (the id module's environment is missing)")
        return 2
    kinds = list(a.kind) if a.kind else kinds_in_use(deps)
    if a.cmd == "status":
        st = status(deps)
        print(json.dumps(st, indent=1) if a.json else "\n".join(_say_status(st)))
        return 0
    if a.cmd == "record" and a.dry_run:
        print("\n".join(dry_run(deps, kinds)))
        return 0
    rc, lines = record(deps, kinds) if a.cmd == "record" else undo(deps, kinds)
    print("\n".join(lines))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
