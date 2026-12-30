"""A mail file (.eml) as a paper (b31 12-27, S103 mend 1). Standard library only (`email` with policy=default, `html.parser`): nothing is fetched,
nothing is run, nothing is written to disk.

What it gives, as the lines a reader unit is made of: the headers From / To / Cc / Date / Subject (each as `Name: value`), the text/plain body
(else the text/html body with its tags stripped), then one line per ATTACHMENT naming it with its type and size. An attachment is NOT opened here:
the job records each one as `attachment_not_opened` (a paper inside the mail that nobody read). A file that is no mail at all (no header the
mail format knows and no body) raises ValueError, which the reader's callers record as `unreadable`."""
from __future__ import annotations

import email
import email.policy
import html.parser
import os
from pathlib import Path

ENV = "CRISSA_READ_MAIL_FILES"      # 0 | 1, ships 0: a .eml is a kind the kit does not read (as before); 1 = this reader


def mail_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "on", "true", "yes")


MAIL_HEADERS = ("from", "to", "date", "subject", "mime-version", "received", "cc", "message-id")

HEADERS = ("From", "To", "Cc", "Date", "Subject")
BODY_CHARS = 60000


class _Strip(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        elif tag in ("p", "div", "tr", "li", "td", "th"):
            self.out.append("\n" if tag != "td" and tag != "th" else " ")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def _plain(html_text: str) -> str:
    p = _Strip()
    p.feed(html_text)
    p.close()
    lines = [" ".join(x.split()) for x in "".join(p.out).splitlines()]
    return "\n".join(x for x in lines if x)


def is_mail_bytes(raw: bytes) -> bool:
    """A mail by its bytes: text (no NUL byte, valid as text) whose top block holds at least two of the headers a mail has (From / To / Date /
    Subject / MIME-Version / Received ...). A program, an archive, an empty file or a text with no headers is not a mail."""
    head = raw[:16384]
    if not head.strip() or b"\x00" in head:
        return False
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = head.decode("latin-1")
            if sum(1 for ch in text if ord(ch) < 9 or 13 < ord(ch) < 32) > 0:
                return False
        except Exception:  # noqa: BLE001
            return False
    names = set()
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            break                                           # the top block ends at the first blank line
        if line[:1] in (" ", "\t"):
            continue                                        # a folded header line
        if line.startswith("From ") and not names:
            continue                                        # the mbox 'From ' line
        k, sep, _v = line.partition(":")
        if not sep or not k.strip() or " " in k.strip():
            return False
        names.add(k.strip().lower())
    return len(names & set(MAIL_HEADERS)) >= 2


def parse(path: Path):
    raw = Path(path).read_bytes()
    if not is_mail_bytes(raw):
        raise ValueError("not a mail: its bytes carry no mail headers")
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    return msg


def attachments(path: Path) -> list:
    """[(name, content type, size in bytes)] of every attachment, in the order they stand. Nothing is opened beyond the size of its bytes."""
    msg = parse(path)
    out = []
    for i, part in enumerate(msg.iter_attachments(), 1):
        try:
            size = len(part.get_payload(decode=True) or b"")
        except Exception:  # noqa: BLE001
            size = 0
        out.append((str(part.get_filename() or "attachment-%d" % i)[:120], part.get_content_type(), size))
    return out


def read_eml(path: Path, *, list_only: bool = False) -> tuple[str, dict]:
    path = Path(path)
    msg = parse(path)
    heads = [(h, str(msg[h]).strip()) for h in HEADERS if msg[h] is not None and str(msg[h]).strip()]
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if body_part is not None:
        try:
            raw = body_part.get_content()
        except Exception:  # noqa: BLE001
            raw = ""
        body = _plain(raw) if body_part.get_content_type() == "text/html" else str(raw).strip()
    atts = attachments(path)
    if not heads and not body and not atts:
        raise ValueError("not a readable mail")
    meta = {"format": "eml", "attachments": len(atts)}
    if list_only:
        return "Mail %s: %d header(s), %d attachment(s)." % (path.name, len(heads), len(atts)), meta
    lines = ["%s: %s" % (h, v) for h, v in heads]
    if body:
        lines.append("")
        lines.extend(body[:BODY_CHARS].splitlines())
    for name, ctype, size in atts:
        lines.append("Attachment (not opened): %s, %s, %d bytes" % (name, ctype, size))
    return "\n".join(lines), meta
