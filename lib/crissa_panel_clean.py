"""The Control Panel's Clean House card (build 28, part B4; lib/crissa_clean_house.py does the work).

Two actions on POST /v1/clean: clean_survey (the rows and the total that can be freed) and clean_remove (the ticked ids and
the ticked model ids, confirm=true). GET /v1/clean is clean_survey. The roots are built here from the kit's own settings
(live_roots) and are injectable (`roots=`), so a test never reads this machine. Kill: CRISSA_PANEL_CLEAN_HOUSE=0 (the
default in code; the wall defaults turn it on): both routes 404 and the page is byte for byte as before. Nothing is ever
removed without a confirm, and nothing runs by itself (CRISSA_CLEAN_HOUSE_TIMER ships 0 and no timer exists). Pure stdlib."""
from __future__ import annotations

import json
import os
from pathlib import Path

import crissa_clean_house as ch

_FALSE = ("", "0", "off", "false", "no")
KIND_WORDS = {
    "old-version": "An older version kept beside the one in use.",
    "partial": "Left over from a download or build that did not finish.",
    "old-pack": "A pack download from before the one in use.",
    "old-release": "An update file from before the build in use.",
    "log": "A log file past its keeping time.",
    "model": "A model file. Removing it means pulling it again before it can be used.",
    "error": "A part of the survey could not be read.",
}


def on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_PANEL_CLEAN_HOUSE", "0")).strip().lower() not in _FALSE


def live_roots(home=None, env=None) -> ch.Roots:
    """The roots of this install: the state home, the Render runner's versions, the kit's releases folder, the models folder
    (none when it is set read only), the install tree (never touched), and the text of the configuration that names the
    models in use."""
    import crissa_item_update as iu  # noqa: PLC0415
    import crissa_render_pull as rp  # noqa: PLC0415
    import crissa_update as upd  # noqa: PLC0415
    e = os.environ if env is None else env
    h = Path(home) if home else upd._home(None)
    try:
        run = upd.running(None, h)
    except Exception:  # noqa: BLE001
        run = {"version": ""}
    models = None if rp.read_only(h, e) else rp.models_dir(h, e)
    import crissa_brain_pull as bpull  # noqa: PLC0415
    brains = bpull.brains_root(h, e)

    def texts():
        out = []
        for f in sorted(h.glob("*.json")) + [h / "render" / "render.json"]:      # an unreadable one raises: every model is then kept
            if f.is_file() and f.stat().st_size < 1_000_000:
                out.append(f.read_text(encoding="utf-8"))
        try:
            eng = json.loads((h / "render" / "page.json").read_text(encoding="utf-8")).get("engine") if \
                (h / "render" / "page.json").is_file() else ""
            if eng:
                out.append(json.dumps(rp.row_for(eng, e) or {}))
        except (OSError, ValueError):
            pass
        return out
    return ch.Roots(home=h, items=[iu.render_runner(h)], releases=upd.releases_dir(h, e), running_version=str(run.get("version") or ""),
                    models=models, brains=brains, install=upd.ROOT, config_texts=texts)


def _gb(n) -> str:
    return "%.1f GB" % (n / 1e9) if n >= 1e8 else ("%d MB" % round(n / 1e6) if n >= 1e6 else "%d KB" % max(1, round(n / 1e3)))


def view(roots: ch.Roots) -> dict:
    s = ch.survey(roots)
    rows = []
    for x in s["rows"]:
        hover = KIND_WORDS.get(x["kind"], "") + ((" Kept: " + x["why_kept"]) if x["why_kept"] else "")
        rows.append(dict(x, size=_gb(x["bytes"]), hover=hover.strip(), tick=x["id"] in ch.default_selection([x])))
    return {"ok": True, "rows": rows, "freeable": s["freeable"], "freeable_text": _gb(s["freeable"]),
            "models": s["models"], "models_text": _gb(s["models"])}


def panel_get(home=None, roots=None, env=None) -> tuple:
    if not on(env):
        return 404, {"ok": False, "error": "Clean House is off (CRISSA_PANEL_CLEAN_HOUSE)"}
    try:
        return 200, view(roots or live_roots(home, env))
    except Exception as e:  # noqa: BLE001  a card never breaks the panel
        return 200, {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:160])}


def panel_post(body: dict, home=None, roots=None, env=None) -> tuple:
    if not on(env):
        return 404, {"ok": False, "error": "Clean House is off (CRISSA_PANEL_CLEAN_HOUSE)"}
    body = body or {}
    act = str(body.get("action") or "clean_survey")
    try:
        r = roots or live_roots(home, env)
        if act == "clean_survey":
            return 200, view(r)
        if act == "clean_remove":
            ids = [str(i) for i in (body.get("ids") or []) if isinstance(i, str)]
            mids = [str(i) for i in (body.get("model_ids") or []) if isinstance(i, str)]
            got = ch.remove(r, ids, mids, confirm=body.get("confirm") is True)
            if not got.get("ok"):
                return 200, {"ok": False, "error": got.get("why") or "Nothing was removed.", "freed": 0}
            after = view(r)
            return 200, dict(after, removed=got["removed"], lines=got["lines"], freed=got["freed"], freed_text=_gb(got["freed"]))
        return 200, {"ok": False, "error": "unknown Clean House action"}
    except Exception as e:  # noqa: BLE001
        return 200, {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:160])}
