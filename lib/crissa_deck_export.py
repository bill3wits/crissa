"""DECK EXPORT (build 30 G2.3, 2026-12-17): pure-stdlib OpenDocument Presentation (.odp) exporter for Crissa's Slide decks.

Zero external libraries, zero network calls (100% local & Office-safe). Generates a valid OASIS OpenDocument 1.2
Presentation (.odp) archive with 16:9 widescreen slides (25.4 cm x 14.2875 cm) that opens cleanly in LibreOffice Impress
and preserves every draggable shape (title, card, node, bullet, stat, callout), zone, arrow, chalk mark, and speaker note.
"""
from __future__ import annotations

import datetime
import os
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as _xml_esc

import crissa_home

ODP_MIME = "application/vnd.oasis.opendocument.presentation"
PAGE_W_CM = 25.4       # 10.0 in (16:9 widescreen)
PAGE_H_CM = 14.2875    # 5.625 in (exact 16:9)

COLOR_HEX = {
    "ember": "#D9A05B",
    "chalk": "#E9E5DB",
    "mint": "#6CC2A8",
    "coral": "#E07A5F",
    "sky": "#7AA2F7",
}

BG_DARK = "#0D1016"
PANEL_DARK = "#151A24"
PANEL_ALT = "#1B2230"
HAIR_HEX = "#2A3244"
INK_HEX = "#E9E5DB"
MUTED_HEX = "#A6ADBE"
EMBER_LIGHT = "#F0C489"


def _cm(px: float, total_px: float, total_cm: float) -> str:
    val = max(0.0, min(total_cm, (float(px) / float(total_px)) * total_cm))
    return f"{val:.3f}cm"


def _slug(name: str, fallback: str = "crissa-deck") -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(name or "").strip()).strip("-_").lower()
    return (s[:64] or fallback)


def _normalize_slides(state: dict) -> tuple[str, int, int, list[dict]]:
    """Extract (deck_title, canvas_w, canvas_h, slides_list) from either Slide deck state or single Blackboard state."""
    st = state if isinstance(state, dict) else {}
    deck_title = str(st.get("deck_title") or st.get("title") or "Crissa Slides").strip() or "Crissa Slides"
    mode = str(st.get("mode") or "blackboard").strip().lower()
    cw = 1280 if mode == "slide" else 1200
    ch = 720
    raw_slides = st.get("slides")
    if isinstance(raw_slides, list) and raw_slides:
        slides = [s for s in raw_slides if isinstance(s, dict)]
    else:
        slides = [{
            "id": "s1",
            "title": st.get("title") or deck_title,
            "zones": st.get("zones") or [],
            "objects": st.get("objects") or [],
            "arrows": st.get("arrows") or [],
            "marks": st.get("marks") or [],
            "notes": st.get("notes") or "",
        }]
    return deck_title, cw, ch, slides


def _manifest_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">\n'
        f'  <manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="{ODP_MIME}"/>\n'
        '  <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>\n'
        '  <manifest:file-entry manifest:full-path="meta.xml" manifest:media-type="text/xml"/>\n'
        '</manifest:manifest>\n'
    )


def _meta_xml(title: str) -> str:
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0" office:version="1.2">\n'
        '  <office:meta>\n'
        '    <meta:generator>Crissa Slide Export 1.0</meta:generator>\n'
        f'    <dc:title>{_xml_esc(title)}</dc:title>\n'
        f'    <meta:creation-date>{now_iso}</meta:creation-date>\n'
        f'    <dc:date>{now_iso}</dc:date>\n'
        '  </office:meta>\n'
        '</office:document-meta>\n'
    )


def _styles_xml() -> str:
    color_styles = []
    for name, hx in COLOR_HEX.items():
        # Card / box fill with colored stroke
        color_styles.append(
            f'    <style:style style:name="gr-box-{name}" style:family="graphic">\n'
            f'      <style:graphic-properties draw:fill="solid" draw:fill-color="{PANEL_DARK}" '
            f'draw:stroke="solid" svg:stroke-color="{hx}" svg:stroke-width="0.05cm" '
            'fo:padding-top="0.22cm" fo:padding-bottom="0.22cm" fo:padding-left="0.28cm" fo:padding-right="0.28cm" '
            'draw:textarea-vertical-align="top"/>\n'
            '    </style:style>\n'
        )
        # Node / pill
        color_styles.append(
            f'    <style:style style:name="gr-node-{name}" style:family="graphic">\n'
            f'      <style:graphic-properties draw:fill="solid" draw:fill-color="{PANEL_ALT}" '
            f'draw:stroke="solid" svg:stroke-color="{hx}" svg:stroke-width="0.06cm" '
            'fo:padding-top="0.18cm" fo:padding-bottom="0.18cm" fo:padding-left="0.25cm" fo:padding-right="0.25cm" '
            'draw:textarea-vertical-align="middle"/>\n'
            '    </style:style>\n'
        )
        # Zone container (dashed)
        color_styles.append(
            f'    <style:style style:name="gr-zone-{name}" style:family="graphic">\n'
            f'      <style:graphic-properties draw:fill="solid" draw:fill-color="#121722" '
            f'draw:stroke="dash" draw:stroke-dash="Dash1" svg:stroke-color="{hx}" svg:stroke-width="0.04cm" '
            'fo:padding-top="0.18cm" fo:padding-left="0.24cm" draw:textarea-vertical-align="top"/>\n'
            '    </style:style>\n'
        )
        # Mark stroke (circle / strike / underline)
        color_styles.append(
            f'    <style:style style:name="gr-mark-{name}" style:family="graphic">\n'
            f'      <style:graphic-properties draw:fill="none" draw:stroke="solid" '
            f'svg:stroke-color="{hx}" svg:stroke-width="0.07cm"/>\n'
            '    </style:style>\n'
        )
        # Mark highlight
        color_styles.append(
            f'    <style:style style:name="gr-hl-{name}" style:family="graphic">\n'
            f'      <style:graphic-properties draw:fill="solid" draw:fill-color="{hx}" draw:opacity="18%" '
            f'draw:stroke="solid" svg:stroke-color="{hx}" svg:stroke-width="0.04cm"/>\n'
            '    </style:style>\n'
        )
        # Colored text style for callout / stat
        color_styles.append(
            f'    <style:style style:name="T-col-{name}" style:family="text">\n'
            f'      <style:text-properties fo:color="{hx}" fo:font-family="Liberation Serif" '
            'fo:font-size="13pt" fo:font-style="italic"/>\n'
            '    </style:style>\n'
        )
        color_styles.append(
            f'    <style:style style:name="T-stat-{name}" style:family="text">\n'
            f'      <style:text-properties fo:color="{hx}" fo:font-family="Liberation Sans" '
            'fo:font-size="26pt" fo:font-weight="bold"/>\n'
            '    </style:style>\n'
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-styles xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
        'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
        'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" office:version="1.2">\n'
        '  <office:styles>\n'
        '    <draw:marker draw:name="Arrow" svg:viewBox="0 0 20 30" svg:d="M10 0l-10 30h20z"/>\n'
        '    <draw:stroke-dash draw:name="Dash1" draw:style="rect" draw:dots1="1" draw:dots1-length="0.18cm" draw:distance="0.14cm"/>\n'
        '    <style:style style:name="gr-title-box" style:family="graphic">\n'
        '      <style:graphic-properties draw:fill="none" draw:stroke="none" '
        'fo:padding-top="0.1cm" fo:padding-bottom="0.1cm" fo:padding-left="0.1cm" fo:padding-right="0.1cm"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="gr-callout" style:family="graphic">\n'
        f'      <style:graphic-properties draw:fill="solid" draw:fill-color="#1E1A15" '
        f'draw:stroke="solid" svg:stroke-color="{COLOR_HEX["ember"]}" svg:stroke-width="0.06cm" '
        'fo:padding-top="0.22cm" fo:padding-bottom="0.22cm" fo:padding-left="0.32cm" fo:padding-right="0.32cm" '
        'draw:textarea-vertical-align="middle"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="gr-arrow-solid" style:family="graphic">\n'
        f'      <style:graphic-properties draw:stroke="solid" svg:stroke-color="{COLOR_HEX["ember"]}" '
        'svg:stroke-width="0.06cm" draw:marker-end="Arrow" draw:marker-end-width="0.28cm"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="gr-arrow-dashed" style:family="graphic">\n'
        f'      <style:graphic-properties draw:stroke="dash" draw:stroke-dash="Dash1" svg:stroke-color="{COLOR_HEX["ember"]}" '
        'svg:stroke-width="0.06cm" draw:marker-end="Arrow" draw:marker-end-width="0.28cm"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="P-left" style:family="paragraph">\n'
        '      <style:paragraph-properties fo:text-align="start" fo:margin-bottom="0.12cm"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="P-center" style:family="paragraph">\n'
        '      <style:paragraph-properties fo:text-align="center" fo:margin-bottom="0.1cm"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-slide-title" style:family="text">\n'
        f'      <style:text-properties fo:color="{EMBER_LIGHT}" fo:font-family="Liberation Serif" fo:font-size="24pt" fo:font-weight="bold"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-head" style:family="text">\n'
        f'      <style:text-properties fo:color="{INK_HEX}" fo:font-family="Liberation Sans" fo:font-size="14pt" fo:font-weight="bold"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-head-cut" style:family="text">\n'
        f'      <style:text-properties fo:color="{MUTED_HEX}" fo:font-family="Liberation Sans" fo:font-size="14pt" '
        'style:text-line-through-style="solid" style:text-line-through-type="single"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-body" style:family="text">\n'
        f'      <style:text-properties fo:color="{MUTED_HEX}" fo:font-family="Liberation Sans" fo:font-size="11.5pt"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-zone" style:family="text">\n'
        f'      <style:text-properties fo:color="{COLOR_HEX["ember"]}" fo:font-family="Liberation Mono" fo:font-size="10pt" fo:font-weight="bold"/>\n'
        '    </style:style>\n'
        '    <style:style style:name="T-label" style:family="text">\n'
        f'      <style:text-properties fo:color="{EMBER_LIGHT}" fo:font-family="Liberation Mono" fo:font-size="10pt"/>\n'
        '    </style:style>\n'
        + "".join(color_styles)
        + '  </office:styles>\n'
        '  <office:automatic-styles>\n'
        '    <style:page-layout style:name="PM1">\n'
        f'      <style:page-layout-properties fo:page-width="{PAGE_W_CM:.4f}cm" fo:page-height="{PAGE_H_CM:.4f}cm" '
        'style:print-orientation="landscape" fo:margin-top="0cm" fo:margin-bottom="0cm" fo:margin-left="0cm" fo:margin-right="0cm"/>\n'
        '    </style:page-layout>\n'
        '    <style:style style:name="dp-dark" style:family="drawing-page">\n'
        f'      <style:drawing-page-properties draw:background-size="full" draw:fill="solid" draw:fill-color="{BG_DARK}"/>\n'
        '    </style:style>\n'
        '  </office:automatic-styles>\n'
        '  <office:master-styles>\n'
        '    <style:master-page style:name="Default" style:page-layout-name="PM1" draw:style-name="dp-dark"/>\n'
        '  </office:master-styles>\n'
        '</office:document-styles>\n'
    )


def _render_obj_xml(o: dict, cw: int, ch: int) -> str:
    kind = str(o.get("kind") or "card").strip().lower()
    col = str(o.get("color") or "ember").strip().lower()
    if col not in COLOR_HEX:
        col = "ember"
    x = _cm(o.get("x", 40), cw, PAGE_W_CM)
    y = _cm(o.get("y", 80), ch, PAGE_H_CM)
    w = _cm(max(80, o.get("w", 240)), cw, PAGE_W_CM)
    h = _cm(max(44, o.get("h", 96)), ch, PAGE_H_CM)
    title = str(o.get("title") or "").strip()
    body = str(o.get("body") or "").strip()
    status = str(o.get("status") or "open").strip().lower()
    head_style = "T-head-cut" if status == "cut" else "T-head"
    p_align = "P-center" if kind in ("node", "stat") else "P-left"

    if kind == "title":
        ps = []
        if title:
            ps.append(f'<text:p text:style-name="P-left"><text:span text:style-name="T-slide-title">{_xml_esc(title)}</text:span></text:p>')
        if body:
            ps.append(f'<text:p text:style-name="P-left"><text:span text:style-name="T-body">{_xml_esc(body)}</text:span></text:p>')
        return (
            f'        <draw:frame draw:style-name="gr-title-box" svg:x="{x}" svg:y="{y}" svg:width="{w}" svg:height="{h}">\n'
            f'          <draw:text-box>{"".join(ps)}</draw:text-box>\n'
            '        </draw:frame>\n'
        )

    if kind == "stat":
        ps = []
        if title:
            ps.append(f'<text:p text:style-name="P-center"><text:span text:style-name="T-stat-{col}">{_xml_esc(title)}</text:span></text:p>')
        if body:
            ps.append(f'<text:p text:style-name="P-center"><text:span text:style-name="T-body">{_xml_esc(body)}</text:span></text:p>')
        return (
            f'        <draw:custom-shape draw:style-name="gr-box-{col}" svg:x="{x}" svg:y="{y}" svg:width="{w}" svg:height="{h}">\n'
            f'          {"".join(ps)}\n'
            '          <draw:enhanced-geometry draw:type="round-rectangle" svg:viewBox="0 0 21600 21600" '
            'draw:enhanced-path="M 1800 0 L 19800 0 Q 21600 0 21600 1800 L 21600 19800 Q 21600 21600 19800 21600 '
            'L 1800 21600 Q 0 21600 0 19800 L 0 1800 Q 0 0 1800 0 Z"/>\n'
            '        </draw:custom-shape>\n'
        )

    if kind == "bullet":
        ps = []
        if title:
            ps.append(f'<text:p text:style-name="P-left"><text:span text:style-name="{head_style}">{_xml_esc(title)}</text:span></text:p>')
        raw_lines = [ln.strip().lstrip("-•*").strip() for ln in re.split(r"[\n;]+", body) if ln.strip()]
        for ln in raw_lines:
            ps.append(f'<text:p text:style-name="P-left"><text:span text:style-name="T-body">• {_xml_esc(ln)}</text:span></text:p>')
        return (
            f'        <draw:custom-shape draw:style-name="gr-box-{col}" svg:x="{x}" svg:y="{y}" svg:width="{w}" svg:height="{h}">\n'
            f'          {"".join(ps)}\n'
            '          <draw:enhanced-geometry draw:type="rectangle" svg:viewBox="0 0 21600 21600" '
            'draw:enhanced-path="M 0 0 L 21600 0 21600 21600 0 21600 Z"/>\n'
            '        </draw:custom-shape>\n'
        )

    gr_style = "gr-callout" if kind == "callout" else (f"gr-node-{col}" if kind == "node" else f"gr-box-{col}")
    ps = []
    if title:
        ps.append(f'<text:p text:style-name="{p_align}"><text:span text:style-name="{head_style}">{_xml_esc(title)}</text:span></text:p>')
    if body:
        ps.append(f'<text:p text:style-name="{p_align}"><text:span text:style-name="T-body">{_xml_esc(body)}</text:span></text:p>')
    geom = (
        'draw:type="round-rectangle" svg:viewBox="0 0 21600 21600" '
        'draw:enhanced-path="M 3600 0 L 18000 0 Q 21600 0 21600 3600 L 21600 18000 Q 21600 21600 18000 21600 '
        'L 3600 21600 Q 0 21600 0 18000 L 0 3600 Q 0 0 3600 0 Z"'
        if kind == "node" else
        'draw:type="rectangle" svg:viewBox="0 0 21600 21600" draw:enhanced-path="M 0 0 L 21600 0 21600 21600 0 21600 Z"'
    )
    return (
        f'        <draw:custom-shape draw:style-name="{gr_style}" svg:x="{x}" svg:y="{y}" svg:width="{w}" svg:height="{h}">\n'
        f'          {"".join(ps)}\n'
        f'          <draw:enhanced-geometry {geom}/>\n'
        '        </draw:custom-shape>\n'
    )


def _render_slide_xml(slide: dict, idx: int, cw: int, ch: int) -> str:
    page_name = f"slide{idx + 1}"
    zones = slide.get("zones") or []
    objs = slide.get("objects") or []
    arrows = slide.get("arrows") or []
    marks = slide.get("marks") or []
    s_title = str(slide.get("title") or "").strip()
    notes = str(slide.get("notes") or "").strip()

    elems: list[str] = []

    # Add top slide header when slide has a title and no explicit 'title' shape already present
    has_title_shape = any(str(o.get("kind") or "").lower() == "title" for o in objs)
    if s_title and not has_title_shape:
        elems.append(
            '        <draw:frame draw:style-name="gr-title-box" svg:x="0.900cm" svg:y="0.450cm" svg:width="23.600cm" svg:height="1.200cm">\n'
            f'          <draw:text-box><text:p text:style-name="P-left"><text:span text:style-name="T-slide-title">{_xml_esc(s_title)}</text:span></text:p></draw:text-box>\n'
            '        </draw:frame>\n'
        )

    by_id: dict[str, dict] = {}
    for z in zones:
        if not isinstance(z, dict):
            continue
        by_id[str(z.get("id") or "")] = z
        col = str(z.get("color") or "ember").lower()
        if col not in COLOR_HEX:
            col = "ember"
        elems.append(
            f'        <draw:rect draw:style-name="gr-zone-{col}" '
            f'svg:x="{_cm(z.get("x", 40), cw, PAGE_W_CM)}" svg:y="{_cm(z.get("y", 56), ch, PAGE_H_CM)}" '
            f'svg:width="{_cm(z.get("w", 320), cw, PAGE_W_CM)}" svg:height="{_cm(z.get("h", 520), ch, PAGE_H_CM)}">\n'
            f'          <text:p text:style-name="P-left"><text:span text:style-name="T-zone">{_xml_esc(str(z.get("label") or ""))}</text:span></text:p>\n'
            '        </draw:rect>\n'
        )

    for o in objs:
        if not isinstance(o, dict):
            continue
        by_id[str(o.get("id") or "")] = o
        elems.append(_render_obj_xml(o, cw, ch))

    for a in arrows:
        if not isinstance(a, dict):
            continue
        r1 = by_id.get(str(a.get("from") or ""))
        r2 = by_id.get(str(a.get("to") or ""))
        if not r1 or not r2:
            continue
        c1x = float(r1.get("x", 0)) + float(r1.get("w", 200)) * 0.5
        c1y = float(r1.get("y", 0)) + float(r1.get("h", 80)) * 0.5
        c2x = float(r2.get("x", 0)) + float(r2.get("w", 200)) * 0.5
        c2y = float(r2.get("y", 0)) + float(r2.get("h", 80)) * 0.5
        dx, dy = c2x - c1x, c2y - c1y
        if abs(dx) >= abs(dy):
            x1 = float(r1["x"]) + float(r1.get("w", 200)) if dx >= 0 else float(r1["x"])
            y1 = c1y
            x2 = float(r2["x"]) if dx >= 0 else float(r2["x"]) + float(r2.get("w", 200))
            y2 = c2y
        else:
            x1 = c1x
            y1 = float(r1["y"]) + float(r1.get("h", 80)) if dy >= 0 else float(r1["y"])
            x2 = c2x
            y2 = float(r2["y"]) if dy >= 0 else float(r2["y"]) + float(r2.get("h", 80))
        ast = "gr-arrow-dashed" if str(a.get("style") or "") == "dashed" else "gr-arrow-solid"
        elems.append(
            f'        <draw:line draw:style-name="{ast}" '
            f'svg:x1="{_cm(x1, cw, PAGE_W_CM)}" svg:y1="{_cm(y1, ch, PAGE_H_CM)}" '
            f'svg:x2="{_cm(x2, cw, PAGE_W_CM)}" svg:y2="{_cm(y2, ch, PAGE_H_CM)}"/>\n'
        )
        lbl = str(a.get("label") or "").strip()
        if lbl:
            mx = (x1 + x2) * 0.5 - 60
            my = (y1 + y2) * 0.5 - 22
            elems.append(
                f'        <draw:frame draw:style-name="gr-title-box" svg:x="{_cm(mx, cw, PAGE_W_CM)}" svg:y="{_cm(my, ch, PAGE_H_CM)}" '
                'svg:width="3.200cm" svg:height="0.700cm">\n'
                f'          <draw:text-box><text:p text:style-name="P-center"><text:span text:style-name="T-label">{_xml_esc(lbl)}</text:span></text:p></draw:text-box>\n'
                '        </draw:frame>\n'
            )

    for m in marks:
        if not isinstance(m, dict):
            continue
        col = str(m.get("color") or "ember").lower()
        if col not in COLOR_HEX:
            col = "ember"
        tgt = by_id.get(str(m.get("target") or ""))
        if tgt is not None:
            rx, ry = float(tgt.get("x", 100)), float(tgt.get("y", 100))
            rw, rh = float(tgt.get("w", 200)), float(tgt.get("h", 80))
        else:
            rx = float(m.get("x") or 120) - 40
            ry = float(m.get("y") or 120) - 20
            rw, rh = 80.0, 40.0
        mk = str(m.get("kind") or "circle").lower()
        if mk == "circle":
            elems.append(
                f'        <draw:ellipse draw:style-name="gr-mark-{col}" '
                f'svg:x="{_cm(rx - 10, cw, PAGE_W_CM)}" svg:y="{_cm(ry - 8, ch, PAGE_H_CM)}" '
                f'svg:width="{_cm(rw + 20, cw, PAGE_W_CM)}" svg:height="{_cm(rh + 16, ch, PAGE_H_CM)}"/>\n'
            )
        elif mk == "underline":
            elems.append(
                f'        <draw:line draw:style-name="gr-mark-{col}" '
                f'svg:x1="{_cm(rx, cw, PAGE_W_CM)}" svg:y1="{_cm(ry + rh + 6, ch, PAGE_H_CM)}" '
                f'svg:x2="{_cm(rx + rw, cw, PAGE_W_CM)}" svg:y2="{_cm(ry + rh + 6, ch, PAGE_H_CM)}"/>\n'
            )
        elif mk == "strike":
            elems.append(
                f'        <draw:line draw:style-name="gr-mark-{col}" '
                f'svg:x1="{_cm(rx, cw, PAGE_W_CM)}" svg:y1="{_cm(ry + rh, ch, PAGE_H_CM)}" '
                f'svg:x2="{_cm(rx + rw, cw, PAGE_W_CM)}" svg:y2="{_cm(ry, ch, PAGE_H_CM)}"/>\n'
            )
        elif mk == "highlight":
            elems.append(
                f'        <draw:rect draw:style-name="gr-hl-{col}" '
                f'svg:x="{_cm(rx - 4, cw, PAGE_W_CM)}" svg:y="{_cm(ry - 4, ch, PAGE_H_CM)}" '
                f'svg:width="{_cm(rw + 8, cw, PAGE_W_CM)}" svg:height="{_cm(rh + 8, ch, PAGE_H_CM)}"/>\n'
            )
        mtext = str(m.get("text") or "").strip()
        if mtext or mk == "callout":
            elems.append(
                f'        <draw:frame draw:style-name="gr-title-box" '
                f'svg:x="{_cm(rx + rw + 8, cw, PAGE_W_CM)}" svg:y="{_cm(ry, ch, PAGE_H_CM)}" '
                'svg:width="4.500cm" svg:height="0.900cm">\n'
                f'          <draw:text-box><text:p text:style-name="P-left"><text:span text:style-name="T-col-{col}">← {_xml_esc(mtext or "note")}</text:span></text:p></draw:text-box>\n'
                '        </draw:frame>\n'
            )

    notes_xml = ""
    if notes:
        notes_xml = (
            '        <presentation:notes draw:style-name="dp-dark">\n'
            '          <draw:frame presentation:class="notes" svg:x="2.0cm" svg:y="12.0cm" svg:width="17.0cm" svg:height="12.0cm">\n'
            f'            <draw:text-box><text:p>{_xml_esc(notes)}</text:p></draw:text-box>\n'
            '          </draw:frame>\n'
            '        </presentation:notes>\n'
        )

    return (
        f'      <draw:page draw:name="{page_name}" draw:master-page-name="Default" draw:style-name="dp-dark">\n'
        + "".join(elems)
        + notes_xml
        + '      </draw:page>\n'
    )


def build_odp_bytes(state: dict) -> tuple[bytes, int, str]:
    """Build in-memory .odp ZIP bytes from a slide/blackboard state dict. Returns (odp_bytes, slide_count, title)."""
    import io
    deck_title, cw, ch, slides = _normalize_slides(state)
    pages_xml = "".join(_render_slide_xml(s, i, cw, ch) for i, s in enumerate(slides))
    content_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
        'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0" '
        'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
        'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
        'xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0" '
        'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
        'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" office:version="1.2">\n'
        '  <office:automatic-styles>\n'
        '    <style:style style:name="dp-dark" style:family="drawing-page">\n'
        f'      <style:drawing-page-properties draw:background-size="full" draw:fill="solid" draw:fill-color="{BG_DARK}"/>\n'
        '    </style:style>\n'
        '  </office:automatic-styles>\n'
        '  <office:body>\n'
        '    <office:presentation>\n'
        + pages_xml
        + '    </office:presentation>\n'
        '  </office:body>\n'
        '</office:document-content>\n'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # OASIS ODF spec requirement: `mimetype` MUST be the first entry and stored uncompressed (ZIP_STORED).
        mi = zipfile.ZipInfo("mimetype")
        mi.compress_type = zipfile.ZIP_STORED
        zf.writestr(mi, ODP_MIME.encode("ascii"))
        zf.writestr("META-INF/manifest.xml", _manifest_xml().encode("utf-8"))
        zf.writestr("meta.xml", _meta_xml(deck_title).encode("utf-8"))
        zf.writestr("styles.xml", _styles_xml().encode("utf-8"))
        zf.writestr("content.xml", content_xml.encode("utf-8"))
    return buf.getvalue(), len(slides), deck_title


def export_odp(state: dict, *, out_dir: Path | None = None, filename: str = "", home: Path | None = None) -> dict:
    """Write a .odp deck file confined to `out_dir` (default <home>/outputs/). Returns {ok, path, filename, slides, bytes}."""
    base = Path(out_dir) if out_dir is not None else (Path(home) if home is not None else Path(crissa_home.HOME)) / "outputs"
    base.mkdir(parents=True, exist_ok=True)
    target_dir = base.resolve()
    data, n_slides, deck_title = build_odp_bytes(state)
    raw_name = Path(str(filename or "").strip()).name
    if raw_name.lower().endswith(".odp"):
        raw_name = raw_name[:-4]
    slug = _slug(raw_name or deck_title, fallback="crissa-deck")
    out_path = (target_dir / f"{slug}.odp").resolve()
    if out_path.parent != target_dir:
        raise ValueError("export filename escaped output directory")
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, out_path)
    return {
        "ok": True,
        "path": str(out_path),
        "filename": out_path.name,
        "slides": n_slides,
        "bytes": len(data),
        "title": deck_title,
    }
