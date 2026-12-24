"""make_practice_deal: an INVENTED property package for practice (build 30, 12-16; switch CRISSA_PRACTICE_DEAL, unset = on).

WHY: a demo or a practice run needs a deal's documents, and a real client's documents are never used for it. This tool writes a
made-up package from a short spec into ONE new folder, <home>/documents/<name>-INVENTED/, so her readers, helpers, sums, template
fill and judge can be tried on it:
  01 offering memo (text PDF)       what the broker CLAIMS
  02 rent roll + T-12 (.xlsx)       what the property DOES (two sheets, live formulas with their values stored)
  03 loan term sheet (text PDF)     the lender's terms and covenant
  04 a scanned page (image-only PDF, no text layer), when the 'scanned_page' gap is chosen
The gaps are CHOSEN from a fixed list (a missing roof warranty, a scanned page, a memo that overstates occupancy or rent): the figures
are worked out by code, so each gap is exact and checkable. The answer key is written OUTSIDE the documents folders
(<home>/practice-deals/<folder>.key.json), so a reader of the package never sees it.

RULES, in code:
  - HOME MODE ONLY: in Office (or when the mode cannot be read) the tool is not offered and refuses (a practice file never mixes with
    an open client's documents). The one gate (tool_gate_call.decide_call) runs before it on the one road, like every tool.
  - Only the identified User. Writes only inside its one new folder (and its key file); never over an existing file: a taken name
    gets the next free number, every file is opened 'x'.
  - Every file says INVENTED: in its name, on every PDF page, in the spreadsheet's title rows and document properties.
  - Standard library only for the PDF and .xlsx (the scanned page uses the picture library when it is there, else it is skipped and
    said). Nothing goes outside this computer.
"""
from __future__ import annotations

import datetime
import io
import json
import math
import os
import random
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as _xml

from .home import HOME
from .local_docs import USER_LEVELS, cap_tool_output, default_docs_dir

NAME = "make_practice_deal"
SWITCH_ENV = "CRISSA_PRACTICE_DEAL"
STAMP = "INVENTED PRACTICE DEAL - NOT A REAL PROPERTY, OFFER OR LOAN"
GAPS = ("roof_warranty", "scanned_page", "memo_overstates_occupancy", "memo_overstates_rent")
DEFAULT_GAPS = ("roof_warranty", "scanned_page", "memo_overstates_occupancy")
MAX_UNITS = 200
MAX_RESULT_CHARS = 2000
_OFF = ("0", "false", "no", "off")
_ASKER = {"level": None, "voice": False}
LAST_WRITTEN: dict = {}

TOOL = {
    "type": "function",
    "function": {
        "name": NAME,
        "description": (
            "Make an INVENTED practice deal package (never a real property) in a new documents folder <name>-INVENTED: an offering "
            "memo PDF, a rent roll + T-12 spreadsheet, a loan term sheet PDF and, if chosen, a scanned page with no text; it also writes two fill_template practice templates (an underwriting summary .xlsx and an IC memo .docx) into a Practice-templates-INVENTED folder. Chosen gaps "
            "are planted for practice: roof_warranty (no roof warranty anywhere), scanned_page (one page is a scan), "
            "memo_overstates_occupancy, memo_overstates_rent (the memo claims more than the rent roll shows). Use it when the User asks "
            "for a practice, sample, demo or made-up deal. Home mode only; works only for the identified User."),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The invented property's name"},
                "units": {"type": "integer", "description": "Number of apartments (default 24)"},
                "price": {"type": "number", "description": "Asking price in dollars (default about 400,000 a unit)"},
                "city": {"type": "string", "description": "An invented or plain place name (optional)"},
                "avg_rent": {"type": "number", "description": "Average monthly rent per unit (default 2750)"},
                "occupancy_pct": {"type": "number", "description": "Real occupancy in percent (default 92)"},
                "ltv_pct": {"type": "number", "description": "Loan to value in percent (default 65)"},
                "rate_pct": {"type": "number", "description": "Loan interest rate in percent (default 5.75)"},
                "gaps": {"type": "array", "items": {"type": "string", "enum": list(GAPS)},
                         "description": "The gaps to plant (default roof_warranty, scanned_page, memo_overstates_occupancy)"},
            },
            "required": ["name"],
        },
    },
}
GLOSS = "make_practice_deal (an INVENTED practice deal package for practice and demos; Home only)"


# ------------------------------------------------------------------------------------------------------ switches, who, mode
def on(env=None) -> bool:
    e = os.environ if env is None else env
    raw = e.get(SWITCH_ENV)
    return raw is None or str(raw).strip() == "" or str(raw).strip().lower() not in _OFF


def _home_mode() -> bool:
    """True only in Home with the state readable (Office, or a state that cannot be read: False)."""
    try:
        from . import tool_gate_call
        mode, _doc, readable = tool_gate_call.state()
        return bool(readable) and str(mode).lower() != "office"
    except Exception:  # noqa: BLE001
        return False


def tools() -> list:
    return [TOOL] if on() and _home_mode() else []


def handles(name: str) -> bool:
    return on() and str(name or "") == NAME


def note_asker(level, user_voice) -> None:
    _ASKER["level"], _ASKER["voice"] = level, bool(user_voice)


def _is_user() -> bool:
    from . import job_trust
    return job_trust.on() or (_ASKER["level"] in USER_LEVELS and bool(_ASKER["voice"]))


def take_written() -> dict:
    d = dict(LAST_WRITTEN)
    LAST_WRITTEN.clear()
    return d


# ------------------------------------------------------------------------------------------------------ the numbers (code only)
def _num(args, key, default, lo, hi) -> float:
    try:
        v = float(args.get(key, default))
    except (TypeError, ValueError):
        v = float(default)
    if not math.isfinite(v):
        v = float(default)
    return min(hi, max(lo, v))


def _money(v: float) -> str:
    return "${:,.0f}".format(round(v))


def _pct(v: float, nd: int = 2) -> str:
    return ("{:.%df}%%" % nd).format(v)


def plan(args: dict) -> dict:
    """Every figure of the package, worked out once. Deterministic for the same spec (the seed is the spec)."""
    a = args if isinstance(args, dict) else {}
    name = re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 '&-]", " ", str(a.get("name") or ""))).strip()[:40] or "Practice Court"
    units = int(_num(a, "units", 24, 4, MAX_UNITS))
    avg_rent = _num(a, "avg_rent", 2750, 300, 50000)
    price = _num(a, "price", units * 400000, 100000, 2e9)
    occ = _num(a, "occupancy_pct", 92, 40, 100)
    ltv = _num(a, "ltv_pct", 65, 10, 90)
    rate = _num(a, "rate_pct", 5.75, 0.5, 20)
    city = re.sub(r"[^A-Za-z0-9 ,.'-]", " ", str(a.get("city") or "")).strip()[:40] or "Lakeside (invented)"
    raw_gaps = a.get("gaps")
    gaps = [g for g in (raw_gaps if isinstance(raw_gaps, list) else DEFAULT_GAPS) if g in GAPS]
    gaps = list(dict.fromkeys(gaps))
    rng = random.Random(json.dumps([name, units, avg_rent, price, occ, ltv, rate, city, gaps]))

    rows = []
    vacant_n = min(units - 1, max(0, round(units * (1 - occ / 100.0))))
    vacant = set(rng.sample(range(units), vacant_n)) if vacant_n else set()
    for i in range(units):
        floor, num = 1 + i // 8, 1 + i % 8
        two = (i % 3 == 0)
        rent = round(avg_rent * (1.12 if two else 0.94) * rng.uniform(0.95, 1.05) / 25.0) * 25
        rows.append({"unit": str(floor * 100 + num), "type": "2 bed / 2 bath" if two else "1 bed / 1 bath",
                     "sqft": 1050 if two else 760, "status": "Vacant" if i in vacant else "Occupied",
                     "rent": 0 if i in vacant else rent, "market": rent})
    occupied = units - len(vacant)
    monthly = sum(r["rent"] for r in rows)
    annual_rent = monthly * 12
    other = units * 25 * 12
    egi = annual_rent + other
    exp = {"Real estate taxes": round(price * 0.011), "Insurance": units * 600, "Repairs and maintenance": units * 700,
           "Utilities": units * 900, "Payroll": units * 1000, "Management (4% of income)": round(egi * 0.04)}
    total_exp = sum(exp.values())
    noi = egi - total_exp
    loan = round(price * ltv / 100.0, -3)
    r = rate / 100.0 / 12
    pay = loan * r / (1 - (1 + r) ** -360)
    ads = pay * 12
    dscr = noi / ads if ads else 0.0

    memo_occ, memo_rent = occupied, annual_rent
    if "memo_overstates_occupancy" in gaps and vacant:
        memo_occ = occupied + 1
        memo_rent += max(rw["market"] for rw in rows if rw["status"] == "Vacant") * 12
    if "memo_overstates_rent" in gaps:
        memo_rent = round(memo_rent * 1.05, -2)
    memo_noi = noi + (memo_rent - annual_rent) - round((memo_rent - annual_rent) * 0.04)
    memo_dscr = memo_noi / ads if ads else 0.0
    return {"name": name, "city": city, "units": units, "price": price, "occ_pct": occ, "ltv": ltv, "rate": rate, "gaps": gaps,
            "rows": rows, "occupied": occupied, "monthly": monthly, "annual_rent": annual_rent, "other": other, "egi": egi,
            "exp": exp, "total_exp": total_exp, "noi": noi, "cap": noi / price * 100, "loan": loan, "pay": pay, "ads": ads,
            "dscr": dscr, "memo_occ": memo_occ, "memo_rent": memo_rent, "memo_noi": memo_noi, "memo_cap": memo_noi / price * 100,
            "memo_dscr": memo_dscr, "covenant": 1.20, "year": datetime.date.today().year}


# ------------------------------------------------------------------------------------------------------ a plain PDF, stdlib only
def _pdf_text(s: str) -> bytes:
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _wrap(line: str, width: int = 92) -> list:
    out, cur = [], ""
    for w in line.split(" "):
        if len(cur) + len(w) + 1 > width and cur:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
    return out + [cur]


def pdf_bytes(pages: list, images: list | None = None) -> bytes:
    """pages: a list of pages, each a list of text lines (a line starting '# ' is a heading). images: (jpeg bytes, w, h) pages with
    NO text layer, added after the text pages. Every text page carries the INVENTED stamp at its top and foot."""
    objs: list = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    pages_id = len(objs) + 1
    objs.append(b"")                                      # the Pages object, filled in below
    kids = []
    n_pages = len(pages) + len(images or [])
    for pno, lines in enumerate(pages, 1):
        ops = [b"BT /F2 8 Tf 54 770 Td (" + _pdf_text(STAMP) + b") Tj ET"]
        y = 740
        for raw in lines:
            head = raw.startswith("# ")
            for part in _wrap(raw[2:] if head else raw):
                if y < 70:
                    break
                ops.append(b"BT /F%d %d Tf 54 %d Td (" % (2 if head else 1, 13 if head else 10, y) + _pdf_text(part) + b") Tj ET")
                y -= 20 if head else 14
        ops.append(b"BT /F2 8 Tf 54 40 Td (" + _pdf_text("%s  -  page %d of %d" % (STAMP, pno, n_pages)) + b") Tj ET")
        stream = b"\n".join(ops)
        cid = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> "
                        b"/Contents %d 0 R >>" % (pages_id, font, bold, cid)))
    for jpeg, w, h in images or []:
        img = add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 "
                  b"/Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(jpeg)) + jpeg + b"\nendstream")
        draw = b"q 612 0 0 792 0 0 cm /Im1 Do Q"
        cid = add(b"<< /Length %d >>\nstream\n" % len(draw) + draw + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] /Resources << /XObject << /Im1 %d 0 R >> >> "
                        b"/Contents %d 0 R >>" % (pages_id, img, cid)))
    objs[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    info = add(b"<< /Title (" + _pdf_text(STAMP) + b") /Producer (practice_deal) >>")
    catalog = add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, body in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for o in offs:
        out.write(b"%010d 00000 n \n" % o)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, catalog, info, xref))
    return out.getvalue()


def scanned_page_jpeg(lines: list) -> tuple | None:
    """A grey, slightly turned 'scan' of a typed notice (no text layer). None when the picture library is not there."""
    try:
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except Exception:  # noqa: BLE001
        return None
    w, h = 1275, 1650
    im = Image.new("L", (w, h), 236)
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=30)
    except Exception:  # noqa: BLE001 - an older picture library: its small bitmap font
        font = ImageFont.load_default()
    y = 140
    for ln in lines:
        d.text((110, y), ln, fill=40, font=font)
        y += 52
    im = im.rotate(0.8, fillcolor=236).filter(ImageFilter.GaussianBlur(0.8))
    rng = random.Random(len(lines))
    px = im.load()
    for _ in range(9000):
        x, yy = rng.randrange(w), rng.randrange(h)
        px[x, yy] = max(0, px[x, yy] - rng.randrange(40, 90))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=70)
    return b.getvalue(), w, h


# ------------------------------------------------------------------------------------------------------ a plain .xlsx, stdlib only
def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref: str, v) -> str:
    """v: str (inline text), a number, or ('=FORMULA', stored value)."""
    if isinstance(v, tuple):
        return '<c r="%s"><f>%s</f><v>%s</v></c>' % (ref, _xml(v[0].lstrip("=")), _fmtnum(v[1]))
    if isinstance(v, (int, float)):
        return '<c r="%s"><v>%s</v></c>' % (ref, _fmtnum(v))
    return '<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, _xml(str(v)))


def _fmtnum(v) -> str:
    v = float(v)
    return str(int(v)) if v == int(v) and abs(v) < 1e15 else repr(round(v, 10))


def _sheet_xml(rows: list) -> str:
    body = []
    for ri, row in enumerate(rows, 1):
        cells = "".join(_cell("%s%d" % (_col(ci), ri), v) for ci, v in enumerate(row) if v is not None and v != "")
        body.append('<row r="%d">%s</row>' % (ri, cells))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>' % "".join(body))


def xlsx_bytes(sheets: list, title: str) -> bytes:
    """sheets: [(name, rows)]. Stored formula values are the code's own, so a reader sees agreeing totals."""
    ns = "http://schemas.openxmlformats.org"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="%s/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '%s<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>'
                   % (ns, "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-'
                                  'officedocument.spreadsheetml.worksheet+xml"/>' % i for i in range(1, len(sheets) + 1))))
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="%s/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '<Relationship Id="rId2" Type="%s/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   '</Relationships>' % (ns, ns, ns))
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="%s/package/2006/metadata/'
                   'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title><dc:description>%s'
                   '</dc:description></cp:coreProperties>' % (ns, _xml(title), _xml(STAMP)))
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="%s/spreadsheetml/2006/main" '
                   'xmlns:r="%s/officeDocument/2006/relationships"><sheets>%s</sheets></workbook>'
                   % (ns, ns, "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_xml(n), i, i)
                                      for i, (n, _r) in enumerate(sheets, 1))))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s/package/2006/relationships">%s'
                   '</Relationships>' % (ns, "".join('<Relationship Id="rId%d" Type="%s/officeDocument/2006/relationships/worksheet" '
                                                    'Target="worksheets/sheet%d.xml"/>' % (i, ns, i) for i in range(1, len(sheets) + 1))))
        for i, (_n, rows) in enumerate(sheets, 1):
            z.writestr("xl/worksheets/sheet%d.xml" % i, _sheet_xml(rows))
    return b.getvalue()


# ------------------------------------------------------------------------------------------------------ the package
def _memo(p: dict) -> list:
    roof = ("The roof was replaced in %d. No roof warranty was provided by the seller, and no warranty document is part of this "
            "package." % (p["year"] - 6)) if "roof_warranty" in p["gaps"] else \
        ("The roof was replaced in %d with a 20-year manufacturer warranty expiring June 30, %d (warranty certificate on file with the "
         "seller)." % (p["year"] - 6, p["year"] + 14))
    scan = (" A roof inspection notice from the city is included as a scanned page." if "scanned_page" in p["gaps"] else "")
    return [
        ["# %s" % p["name"], "Offering memorandum", "%d apartments, %s" % (p["units"], p["city"]),
         "Asking price: %s" % _money(p["price"]), "", "Offered by an invented brokerage for practice only."],
        ["# Investment summary",
         "Units: %d. Occupied: %d of %d (%s)." % (p["units"], p["memo_occ"], p["units"], _pct(p["memo_occ"] / p["units"] * 100, 1)),
         "In-place annual rent: %s." % _money(p["memo_rent"]),
         "Broker net operating income (NOI): %s." % _money(p["memo_noi"]),
         "Cap rate at the asking price: %s." % _pct(p["memo_cap"]),
         "Debt service coverage on the proposed loan: %.2fx." % p["memo_dscr"],
         "", "The property is offered free and clear of existing debt."],
        ["# Property condition", roof + scan,
         "Building systems: gas boilers (%d), individual electric water heaters, on-site laundry." % (p["year"] - 11),
         "Parking: %d surface spaces." % round(p["units"] * 1.2)],
        ["# Rent roll summary (broker)", "Average in-place monthly rent per occupied unit: %s." % _money(
            p["memo_rent"] / 12 / max(1, p["memo_occ"])),
         "The full rent roll and trailing twelve months (T-12) statement are in the spreadsheet of this package.",
         "Figures in this memorandum are the broker's and were not audited."],
    ]


def _term_sheet(p: dict) -> list:
    return [["# Senior acquisition loan - term sheet", "Borrower: an invented buyer entity for %s." % p["name"],
             "Loan amount: %s (%s loan to value on the %s price)." % (_money(p["loan"]), _pct(p["ltv"], 0), _money(p["price"])),
             "Interest rate: %s fixed. Amortization: 30 years. Term: 10 years." % _pct(p["rate"]),
             "Monthly payment: %s. Annual debt service: %s." % ("${:,.2f}".format(p["pay"]), "${:,.2f}".format(p["ads"])),
             "Covenant: debt service coverage ratio (DSCR) of at least %.2fx on the trailing twelve months' NOI, tested yearly."
             % p["covenant"],
             "Reserves: replacement reserve of $300 per unit per year.",
             "Conditions: a satisfactory property condition report, including the roof, and a certified rent roll.",
             "", "This term sheet is not a commitment to lend."]]


def _workbook(p: dict) -> list:
    rr = [[STAMP], ["Rent roll - %s" % p["name"]], ["Unit", "Type", "Sq ft", "Status", "Monthly rent", "Annual rent"]]
    first = len(rr) + 1
    for r in p["rows"]:
        n = len(rr) + 1
        rr.append([r["unit"], r["type"], r["sqft"], r["status"], r["rent"], ("=E%d*12" % n, r["rent"] * 12)])
    last = len(rr)
    rr.append(["Total", "", "", ('=COUNTIF(D%d:D%d,"Occupied")' % (first, last), p["occupied"]),
               ("=SUM(E%d:E%d)" % (first, last), p["monthly"]), ("=SUM(F%d:F%d)" % (first, last), p["annual_rent"])])
    rr.append(["Occupied units", "", "", p["occupied"]])
    rr.append(["Occupancy", "", "", ("=%d/%d" % (p["occupied"], p["units"]), p["occupied"] / p["units"])])
    months = ["Month %d" % i for i in range(1, 13)]
    t = [[STAMP], ["Trailing twelve months (T-12) - %s" % p["name"]], ["Line"] + months + ["Total"]]

    def line(label, monthly_v):
        n = len(t) + 1
        t.append([label] + [monthly_v] * 12 + [("=SUM(B%d:M%d)" % (n, n), monthly_v * 12)])
        return n
    r_rent = line("Rental income", p["annual_rent"] / 12)
    r_oth = line("Other income", p["other"] / 12)
    n = len(t) + 1
    t.append(["Effective gross income"] + [("=%s%d+%s%d" % (_col(c), r_rent, _col(c), r_oth), p["egi"] / 12) for c in range(1, 13)]
             + [("=SUM(B%d:M%d)" % (n, n), p["egi"])])
    r_egi = n
    exp_rows = [line(k, v / 12) for k, v in p["exp"].items()]
    n = len(t) + 1
    t.append(["Total operating expenses"] + [("=SUM(%s%d:%s%d)" % (_col(c), exp_rows[0], _col(c), exp_rows[-1]), p["total_exp"] / 12)
                                             for c in range(1, 13)] + [("=SUM(B%d:M%d)" % (n, n), p["total_exp"])])
    r_tx = n
    n = len(t) + 1
    t.append(["Net operating income"] + [("=%s%d-%s%d" % (_col(c), r_egi, _col(c), r_tx), p["noi"] / 12) for c in range(1, 13)]
             + [("=SUM(B%d:M%d)" % (n, n), p["noi"])])
    return [("Rent_Roll", rr), ("T12_Statement", t)]


def _scan_lines(p: dict) -> list:
    return ["CITY BUILDING DEPARTMENT - ROOF INSPECTION NOTICE", "(INVENTED - PRACTICE DEAL - NOT A REAL NOTICE)", "",
            "Property: %s, %s" % (p["name"], p["city"]), "Inspection date: March 4, %d" % (p["year"] - 1), "",
            "Finding: membrane worn at the north parapet; two ponding areas.",
            "Estimated remaining useful life of the roof: 3 to 5 years.",
            "Action: repair the parapet flashing within 90 days.", "", "Inspector no. 4471 (invented)"]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "practice"


def _free_folder(root: Path, base: str) -> Path:
    for i in range(1, 100):
        p = root / (base if i == 1 else "%s-%d" % (base, i))
        if not p.exists():
            return p
    raise FileExistsError("no free folder name for %s" % base)


def _write_new(path: Path, data: bytes) -> None:
    with open(path, "xb") as f:                          # never over an existing file
        f.write(data)


def make(args: dict, *, docs_root: Path | None = None, key_root: Path | None = None) -> dict:
    """Write the package; returns {folder, files, gaps, skipped, key}. Raises on a write failure (the caller says it)."""
    p = plan(args)
    root = Path(docs_root) if docs_root is not None else default_docs_dir()
    folder = _free_folder(root, re.sub(r"\s+", "-", p["name"]) + "-INVENTED")
    folder.mkdir(parents=False, exist_ok=False)
    s = _slug(p["name"])
    files, skipped = [], []
    _write_new(folder / ("01_offering_memo_%s_invented.pdf" % s), pdf_bytes(_memo(p)))
    files.append("01_offering_memo_%s_invented.pdf" % s)
    _write_new(folder / ("02_rent_roll_and_t12_%s_invented.xlsx" % s), xlsx_bytes(_workbook(p), "%s - %s" % (p["name"], STAMP)))
    files.append("02_rent_roll_and_t12_%s_invented.xlsx" % s)
    _write_new(folder / ("03_loan_term_sheet_%s_invented.pdf" % s), pdf_bytes(_term_sheet(p)))
    files.append("03_loan_term_sheet_%s_invented.pdf" % s)
    if "scanned_page" in p["gaps"]:
        img = scanned_page_jpeg(_scan_lines(p))
        if img is None:
            skipped.append("the scanned page (the picture library is not on this computer)")
        else:
            _write_new(folder / ("04_scanned_roof_inspection_notice_%s_invented.pdf" % s), pdf_bytes([], [img]))
            files.append("04_scanned_roof_inspection_notice_%s_invented.pdf" % s)
    key = {"stamp": STAMP, "folder": str(folder), "files": files, "gaps": p["gaps"],
           "truth": {"units": p["units"], "occupied": p["occupied"], "annual_rent": p["annual_rent"], "noi": round(p["noi"], 2),
                     "cap_rate_pct": round(p["cap"], 4), "loan": p["loan"], "annual_debt_service": round(p["ads"], 2),
                     "dscr": round(p["dscr"], 4), "covenant": p["covenant"]},
           "memo_claims": {"occupied": p["memo_occ"], "annual_rent": p["memo_rent"], "noi": round(p["memo_noi"], 2),
                           "dscr": round(p["memo_dscr"], 4)}}
    templates = write_templates(root)
    kdir = Path(key_root) if key_root is not None else Path(HOME) / "practice-deals"
    kdir.mkdir(parents=True, exist_ok=True)
    kpath = kdir / (folder.name + ".key.json")
    _write_new(kpath, json.dumps(key, indent=1).encode("utf-8"))
    os.chmod(kpath, 0o600)
    return {"folder": folder, "files": files, "gaps": p["gaps"], "skipped": skipped, "key": kpath, "plan": p,
            "templates": templates}


# ------------------------------------------------------------------------------------------------------ practice templates
TEMPLATE_FOLDER = "Practice-templates-INVENTED"
UW_FIELDS = (("Deal name", "deal_name"), ("City", "city"), ("Units", "units"), ("Occupied units (rent roll)", "occupied_units"),
             ("Asking price", "price"), ("Annual rent (rent roll)", "annual_rent"), ("Effective gross income", "egi"),
             ("Total operating expenses", "total_expenses"), ("Net operating income (T-12)", "noi"),
             ("Cap rate on the asking price", "cap_rate"), ("Loan amount", "loan"), ("Annual debt service", "debt_service"),
             ("DSCR", "dscr"), ("Lender's DSCR covenant", "covenant"))
MEMO_SECTIONS = (("Recommendation", "recommendation"), ("Property and the ask", "property_summary"),
                 ("Income and expenses", "income_summary"), ("Financing", "financing_summary"),
                 ("Gaps and what is not stated", "gaps_not_stated"), ("Risks", "risks"))


def underwriting_template_xlsx() -> bytes:
    """An underwriting summary: label in column A, a {{placeholder}} alone in column B (typed: a number goes in as a number)."""
    rows = [[STAMP], ["Underwriting summary (practice template)"], ["Line", "Value"]]
    rows += [[label, "{{%s}}" % key] for label, key in UW_FIELDS]
    return xlsx_bytes([("Underwriting", rows)], "Underwriting summary template - " + STAMP)


def _w_para(text: str) -> str:
    return '<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % _xml(text)


def ic_memo_template_docx() -> bytes:
    """An investment committee memo (.docx): a title line and one {{placeholder}} paragraph under each heading."""
    ns = "http://schemas.openxmlformats.org"
    paras = [STAMP, "INVESTMENT COMMITTEE MEMO - {{deal_name}} ({{city}})", "Date: {{memo_date}}    Prepared for: {{prepared_for}}"]
    for head, key in MEMO_SECTIONS:
        paras += [head, "{{%s}}" % key]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="%s/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>' % ns)
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="%s/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '<Relationship Id="rId2" Type="%s/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   '</Relationships>' % (ns, ns, ns))
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="%s/package/2006/metadata/'
                   'core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>IC memo template</dc:title><dc:description>%s'
                   '</dc:description></cp:coreProperties>' % (ns, _xml(STAMP)))
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="%s/wordprocessingml/2006/main">'
                   '<w:body>%s</w:body></w:document>' % (ns, "".join(_w_para(t) for t in paras)))
    return b.getvalue()


def write_templates(docs_root: Path | None = None) -> list:
    """Write the two practice templates into <documents>/Practice-templates-INVENTED/ (once; an existing file is left alone).
    Returns the relative names ('Practice-templates-INVENTED/<file>') fill_template reads from the documents folder."""
    root = Path(docs_root) if docs_root is not None else default_docs_dir()
    folder = root / TEMPLATE_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for fname, data in (("underwriting_summary_template_invented.xlsx", underwriting_template_xlsx()),
                        ("ic_memo_template_invented.docx", ic_memo_template_docx())):
        try:
            _write_new(folder / fname, data)
        except FileExistsError:
            pass
        out.append("%s/%s" % (TEMPLATE_FOLDER, fname))
    return out


_GAP_WORDS = {"roof_warranty": "no roof warranty anywhere", "scanned_page": "one page is a scan with no text",
              "memo_overstates_occupancy": "the memo claims one more occupied unit than the rent roll",
              "memo_overstates_rent": "the memo claims about 5 percent more rent than the rent roll"}


def run(name: str, args: dict, *, docs_root: Path | None = None, key_root: Path | None = None) -> str:
    """One call. Never raises."""
    LAST_WRITTEN.clear()
    if not on():
        return "make_practice_deal is switched off here."
    if not _is_user():
        return "NOT DONE: only the identified User may make a practice deal."
    if not _home_mode():
        return ("NOT DONE: practice deals are made in Home mode only, so they never mix with a client's open documents. Switch to "
                "Home, then ask again.")
    try:
        got = make(args if isinstance(args, dict) else {}, docs_root=docs_root, key_root=key_root)
    except Exception as exc:  # noqa: BLE001
        return cap_tool_output("NOT DONE: the practice deal could not be written (%s)." % (str(exc)[:160] or type(exc).__name__), MAX_RESULT_CHARS)
    LAST_WRITTEN.update(folder=str(got["folder"]), files=list(got["files"]))
    gaps = "; ".join(_GAP_WORDS[g] for g in got["gaps"]) or "none"
    return cap_tool_output(
        "Made an INVENTED practice deal in the documents folder %s: %s. Planted gaps: %s.%s Two practice templates to fill with "
        "fill_template (names relative to the documents folder): %s. The answer key is kept outside the "
        "documents folders. Every file is marked INVENTED; it is not a real property." % (
            got["folder"].name, ", ".join(got["files"]), gaps,
            (" Skipped: %s." % "; ".join(got["skipped"])) if got["skipped"] else "", ", ".join(got["templates"])), MAX_RESULT_CHARS)
