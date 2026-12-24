#!/usr/bin/env python3
"""Standalone LibreOffice Impress UNO JSON-lines worker (b30 G3, Layer A).

Runs under system Python (/usr/bin/python3, where Ubuntu's `python3-uno` lives) and connects strictly
over loopback (127.0.0.1:<port>) to a visible LibreOffice Impress instance launched with
`--accept=socket,host=127.0.0.1,port=<port>;urp;StarOffice.ComponentContext`.

Protocol: reads one JSON request per line on stdin, writes one JSON reply per line on stdout.
Zero network outcalls (127.0.0.1 only).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

COLOR_INT = {
    "ember": 0xD9A05B,
    "chalk": 0xE9E5DB,
    "mint": 0x6CC2A8,
    "coral": 0xE07A5F,
    "sky": 0x7AA2F7,
    "dark": 0x151A24,
    "panel": 0x1B2230,
    "ink": 0xE9E5DB,
    "black": 0x0D1016,
    "white": 0xFFFFFF,
}


def _emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _parse_color(val, default: int) -> int:
    if isinstance(val, int) and not isinstance(val, bool) and 0 <= val <= 0xFFFFFF:
        return val
    s = str(val or "").strip().lower()
    if s in COLOR_INT:
        return COLOR_INT[s]
    if s.startswith("#") and len(s) == 7:
        try:
            return int(s[1:], 16)
        except ValueError:
            pass
    return default


def _cm_to_hmm(val: float, lo: float, hi: float) -> int:
    v = max(lo, min(hi, float(val)))
    return int(round(v * 1000.0))


def _shape_info(shape, index: int) -> dict:
    try:
        pos = shape.getPosition()
        sz = shape.getSize()
        x_cm = round(float(pos.X) / 1000.0, 2)
        y_cm = round(float(pos.Y) / 1000.0, 2)
        w_cm = round(float(sz.Width) / 1000.0, 2)
        h_cm = round(float(sz.Height) / 1000.0, 2)
    except Exception:  # noqa: BLE001
        x_cm = y_cm = w_cm = h_cm = 0.0
    try:
        name = str(shape.getName() or "")
    except Exception:  # noqa: BLE001
        name = ""
    try:
        kind = str(shape.getShapeType() or "").rsplit(".", 1)[-1]
    except Exception:  # noqa: BLE001
        kind = "Shape"
    try:
        text = str(shape.getString() or "")
    except Exception:  # noqa: BLE001
        text = ""
    return {
        "index": index,
        "name": name,
        "kind": kind,
        "x_cm": x_cm,
        "y_cm": y_cm,
        "w_cm": w_cm,
        "h_cm": h_cm,
        "text": text[:500],
    }


def _find_shape(page, *, name: str = "", shape_index=None):
    cnt = int(page.getCount())
    if name:
        want = name.strip().lower()
        for i in range(cnt):
            sh = page.getByIndex(i)
            try:
                if str(sh.getName() or "").strip().lower() == want:
                    return i, sh
            except Exception:  # noqa: BLE001
                pass
    if isinstance(shape_index, int) and not isinstance(shape_index, bool) and 0 <= shape_index < cnt:
        return shape_index, page.getByIndex(shape_index)
    raise ValueError(f"shape not found (name={name!r}, shape_index={shape_index!r}; slide has {cnt} shape(s))")


def _active_page(doc):
    pages = doc.getDrawPages()
    cnt = int(pages.getCount())
    if cnt <= 0:
        raise ValueError("presentation has no slides")
    ctrl = doc.getCurrentController()
    cur = ctrl.getCurrentPage() if ctrl is not None else pages.getByIndex(0)
    idx = 0
    for i in range(cnt):
        if pages.getByIndex(i) == cur:
            idx = i
            break
    return pages, cnt, idx, cur


def _read_state(doc) -> dict:
    pages, cnt, idx, page = _active_page(doc)
    shapes = [_shape_info(page.getByIndex(i), i) for i in range(int(page.getCount()))]
    url = ""
    try:
        url = str(doc.getURL() or "")
    except Exception:  # noqa: BLE001
        pass
    modified = False
    try:
        modified = bool(doc.isModified())
    except Exception:  # noqa: BLE001
        pass
    return {
        "slide_count": cnt,
        "active_slide": idx + 1,
        "slide_name": str(getattr(page, "Name", "") or f"slide{idx + 1}"),
        "url": url,
        "modified": modified,
        "shapes": shapes,
    }


def _connect(port: int, deck_path: str, timeout_s: float = 15.0, pipe: str = ""):
    import uno  # type: ignore[import-not-found]
    local_ctx = uno.getComponentContext()
    resolver = local_ctx.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local_ctx)
    if pipe:
        uno_url = f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext"
    else:
        uno_url = f"uno:socket,host=127.0.0.1,port={int(port)};urp;StarOffice.ComponentContext"
    end = time.monotonic() + timeout_s
    ctx = None
    last_err = None
    while time.monotonic() < end:
        try:
            ctx = resolver.resolve(uno_url)
            break
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.25)
    if ctx is None:
        where = "a private pipe" if pipe else f"127.0.0.1:{port}"
        raise RuntimeError(f"could not connect to Impress UNO on {where}: {last_err}")
    smgr = ctx.ServiceManager
    desktop = smgr.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)

    doc = None
    end_doc = time.monotonic() + timeout_s
    while time.monotonic() < end_doc:
        comp = desktop.getCurrentComponent()
        if comp is not None and hasattr(comp, "getDrawPages"):
            doc = comp
            break
        if deck_path and Path(deck_path).is_file():
            try:
                file_url = uno.systemPathToFileUrl(str(Path(deck_path).resolve()))
                comp = desktop.loadComponentFromURL(file_url, "_default", 0, ())
                if comp is not None and hasattr(comp, "getDrawPages"):
                    doc = comp
                    break
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.25)
    if doc is None:
        raise RuntimeError("Impress opened, but no presentation document is active")
    return uno, desktop, doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--pipe", default="")
    ap.add_argument("--deck", default="")
    ap.add_argument("--timeout", type=float, default=15.0)
    args = ap.parse_args()

    try:
        import uno  # type: ignore[import-not-found]  # noqa: F401
        from com.sun.star.awt import Point, Size  # type: ignore[import-not-found]
    except Exception as exc:  # noqa: BLE001
        _emit({
            "ok": False,
            "error": f"python3-uno is not installed or unavailable ({type(exc).__name__}: {exc}). "
                     "Install with: sudo apt install python3-uno",
            "missing_uno": True,
        })
        return 2

    try:
        uno_mod, _desktop, doc = _connect(args.port, args.deck, timeout_s=args.timeout, pipe=args.pipe)
        _emit({"ok": True, "ready": True, "state": _read_state(doc)})
    except Exception as exc:  # noqa: BLE001
        _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return 1

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            op = str(req.get("op") or "").strip().lower()
            if op == "quit":
                _emit({"ok": True, "bye": True})
                return 0
            if op == "state":
                _emit({"ok": True, "state": _read_state(doc)})
                continue
            if op == "select_slide":
                pages = doc.getDrawPages()
                cnt = int(pages.getCount())
                s_idx = int(req.get("slide", 1)) - 1
                if not (0 <= s_idx < cnt):
                    raise ValueError(f"slide {s_idx + 1} out of range (1..{cnt})")
                page = pages.getByIndex(s_idx)
                ctrl = doc.getCurrentController()
                if ctrl is not None:
                    ctrl.setCurrentPage(page)
                _emit({"ok": True, "state": _read_state(doc)})
                continue
            if op == "add_shape":
                pages, cnt, idx, page = _active_page(doc)
                if req.get("slide") is not None:
                    s_idx = int(req["slide"]) - 1
                    if not (0 <= s_idx < cnt):
                        raise ValueError(f"slide {s_idx + 1} out of range (1..{cnt})")
                    page = pages.getByIndex(s_idx)
                    ctrl = doc.getCurrentController()
                    if ctrl is not None:
                        ctrl.setCurrentPage(page)
                kind = str(req.get("kind") or "rect").strip().lower()
                svc = {
                    "rect": "com.sun.star.drawing.RectangleShape",
                    "round_rect": "com.sun.star.drawing.RectangleShape",
                    "callout": "com.sun.star.drawing.RectangleShape",
                    "ellipse": "com.sun.star.drawing.EllipseShape",
                    "text": "com.sun.star.drawing.TextShape",
                }.get(kind, "com.sun.star.drawing.RectangleShape")
                sh = doc.createInstance(svc)
                x = _cm_to_hmm(req.get("x_cm", 2.0), 0.2, 24.0)
                y = _cm_to_hmm(req.get("y_cm", 3.0), 0.2, 13.0)
                w = _cm_to_hmm(req.get("w_cm", 6.5), 1.0, 24.5)
                h = _cm_to_hmm(req.get("h_cm", 2.8), 0.8, 13.5)
                sh.setPosition(Point(x, y))
                sh.setSize(Size(w, h))
                page.add(sh)
                name = str(req.get("name") or f"shape_{int(page.getCount())}").strip()[:64]
                try:
                    sh.setName(name)
                except Exception:  # noqa: BLE001
                    pass
                if kind in ("round_rect", "callout"):
                    try:
                        sh.CornerRadius = 350
                    except Exception:  # noqa: BLE001
                        pass
                if kind != "text":
                    try:
                        sh.FillColor = _parse_color(req.get("fill_color"), COLOR_INT["panel"])
                        sh.LineColor = _parse_color(req.get("line_color") or "ember", COLOR_INT["ember"])
                    except Exception:  # noqa: BLE001
                        pass
                text = str(req.get("text") or "")
                if text:
                    try:
                        sh.setString(text)
                        sh.CharColor = _parse_color(req.get("text_color"), COLOR_INT["ink"])
                    except Exception:  # noqa: BLE001
                        pass
                _emit({"ok": True, "added": _shape_info(sh, int(page.getCount()) - 1), "state": _read_state(doc)})
                continue
            if op == "move_shape":
                _pages, _cnt, _idx, page = _active_page(doc)
                s_i, sh = _find_shape(page, name=str(req.get("name") or ""), shape_index=req.get("shape_index"))
                cur_p = sh.getPosition()
                cur_s = sh.getSize()
                nx = _cm_to_hmm(req["x_cm"], 0.2, 24.5) if req.get("x_cm") is not None else cur_p.X
                ny = _cm_to_hmm(req["y_cm"], 0.2, 13.5) if req.get("y_cm") is not None else cur_p.Y
                sh.setPosition(Point(nx, ny))
                if req.get("w_cm") is not None or req.get("h_cm") is not None:
                    nw = _cm_to_hmm(req["w_cm"], 1.0, 24.5) if req.get("w_cm") is not None else cur_s.Width
                    nh = _cm_to_hmm(req["h_cm"], 0.8, 13.5) if req.get("h_cm") is not None else cur_s.Height
                    sh.setSize(Size(nw, nh))
                _emit({"ok": True, "moved": _shape_info(sh, s_i), "state": _read_state(doc)})
                continue
            if op == "edit_text":
                _pages, _cnt, _idx, page = _active_page(doc)
                s_i, sh = _find_shape(page, name=str(req.get("name") or ""), shape_index=req.get("shape_index"))
                sh.setString(str(req.get("text") or ""))
                if req.get("text_color"):
                    try:
                        sh.CharColor = _parse_color(req.get("text_color"), COLOR_INT["ink"])
                    except Exception:  # noqa: BLE001
                        pass
                _emit({"ok": True, "edited": _shape_info(sh, s_i), "state": _read_state(doc)})
                continue
            if op == "save":
                target = str(req.get("path") or "").strip()
                if target:
                    file_url = uno_mod.systemPathToFileUrl(str(Path(target).resolve()))
                    doc.storeAsURL(file_url, ())
                else:
                    doc.store()
                _emit({"ok": True, "saved": target or str(doc.getURL() or ""), "state": _read_state(doc)})
                continue
            _emit({"ok": False, "error": f"unknown UNO op: {op!r}"})
        except Exception as exc:  # noqa: BLE001
            _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
