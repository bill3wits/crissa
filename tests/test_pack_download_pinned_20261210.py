"""b28 A2 (R1-R3): a pack download is PINNED (tag + sha256 of the release asset, written into config/knowledge-release.json
by the release build), the sha is checked BEFORE anything is unpacked, and the tools pack lands as DATA: only its
tool.json manifests are copied into <state home>/tools.d, validated, atomically, with a record. Krew (code) unpacks under
the same pin and nothing runs its installer. The GitHub call is a fake; no network, no real home, no unit."""
from __future__ import annotations

import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_pack_download as dl  # noqa: E402

GOOD = ("recall", "todo", "web_search")


class _Resp:
    def __init__(self, data: bytes, status: int = 200):
        self._data, self.status, self.headers = data, status, {}

    def read(self, n=-1):
        if n is None or n < 0:
            out, self._data = self._data, b""
            return out
        out, self._data = self._data[:n], self._data[n:]
        return out

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _add(tar, name, payload: bytes):
    info = tarfile.TarInfo(name)
    info.size = len(payload)
    tar.addfile(info, io.BytesIO(payload))


def _pack(extra=None, top="crissa-tools-1.0.26", good=GOOD, installer=True) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for i in good:
            _add(tar, f"{top}/modules/tools/{i}/tool.json", (ROOT / "modules" / "tools" / i / "tool.json").read_bytes())
        if installer:
            _add(tar, f"{top}/install.sh", b"#!/bin/sh\necho SHOULD NEVER RUN\n")
        for name, payload in (extra or {}).items():
            _add(tar, name.replace("TOP", top), payload)
    return buf.getvalue()


def _kit(tmp_path, blob, tag="v1.0.26", pack="tools", sha=None, pins=True):
    kit = tmp_path / "kit"
    (kit / "config").mkdir(parents=True, exist_ok=True)
    cfg = {"repos": {"crissa": "https://github.com/acme/crissa", "krew": "https://github.com/acme/krew"}}
    if pins:
        name = "crissa-tools" if pack == "tools" else "krew"
        cfg["packs"] = {pack: {"tag": tag, "asset": f"{name}-{tag.lstrip('v')}.tar.gz",
                               "sha256": sha or hashlib.sha256(blob).hexdigest()}}
    (kit / "config" / "knowledge-release.json").write_text(json.dumps(cfg), encoding="utf-8")
    return kit


def _opener(blob, seen, tag="v1.0.26", asset="crissa-tools-1.0.26.tar.gz", repo="acme/crissa-tools"):
    api = {"tag_name": tag,
           "tarball_url": f"https://api.github.com/repos/{repo}/tarball/{tag}",
           "assets": [{"name": asset + ".sha256", "browser_download_url": f"https://github.com/{repo}/releases/download/{tag}/{asset}.sha256"},
                      {"name": asset, "browser_download_url": f"https://github.com/{repo}/releases/download/{tag}/{asset}"}]}

    def open_(req, timeout=60):
        url = req.full_url
        seen.append(url)
        if "/releases/" in url and "/download/" not in url:
            return _Resp(json.dumps(api).encode())
        if url.endswith(".sha256"):
            raise AssertionError("the sidecar checksum must not be what the pin trusts")
        return _Resp(blob)
    return open_


def _fetch(tmp_path, blob, pack="tools", disk=lambda p: (1, 10**12), **kw):
    seen = []
    kit = _kit(tmp_path, blob, pack=pack, **{k: v for k, v in kw.items() if k in ("tag", "sha", "pins")})
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    out = dl.fetch(pack, home, opener=_opener(blob, seen, repo="acme/crissa-tools" if pack == "tools" else "acme/krew",
                                              asset=("crissa-tools-1.0.26.tar.gz" if pack == "tools" else "krew-1.0.26.tar.gz")),
                   disk=disk, root=kit, env={})
    return out, seen, home


def test_a_good_pin_installs_the_manifests_as_data(tmp_path):
    blob = _pack()
    out, seen, home = _fetch(tmp_path, blob)
    assert out["ok"] is True and out["created"] is True and out["starts"] is False
    assert out["manifests"] == sorted(GOOD) and out["skipped"] == []
    for i in GOOD:
        assert (home / "tools.d" / i / "tool.json").read_bytes() == (ROOT / "modules" / "tools" / i / "tool.json").read_bytes()
    rec = json.loads((home / "tools.d" / ".installed.json").read_text())
    assert rec["tag"] == "v1.0.26" and rec["sha256"] == hashlib.sha256(blob).hexdigest()
    assert rec["ids"] == sorted(GOOD) and rec["at"]
    assert not list((home / "tools.d").rglob("*.tmp*")) and not list((home / "tools.d").rglob(".*.tmp"))
    # the tag's own release was asked for, never "latest", never the auto-generated source archive
    assert all("/releases/latest" not in u and "/tarball/" not in u for u in seen), seen
    assert any(u.endswith("/releases/tags/v1.0.26") for u in seen)
    # nothing ran the pack's installer (the marker it would write is not there)
    assert "SHOULD NEVER RUN" not in json.dumps(out)
    assert out["line"].startswith("Crissa Tools v1.0.26 is in this install")


def test_a_wrong_sha_refuses_and_unpacks_nothing(tmp_path):
    blob = _pack()
    out, seen, home = _fetch(tmp_path, blob, sha="0" * 64)
    assert out["ok"] is False and "does not match" in out["error"] and out["starts"] is False
    assert not (home / "packs").exists() and not (home / "tools.d").exists()


def test_no_pin_refuses_in_one_plain_sentence_before_any_download(tmp_path):
    blob = _pack()
    out, seen, home = _fetch(tmp_path, blob, pins=False)
    assert out["ok"] is False
    assert out["error"] == "This kit has no pinned Crissa Tools release; nothing was downloaded."
    assert seen == [] and not (home / "packs").exists()
    # an old knowledge-release.json (repos only) and a pin for the other pack are the same case
    kit = _kit(tmp_path, blob, pack="krew")
    out2 = dl.fetch("tools", home, opener=lambda *a, **k: seen.append(a), root=kit, env={})
    assert out2["error"] == "This kit has no pinned Crissa Tools release; nothing was downloaded." and seen == []


def test_a_bad_manifest_is_skipped_and_named_the_rest_install(tmp_path):
    bad_schema = json.dumps({"schema": "crissa-tool/v0", "id": "badone"}).encode()
    wrong_id = (ROOT / "modules" / "tools" / "todo" / "tool.json").read_bytes()
    extra = {"TOP/modules/tools/badone/tool.json": bad_schema,
             "TOP/modules/tools/notjson/tool.json": b"{nope",
             "TOP/modules/tools/mismatch/tool.json": wrong_id,                    # id says todo, folder says mismatch
             "TOP/modules/tools/huge/tool.json": b" " * (dl.MANIFEST_CAP + 1),
             "TOP/modules/tools/Bad Name/tool.json": wrong_id}
    out, seen, home = _fetch(tmp_path, _pack(extra))
    assert out["ok"] is True and out["manifests"] == sorted(GOOD)
    skipped = {s["id"]: s["reason"] for s in out["skipped"]}
    assert set(skipped) == {"badone", "notjson", "mismatch", "huge", "Bad Name"}
    assert "schema" in skipped["badone"] and "does not match its folder" in skipped["mismatch"]
    assert "too large" in skipped["huge"] and "not a safe name" in skipped["Bad Name"]
    for i in skipped:
        assert not (home / "tools.d" / i).exists()
    assert "5 skipped" in out["line"]


def test_path_traversal_in_the_archive_is_refused_and_nothing_is_kept(tmp_path):
    blob = _pack({"../escape.txt": b"x", "TOP/../../escape2.txt": b"y"})
    out, seen, home = _fetch(tmp_path, blob)
    assert out["ok"] is False and "did not unpack" in out["error"]
    assert not list(tmp_path.rglob("escape*")), list(tmp_path.rglob("escape*"))      # nowhere, not even beside the stage
    assert not (home / "tools.d").exists()
    assert not (home / "packs" / "tools" / "v1.0.26").exists()


def test_the_same_tag_again_is_a_no_op_that_says_so(tmp_path):
    blob = _pack()
    out, seen, home = _fetch(tmp_path, blob)
    n = len(seen)
    kit = tmp_path / "kit"
    again = dl.fetch("tools", home, opener=lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")),
                     disk=lambda p: (1, 10**12), root=kit, env={})
    assert again["ok"] is True and again["created"] is False
    assert again["line"] == "Crissa Tools v1.0.26 is already in place. Nothing was changed or started."
    assert n == len(seen)


def test_a_full_disk_is_still_refused_before_the_file(tmp_path):
    blob = _pack()
    seen = []
    kit = _kit(tmp_path, blob)
    out = dl.fetch("tools", tmp_path / "home", opener=_opener(blob, seen), disk=lambda p: (94, 100), root=kit, env={})
    assert out["ok"] is False and "89" in out["error"]
    assert not any(u.endswith(".tar.gz") for u in seen)


def test_krew_is_unpacked_under_the_same_pin_and_only_the_command_is_shown(tmp_path):
    blob = _pack(top="krew-1.0.26", good=())
    out, seen, home = _fetch(tmp_path, blob, pack="krew")
    assert out["ok"] is True and out["starts"] is False
    assert (home / "packs" / "krew" / "v1.0.26" / "krew-1.0.26" / "install.sh").is_file()
    assert not (home / "tools.d").exists()                              # no manifest copying for code packs
    cmd = "bash " + str(home / "packs" / "krew" / "v1.0.26" / "krew-1.0.26" / "install.sh")
    assert out["command"] == cmd
    assert out["line"].endswith("To install it, run: " + cmd)
    bad, _, _ = _fetch(tmp_path / "x", blob, pack="krew", sha="1" * 64)
    assert bad["ok"] is False and "does not match" in bad["error"]
    nopin, s2, _ = _fetch(tmp_path / "y", blob, pack="krew", pins=False)
    assert nopin["error"] == "This kit has no pinned Krew release; nothing was downloaded." and s2 == []


def test_a_re_download_of_a_newer_tag_drops_the_ids_the_old_one_installed(tmp_path):
    out, seen, home = _fetch(tmp_path, _pack())
    blob2 = _pack(top="crissa-tools-1.0.27", good=("recall",))
    kit = _kit(tmp_path, blob2, tag="v1.0.27")
    out2 = dl.fetch("tools", home, opener=_opener(blob2, [], tag="v1.0.27", asset="crissa-tools-1.0.27.tar.gz"),
                    disk=lambda p: (1, 10**12), root=kit, env={})
    assert out2["ok"] is True and out2["manifests"] == ["recall"]
    assert (home / "tools.d" / "recall" / "tool.json").is_file()
    assert not (home / "tools.d" / "todo").exists() and not (home / "tools.d" / "web_search").exists()
    assert json.loads((home / "tools.d" / ".installed.json").read_text())["tag"] == "v1.0.27"


def test_a_pack_with_no_install_sh_but_a_krew_install_script_gets_that_command(tmp_path):
    """The published Krew has no install.sh: its real first step is scripts/krew-install.py init (12-10)."""
    import shlex
    blob = _pack(top="krew-1.0.26", good=(), installer=False, extra={"TOP/scripts/krew-install.py": b"print('SHOULD NEVER RUN')\n"})
    out, seen, home = _fetch(tmp_path, blob, pack="krew")
    folder = home / "packs" / "krew" / "v1.0.26" / "krew-1.0.26"
    want = "python3 %s init" % shlex.quote(str(folder / "scripts" / "krew-install.py"))
    assert out["ok"] is True and out["starts"] is False
    assert out["command"] == want
    assert out["line"].endswith("To install it, run: " + want) and "no install.sh" not in out["line"]


def test_install_sh_still_wins_and_a_pack_with_neither_says_so(tmp_path):
    import shlex
    d = tmp_path / "p"
    d.mkdir()
    assert dl._installer(d) == ""
    (d / "scripts").mkdir()
    (d / "scripts" / "krew-install.py").write_text("")
    assert dl._installer(d).startswith("python3 ")
    (d / "install.sh").write_text("")
    assert dl._installer(d) == "bash %s" % shlex.quote(str(d / "install.sh"))
    blob = _pack(top="krew-1.0.26", good=(), installer=False)
    out, seen, home = _fetch(tmp_path / "n", blob, pack="krew")
    assert out["command"] == "" and out["line"].endswith("It holds no install command.")
