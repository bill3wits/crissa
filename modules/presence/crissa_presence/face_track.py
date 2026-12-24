"""The face track and the "still him" lease: pure logic, no camera, no model.

WHY THE RULE IS WHAT IT IS (the owner's words, 12-22): "it seems fine for User mode as well. Not for sensitive though.
Only for continuity and to ease on ID". So: a face that has not changed between looks is remembered, and the owner stays
recognised for up to CRISSA_STILL_HIM_S seconds, for ORDINARY CONVERSATION ONLY (who is in the room for the turn gate).
Anything sensitive (Secure, Double Secure, an export, opening a document, Setup / enrolment, any grant) asks for a FRESH
full look (`fresh=True`) and never reads this track or the lease. When a caller's kind is unclear, it is treated as
sensitive.

A track = last box, the embedding, who it matched, the similarity, first / last seen, the time of its last FULL embed.
A new detection continues a track only when its box overlaps the tracked one (IoU >= 0.6), its centre moved less than
15 % of the box width, and exactly as many faces are in the frame as in the last scan. A full embed is due when a face
first appears, a track is not continued, CRISSA_FACE_TRACK_RECHECK_S (5) have passed since the last full embed, or the
caller asks `fresh=True`.

The lease: after the owner is matched at or above the bar, the track is "still him" until now + CRISSA_STILL_HIM_S (20;
0 = no lease), renewed only by a FULL embed that matches again. It ends at once when the track is lost for more than
1.0 s (frame gaps of one frame are tolerated), the number of faces changes, the box jumps, or it expires. Two faces in
the frame: no lease.

CRISSA_FACE_TRACK = report (default: the full embed still runs on every face; the track runs beside it and one row per
decision says whether it would have reused and whether the answer would have been the same) | 1 (reuse) | 0 (off).
Nothing here raises into the caller: any error means "no reuse", so the caller runs the full embed, as today."""
from __future__ import annotations

import os
import time
from typing import Callable

IOU_MIN = 0.6
SHIFT_MAX = 0.15           # centre movement, as a share of the box width
LOST_S = 1.0               # a track unseen for longer than this is lost ...
LOST_TOL_S = 0.1           # ... plus one frame's jitter


def mode(env=None) -> str:
    e = os.environ if env is None else env
    v = str(e.get("CRISSA_FACE_TRACK", "report")).strip().lower()
    if v in ("0", "off", "false", "no"):
        return "0"
    if v in ("1", "on", "true", "yes"):
        return "1"
    return "report"


def _f(name: str, default: float, env=None) -> float:
    e = os.environ if env is None else env
    try:
        return float(str(e.get(name, default)).strip())
    except (TypeError, ValueError):
        return float(default)


def iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = [float(v) for v in a[:4]]
    bx1, by1, bx2, by2 = [float(v) for v in b[:4]]
    iw = min(ax2, bx2) - max(ax1, bx1)
    ih = min(ay2, by2) - max(ay1, by1)
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    ua = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / ua if ua > 0 else 0.0


def continues(prev_box, box) -> bool:
    """The continue rule on two boxes: overlap and a small move."""
    if iou(prev_box, box) < IOU_MIN:
        return False
    w = float(prev_box[2]) - float(prev_box[0])
    if w <= 0:
        return False
    pcx = (float(prev_box[0]) + float(prev_box[2])) / 2.0
    ccx = (float(box[0]) + float(box[2])) / 2.0
    pcy = (float(prev_box[1]) + float(prev_box[3])) / 2.0
    ccy = (float(box[1]) + float(box[3])) / 2.0
    return ((ccx - pcx) ** 2 + (ccy - pcy) ** 2) ** 0.5 < SHIFT_MAX * w


def cosine(a, b) -> float:
    import numpy as np
    x = np.asarray(a, dtype=np.float32)
    y = np.asarray(b, dtype=np.float32)
    n = float(np.linalg.norm(x) * np.linalg.norm(y))
    return float(np.dot(x, y) / n) if n > 1e-9 else -1.0


class Track:
    __slots__ = ("bbox", "emb", "who", "sim", "first_seen", "last_seen", "last_full", "lease_until", "touched")

    def __init__(self, bbox, emb, who, sim, now):
        self.bbox, self.emb, self.who, self.sim = list(bbox[:4]), emb, who, sim
        self.first_seen = self.last_seen = self.last_full = now
        self.lease_until = 0.0
        self.touched = True


class Decision:
    __slots__ = ("reuse", "track", "reason")

    def __init__(self, reuse: bool, track, reason: str):
        self.reuse, self.track, self.reason = reuse, track, reason


class FaceTrack:
    def __init__(self, mode_: str | None = None, recheck_s: float | None = None, lease_s: float | None = None,
                 owner: Callable[[], str] | None = None, bar: float = 0.45,
                 log: Callable[[str], None] | None = None):
        self.mode = mode() if mode_ is None else mode_
        self.recheck_s = _f("CRISSA_FACE_TRACK_RECHECK_S", 5.0) if recheck_s is None else float(recheck_s)
        self.lease_s = _f("CRISSA_STILL_HIM_S", 20.0) if lease_s is None else float(lease_s)
        self.owner = owner or (lambda: "")
        self.bar = float(bar)
        self.log = log
        self.tracks: list[Track] = []
        self.n_faces: int | None = None
        self.counts = {"full": 0, "reused": 0, "would_reuse": 0, "would_reuse_other": 0, "errors": 0}

    # ---- per scanned frame -------------------------------------------------------------------------------------
    def begin_frame(self, n_faces: int, now: float) -> None:
        """Call once per scanned frame, before its faces. Closes the last frame: a track that was not continued in it
        is gone (a jump or a departure ends its lease at once). A changed face count drops every track."""
        try:
            self.tracks = [t for t in self.tracks if t.touched]
            for t in self.tracks:
                t.touched = False
            if self.n_faces is not None and int(n_faces) != self.n_faces:
                self.tracks = []
            self.n_faces = int(n_faces)
        except Exception:  # noqa: BLE001
            self.tracks, self.n_faces = [], None
            self.counts["errors"] += 1

    def lookup(self, bbox, now: float, fresh: bool = False) -> Decision:
        """Is this face a continued track whose embedding may be reused? A fresh look is never reused."""
        try:
            if self.mode == "0":
                return Decision(False, None, "off")
            best, best_iou = None, 0.0
            for t in self.tracks:
                if t.touched:
                    continue
                v = iou(t.bbox, bbox)
                if v > best_iou:
                    best, best_iou = t, v
            if best is None or not continues(best.bbox, bbox):
                return Decision(False, None, "new" if best is None else "jump")
            if now - best.last_seen > LOST_S + LOST_TOL_S:
                return Decision(False, None, "lost")
            if fresh:
                return Decision(False, best, "fresh")
            if now - best.last_full >= self.recheck_s:
                return Decision(False, best, "recheck")
            return Decision(True, best, "reuse")
        except Exception:  # noqa: BLE001
            self.counts["errors"] += 1
            return Decision(False, None, "error")

    def reuse(self, dec: Decision, bbox, now: float):
        """Mode 1: take the stored embedding; the box and last-seen move on, the last full embed does not."""
        dec.track.bbox, dec.track.last_seen, dec.track.touched = list(bbox[:4]), now, True
        self.counts["reused"] += 1
        return dec.track.emb, dec.track.who, dec.track.sim

    def record(self, dec: Decision, bbox, emb, who, sim, now: float) -> None:
        """A FULL embed was run: (re)start or renew the track and, if the owner matched, the lease."""
        try:
            self.counts["full"] += 1
            t = dec.track if dec is not None and dec.track is not None else None
            if t is None:
                t = Track(bbox, emb, who, sim, now)
                self.tracks.append(t)
            else:
                t.bbox, t.emb, t.who, t.sim = list(bbox[:4]), emb, who, sim
                t.last_seen = t.last_full = now
            t.touched = True
            owner = (self.owner() or "").strip().lower()
            if self.lease_s > 0 and owner and (who or "") == owner and float(sim or 0) >= self.bar:
                t.lease_until = now + self.lease_s
            else:
                t.lease_until = 0.0
        except Exception:  # noqa: BLE001
            self.counts["errors"] += 1

    def observe(self, dec: Decision, bbox, emb, who, sim, now: float) -> dict:
        """Mode report: the fresh embed was run anyway. A would-be reuse is compared with it, and the track then
        behaves exactly as in mode 1 (the stored embedding stays until a full embed is due). Returns the log row."""
        row = {"reason": dec.reason, "would_reuse": bool(dec.reuse)}
        try:
            if dec.reuse:
                t = dec.track
                same = (t.who or "") == (who or "")
                row.update(sim_reused_vs_fresh=round(cosine(t.emb, emb), 4), who_reused=t.who or "", who_fresh=who or "",
                           same_who=same, fresh_sim=round(float(sim or 0), 4))
                self.counts["would_reuse"] += 1
                if not same:
                    self.counts["would_reuse_other"] += 1
                t.bbox, t.last_seen, t.touched = list(bbox[:4]), now, True
            else:
                self.record(dec, bbox, emb, who, sim, now)
            row["lease_would_hold"] = self.still_him(now)
            if self.log:
                self.log("face_track report " + " ".join("%s=%s" % kv for kv in row.items()))
        except Exception:  # noqa: BLE001
            self.counts["errors"] += 1
        return row

    # ---- the lease ---------------------------------------------------------------------------------------------
    def still_him(self, now: float | None = None) -> bool:
        """True while exactly one face is in the frame, its track holds a lease, and the lease has not run out."""
        try:
            now = time.time() if now is None else now
            live = [t for t in self.tracks if t.touched]          # seen in the frame being scanned
            if self.lease_s <= 0 or self.n_faces != 1 or len(live) != 1:
                return False
            return now < live[0].lease_until
        except Exception:  # noqa: BLE001
            return False

    def status(self) -> dict:
        return {"mode": self.mode, "tracks": len(self.tracks), "recheck_s": self.recheck_s, "lease_s": self.lease_s,
                **self.counts}
