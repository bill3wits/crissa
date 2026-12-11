"""A10 step 5 (R6): PACKS is no longer the gate. The packs a kit offers for Download are the ones config/knowledge-release.json
`packs` names (each pin may carry `title`, `repo`, `kind`); the two known ids keep today's titles and repo names, so an old
pin file still works. Everything else (host list, tag + sha256 pin, size cap, disk gate, tar filter) is unchanged. A pack
that is not the tools pack is CODE: unpacked, its command shown, never run. No network, no real home, no unit."""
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
sys.path.insert(0, str(ROOT / "tests"))
import crissa_pack_download as dl  # noqa: E402
from test_pack_download_pinned_20261210 import _Resp, _add, _pack  # noqa: E402


def _sample(top="sample-1.0", installer=True):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        _add(tar, f"{top}/README.md", b"hello")
        if installer:
            _add(tar, f"{top}/install.sh", b"#!/bin/sh\necho SHOULD NEVER RUN\n")
    return buf.getvalue()


def _kit(tmp_path, packs):
    kit = tmp_path / "kit"
    (kit / "config").mkdir(parents=True, exist_ok=True)
    (kit / "config" / "knowledge-release.json").write_text(
        json.dumps({"repos": {"crissa": "https://github.com/acme/crissa"}, "packs": packs}), encoding="utf-8")
    return kit


def _opener(blob, repo, tag, asset, seen):
    api = {"tag_name": tag, "assets": [{"name": asset, "browser_download_url": f"https://github.com/{repo}/releases/download/{tag}/{asset}"}]}

    def open_(req, timeout=60):
        seen.append(req.full_url)
        return _Resp(json.dumps(api).encode()) if "/releases/" in req.full_url and "/download/" not in req.full_url else _Resp(blob)
    return open_


def _pin(blob, tag="v1.0", asset="sample-1.0.tar.gz", **more):
    return {"tag": tag, "asset": asset, "sha256": hashlib.sha256(blob).hexdigest(), **more}


def _fetch(tmp_path, pid, packs, blob, repo="acme/sample", tag="v1.0", asset="sample-1.0.tar.gz", env=None):
    seen = []
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    out = dl.fetch(pid, home, opener=_opener(blob, repo, tag, asset, seen), disk=lambda p: (1, 10**12),
                   root=_kit(tmp_path, packs), env=env or {})
    return out, seen, home


def test_a_third_pinned_pack_downloads_unpacks_and_is_never_run(tmp_path):
    blob = _sample()
    out, seen, home = _fetch(tmp_path, "sample", {"sample": _pin(blob, title="Sample Pack")}, blob)
    assert out["ok"] is True and out["starts"] is False and out["created"] is True
    assert (home / "packs" / "sample" / "v1.0" / "sample-1.0" / "README.md").read_text() == "hello"
    assert out["command"].startswith("bash ") and out["command"].endswith("install.sh")
    assert "Sample Pack v1.0 is downloaded" in out["line"] and "Nothing was started or installed." in out["line"]
    assert "To install it, run: bash " in out["line"]
    assert not (home / "tools.d").exists()
    assert "SHOULD NEVER RUN" not in json.dumps(out)


def test_a_third_pack_with_no_installer_says_so(tmp_path):
    blob = _sample(installer=False)
    out, _, _ = _fetch(tmp_path, "sample", {"sample": _pin(blob)}, blob)
    assert out["ok"] is True and out["command"] == "" and "It holds no install command." in out["line"]


def test_the_pin_may_name_the_repo_and_the_title(tmp_path):
    blob = _sample()
    out, seen, _ = _fetch(tmp_path, "sample", {"sample": _pin(blob, repo="sample-repo", title="Nice")}, blob, repo="acme/sample-repo")
    assert out["ok"] is True and out["repo"] == "acme/sample-repo" and out["line"].startswith("Nice v1.0")
    assert any("/repos/acme/sample-repo/" in u for u in seen)


def test_a_pack_with_kind_tools_gets_the_manifest_install_only_then(tmp_path):
    blob = _pack(top="extra-1.0")
    pins = {"extra": _pin(blob, asset="extra-1.0.tar.gz", kind="tools", title="Extra Tools")}
    out, _, home = _fetch(tmp_path, "extra", pins, blob, repo="acme/extra", asset="extra-1.0.tar.gz")
    assert out["ok"] is True and out["manifests"] and (home / "tools.d" / "recall" / "tool.json").is_file()
    rec = json.loads((home / "tools.d" / ".installed.json").read_text())
    assert rec["pack"] == "extra"
    # the same archive under a pin with no kind is CODE: nothing lands in tools.d
    t2 = tmp_path / "two"
    t2.mkdir()
    pins2 = {"extra": _pin(blob, asset="extra-1.0.tar.gz")}
    out2, _, home2 = _fetch(t2, "extra", pins2, blob, repo="acme/extra", asset="extra-1.0.tar.gz")
    assert out2["ok"] is True and "manifests" not in out2 and not (home2 / "tools.d").exists()


def test_a_second_tools_pack_does_not_replace_the_first(tmp_path):
    blob = _pack(top="extra-1.0")
    home = tmp_path / "home"
    (home / "tools.d").mkdir(parents=True)
    (home / "tools.d" / ".installed.json").write_text(json.dumps({"pack": "tools", "ids": ["recall"], "tag": "v9"}))
    out, _, _ = _fetch(tmp_path, "extra", {"extra": _pin(blob, asset="extra-1.0.tar.gz", kind="tools")}, blob,
                       repo="acme/extra", asset="extra-1.0.tar.gz")
    assert out["ok"] is False and "already" in out["error"]


def test_an_unpinned_id_refuses(tmp_path):
    blob = _sample()
    out, seen, _ = _fetch(tmp_path, "sample", {}, blob)
    assert out["ok"] is False and out["error"] == "unknown pack" and seen == []


@pytest.mark.parametrize("bad", ["", "Sample", "-x", "a b", "../x", "a" * 33, "x/y", "sample.d"])
def test_a_bad_id_refuses_even_if_pinned(tmp_path, bad):
    blob = _sample()
    out, seen, _ = _fetch(tmp_path, bad, {bad: _pin(blob)}, blob)
    assert out["ok"] is False and out["error"] == "unknown pack" and seen == []


def test_a_pinned_pack_with_a_wrong_sha_keeps_nothing(tmp_path):
    blob = _sample()
    pin = _pin(blob)
    pin["sha256"] = "0" * 64
    out, _, home = _fetch(tmp_path, "sample", {"sample": pin}, blob)
    assert out["ok"] is False and "checksum" in out["error"] and not (home / "packs" / "sample" / "v1.0").exists()


def test_the_known_ids_keep_their_titles_and_repos_with_an_old_pin_file(tmp_path):
    kit = _kit(tmp_path, {"krew": {"tag": "v1", "sha256": "a" * 64}, "tools": {"tag": "v1", "sha256": "b" * 64}})
    assert dl.repo_for("krew", root=kit, env={}) == "acme/krew"
    assert dl.repo_for("tools", root=kit, env={}) == "acme/crissa-tools"
    assert dl.spec_for("krew", root=kit)["title"] == "Krew" and dl.spec_for("tools", root=kit)["title"] == "Crissa Tools"
    assert dl.pin_for("krew", root=kit)["asset"] == "krew-1.tar.gz"


def test_offered_lists_the_known_two_then_the_pinned_extras(tmp_path):
    blob = _sample()
    kit = _kit(tmp_path, {"sample": _pin(blob, title="Sample Pack"), "BAD ID": _pin(blob)})
    assert [d["id"] for d in dl.offered(root=kit)] == ["tools", "krew", "sample"]
    assert dl.offered(root=kit)[2]["title"] == "Sample Pack"


def test_the_panel_offers_a_pinned_extra_pack_on_the_kit_tab(tmp_path):
    import crissa_panel_v2 as v2
    blob = _sample()
    kit = _kit(tmp_path, {"sample": _pin(blob, title="Sample Pack")})
    cfg = json.loads((ROOT / "config" / "crissa-panel-v2.json").read_text())
    out = v2.view(cfg, [], root=str(kit), env={})
    kit_tab = [t for t in out["tabs"] if t["id"] == "kit"][0]
    ids = [d["id"] for d in kit_tab["downloads"]]
    assert "sample" in ids
    assert [d for d in kit_tab["downloads"] if d["id"] == "sample"][0]["title"] == "Sample Pack"
