"""What the module fetches from the web, and nothing else: the public repos' tags and files at a tag, the camera
vendor's public pages, and (embed.py) the model files at install. Every call goes through the egress switch
(lib/crissa_egress.urlopen: refused while kill-search is on). Sizes are capped; a tarball is unpacked by hand so no
member may write outside its folder; nothing here runs anything it fetched.
"""
from __future__ import annotations

import io
import json
import re
import tarfile
from html.parser import HTMLParser
from pathlib import Path

from ._shared import shared

UA = "Crissa-knowledge/1 (+local index of public documentation; one request per page)"
MAX_PAGE = 4 * 1024 * 1024
MAX_TAR = 200 * 1024 * 1024
MAX_MEMBER = 2 * 1024 * 1024
TEXT_EXT = (".md", ".mdx", ".txt", ".rst", ".json", ".yaml", ".yml")
SKIP_PARTS = ("tests/", "test/", "node_modules/", ".git/", "__pycache__/", "venv/", ".venv/")


class Refused(Exception):
    """A fetch the switch, a size cap or the server refused: said, never raised past the source."""


def get(url: str, what: str, *, timeout: float = 30.0, max_bytes: int = MAX_PAGE, headers: dict | None = None) -> bytes:
    import urllib.request
    E = shared("crissa_egress")
    try:
        E.check(url, what)
    except OSError as e:                      # kill-search is on: said to the source, never raised past it
        raise Refused(str(e)) from None
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA, "Accept": "*/*"}, **(headers or {})))
    try:
        with E.urlopen(req, timeout, what) as r:
            out = bytearray()
            while True:
                b = r.read(1 << 16)
                if not b:
                    break
                out += b
                if len(out) > max_bytes:
                    raise Refused("%s: larger than %d bytes" % (url, max_bytes))
            return bytes(out)
    except Refused:
        raise
    except Exception as e:  # noqa: BLE001
        raise Refused("%s: %s: %s" % (what, type(e).__name__, str(e)[:160])) from None


def github_repo(url: str) -> tuple[str, str] | None:
    m = re.match(r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", str(url or "").strip())
    return (m.group(1), m.group(2)) if m else None


def github_tags(repo_url: str, what: str = "the release tags") -> list[str]:
    """The repo's tag names, newest first (the API's order). One request."""
    o = github_repo(repo_url)
    if not o:
        raise Refused("%s is not a github repository address" % repo_url)
    raw = get("https://api.github.com/repos/%s/%s/tags?per_page=50" % o, what, timeout=20.0,
              headers={"Accept": "application/vnd.github+json"})
    try:
        rows = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise Refused("the tags answer is not JSON") from None
    return [str(r.get("name")) for r in rows if isinstance(r, dict) and r.get("name")]


def github_tarball(repo_url: str, tag: str, what: str = "the release files") -> bytes:
    o = github_repo(repo_url)
    if not o:
        raise Refused("%s is not a github repository address" % repo_url)
    return get("https://codeload.github.com/%s/%s/tar.gz/refs/tags/%s" % (o[0], o[1], tag), what, timeout=120.0,
               max_bytes=MAX_TAR)


def safe_member(m: tarfile.TarInfo) -> bool:
    if not m.isfile() or m.size > MAX_MEMBER or m.size == 0:
        return False
    parts = Path(m.name).parts
    if not parts or any(p in ("..", "") for p in parts) or Path(m.name).is_absolute():
        return False
    return True


def extract_text(tar_bytes: bytes, dest: Path, *, exts=TEXT_EXT, skip_parts=SKIP_PARTS, strip_top: bool = True,
                 max_total: int = 50 * 1024 * 1024) -> list[Path]:
    """Write the archive's text files under dest (the top folder dropped), regular files only, inside dest only.
    Returns the paths written; dest is emptied first so a file gone from the tag is gone here."""
    dest = Path(dest)
    if dest.exists():
        for p in sorted(dest.rglob("*"), reverse=True):
            if p.is_file() or p.is_symlink():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    total = 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for m in tf:
            if not safe_member(m):
                continue
            rel = Path(*Path(m.name).parts[1:]) if strip_top and len(Path(m.name).parts) > 1 else Path(m.name)
            s = rel.as_posix()
            if not s.lower().endswith(tuple(exts)) or any(k in s for k in skip_parts):
                continue
            target = (dest / rel).resolve()
            if dest.resolve() not in target.parents:
                continue
            f = tf.extractfile(m)
            if f is None:
                continue
            data = f.read()
            total += len(data)
            if total > max_total:
                break
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            out.append(target)
    return out


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.parts, self.skip, self.in_title = "", [], 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section", "article"):
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3", "h4"):
            self.parts.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in ("h1", "h2", "h3", "h4", "p", "li"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_text(raw: bytes | str) -> tuple[str, str]:
    """(title, text) of a page: scripts, styles and chrome dropped, headings kept as markdown headings."""
    s = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    p = _Text()
    try:
        p.feed(s)
    except Exception:  # noqa: BLE001  a broken page is still text
        pass
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return " ".join(p.title.split())[:200], text


def page(url: str, what: str) -> dict:
    """One public page as a document: {"ref": url, "title", "text"}."""
    raw = get(url, what)
    title, text = html_text(raw)
    return {"ref": url, "title": title or url, "text": text}
