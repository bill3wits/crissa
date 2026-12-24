"""b30 23 Dec item 2: a workbook's 1904 date flag is honoured; an elapsed [h]:mm cell reads as hours:minutes, not a date."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import local_docs  # noqa: E402

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _book(path: Path, rows_xml: str, pr: str = "") -> None:
    styles = ('<?xml version="1.0"?><styleSheet xmlns="%s"><numFmts count="2"><numFmt numFmtId="170" formatCode="[h]:mm"/>'
              '<numFmt numFmtId="171" formatCode="[hh]:mm:ss"/></numFmts>'
              '<cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="170"/><xf numFmtId="171"/></cellXfs>'
              '</styleSheet>' % NS)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<?xml version="1.0"?><workbook xmlns="%s" xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships">%s<sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>'
                   % (NS, pr))
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Id="rId1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/styles.xml", styles)
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>'
                   % (NS, rows_xml))


ROW = '<row r="1"><c r="A1" s="1"><v>44927</v></c></row>'


def test_1900_system_unchanged(tmp_path):
    p = tmp_path / "a.xlsx"
    _book(p, ROW)
    assert "2023-01-01" in local_docs.read_xlsx(p)[0]


def test_1904_flag_honoured(tmp_path):
    p = tmp_path / "b.xlsx"
    _book(p, ROW, '<workbookPr date1904="1"/>')
    text = local_docs.read_xlsx(p)[0]
    assert "2027-01-02" in text and "2023-01-01" not in text   # 44927 days after 1904-01-01


def test_1904_flag_false_values(tmp_path):
    p = tmp_path / "c.xlsx"
    _book(p, ROW, '<workbookPr date1904="0"/>')
    assert "2023-01-01" in local_docs.read_xlsx(p)[0]


def test_elapsed_cells_read_as_hours_minutes(tmp_path):
    p = tmp_path / "d.xlsx"
    _book(p, '<row r="1"><c r="A1" s="2"><v>1.5</v></c><c r="B1" s="3"><v>2.0104166666666665</v></c>'
             '<c r="C1" s="2"><v>0.0208333333333333</v></c></row>')
    text = local_docs.read_xlsx(p)[0]
    assert "36:00" in text
    assert "48:15" in text          # [hh]:mm:ss still hours and minutes
    assert "0:30" in text
    assert "1899" not in text and "1900" not in text
