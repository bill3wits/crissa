"""Build 31, job K9: the three downloads that were not tied to a tested version (the app's packages in scripts/crissa.py, the
aligner's micromamba and model, the Krew box's model pull) read their address, version and sha256 from config/tested-pulls.json
("tool_pulls"), refuse a file whose fingerprint does not match, say "From: <address>", obey CRISSA_OFFLINE and have a kill switch
each. Every outside call is a stand-in: no network, no install."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "scripts"))

import crissa_pinned_pulls as pp  # noqa: E402


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


launcher = _load("crissa_launcher_k9", "scripts/crissa.py")
krew = _load("krew_pull_k9", "scripts/crissa-krew-model-pull.py")
import crissa_aligner as al  # noqa: E402

REAL = json.loads((ROOT / "config" / "tested-pulls.json").read_text())


ROADS = ("CRISSA_PINNED_APP_PACKAGES", "CRISSA_PINNED_ALIGNER", "CRISSA_PINNED_KREW_PULL")


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    """The shipped value of each switch is "report"; the tests of the ACTING road set it to 1 (see `acting`)."""
    for k in ("CRISSA_OFFLINE", "CRISSA_KREW_PULL_UNLISTED", "CRISSA_PINNED_PULLS_LIST", *ROADS):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CRISSA_PINNED_PULLS_LOG", str(tmp_path / "pinned.log"))


@pytest.fixture
def acting(monkeypatch):
    for k in ROADS:
        monkeypatch.setenv(k, "1")


def _row(rid):
    return next(r for r in REAL["tool_pulls"] if r["id"] == rid)


def _list(tmp_path, monkeypatch, rows, pulls=None):
    f = tmp_path / "list.json"
    f.write_text(json.dumps({"pulls": pulls or [], "tool_pulls": rows}))
    monkeypatch.setenv("CRISSA_PINNED_PULLS_LIST", str(f))
    return f


# ---- the list itself -------------------------------------------------------------------------------------------------

def test_the_shipped_list_pins_every_road():
    ids = {r["id"] for r in REAL["tool_pulls"]}
    assert {"pip-numpy", "pip-opencv-python-headless", "pip-pillow", "pip-segno", "pip-huggingface-hub", "micromamba",
            "aligner-model"} <= ids
    for r in REAL["tool_pulls"]:
        if r["kind"] == "pip":
            assert re.fullmatch(r"\d+(\.\d+)*", r["version"]) and r["address"].startswith("https://")
    assert re.fullmatch(r"\d+\.\d+\.\d+", _row("micromamba")["version"])


def test_the_app_package_names_the_launcher_asks_for_all_have_a_row_for_the_python_running_this():
    for _mod, pipname in launcher.APP_PACKAGES + launcher.EXTRA_PACKAGES:
        spec, rw = pp.pip_pins([pipname])[0]
        assert rw is not None and spec == "%s==%s" % (rw["package"], rw["version"])


def test_the_aligner_model_row_is_the_revision_the_kit_pins_and_lists_sha256_for_every_file():
    r = _row("aligner-model")
    assert r["revision"] == al.MODEL_REV and r["repo"] == al.MODEL_REPO
    assert len(r["files"]) >= 10 and all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["size"] > 0 for f in r["files"])


def test_other_readers_of_the_list_do_not_see_the_new_rows():
    assert all("engine" not in r or r.get("kind") != "pip" for r in REAL["pulls"])
    assert all(r["id"] not in {x["id"] for x in REAL["pulls"]} for r in REAL["tool_pulls"])


# ---- the file check -------------------------------------------------------------------------------------------------

def test_a_wrong_fingerprint_refuses_and_removes_the_file(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    ok, why = pp.verify_file(f, "0" * 64)
    assert not ok and "does not match" in why and not f.exists()
    f.write_bytes(b"abc")
    assert pp.verify_file(f, hashlib.sha256(b"abc").hexdigest())[0] and f.exists()
    ok, why = pp.verify_file(f, None)
    assert ok and "no fingerprint yet" in why


# ---- road 1: the app's packages --------------------------------------------------------------------------------------

class Run:
    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def _venv(tmp_path):
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")


def test_the_app_packages_install_at_the_tested_versions_and_say_from(tmp_path, capsys, acting):
    _venv(tmp_path)
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy", "opencv-python-headless", "Pillow"], root=tmp_path, run=run)
    assert ok
    flat = [a for c in run.calls for a in c]
    req = (tmp_path / ".venv" / "tested-requirements.txt").read_text()        # Pillow's row has fingerprints on this Python: by hash
    for want in ("numpy==", "opencv-python-headless=="):
        assert any(a.startswith(want) for a in flat), flat
    assert req.startswith("Pillow==13.0.0 --hash=sha256:")
    assert not any(a in ("numpy", "Pillow", "opencv-python-headless") for a in flat)
    out = capsys.readouterr().out
    assert "From: https://pypi.org/project/numpy/%s/" % _row("pip-numpy")["version"] in out
    assert "no fingerprint yet" in out and "Python 3.12 row" in out


def test_a_package_row_with_a_fingerprint_installs_with_hashes_and_nothing_else(tmp_path, monkeypatch, capsys, acting):
    _venv(tmp_path)
    _list(tmp_path, monkeypatch, [{"id": "pip-numpy", "kind": "pip", "package": "numpy", "version": "9.9.9",
                                   "address": "https://pypi.org", "sha256": "ab" * 32}])
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy"], root=tmp_path, run=run)
    assert ok
    pip = next(c for c in run.calls if "pip" in c)
    assert "--require-hashes" in pip and "--no-deps" in pip
    req = pip[pip.index("-r") + 1]
    assert req.endswith(".txt")


def test_offline_refuses_the_packages_before_any_call(tmp_path, monkeypatch, acting):
    _venv(tmp_path)
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    run = Run()
    ok, why = launcher.install_app_packages(["numpy"], root=tmp_path, run=run)
    assert not ok and "offline mode is on" in why and "pypi.org" in why and run.calls == []


def test_the_package_kill_switch_gives_back_the_old_road(tmp_path, monkeypatch, capsys):
    _venv(tmp_path)
    monkeypatch.setenv("CRISSA_PINNED_APP_PACKAGES", "0")
    run = Run()
    launcher.install_app_packages(["numpy", "Pillow"], root=tmp_path, run=run)
    pip = next(c for c in run.calls if "pip" in c)
    assert pip[-2:] == ["numpy", "Pillow"] and "From:" not in capsys.readouterr().out


# ---- road 2: the aligner ---------------------------------------------------------------------------------------------

def _tarball(payload=b"#!/bin/sh\n"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as t:
        ti = tarfile.TarInfo("bin/micromamba")
        ti.size = len(payload)
        t.addfile(ti, io.BytesIO(payload))
    return buf.getvalue()


def _fetcher(seen, tar=None, files=None):
    def fetch(url, dest, timeout=120.0):
        seen.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if "micro.mamba.pm" in url:
            dest.write_bytes(tar or _tarball())
        else:
            dest.write_bytes((files or {}).get(url.rsplit("/resolve/", 1)[-1].split("/", 1)[-1], b"x"))
    return fetch


def test_micromamba_comes_from_the_pinned_version_not_latest(tmp_path, monkeypatch, acting):
    seen = []
    monkeypatch.setattr(al, "_fetch", _fetcher(seen))
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    al._get_micromamba(tmp_path / "bin" / "micromamba", tmp_path)
    assert seen == ["https://micro.mamba.pm/api/micromamba/linux-64/%s" % _row("micromamba")["version"]]
    assert "latest" not in seen[0] and (tmp_path / "bin" / "micromamba").is_file()


def test_micromamba_with_a_wrong_fingerprint_is_refused_and_never_unpacked(tmp_path, monkeypatch, acting):
    _list(tmp_path, monkeypatch, [{"id": "micromamba", "kind": "archive", "version": "2.9.0",
                                   "address": "https://micro.mamba.pm/api/micromamba/{platform}/{version}",
                                   "sha256": {"linux-64": "0" * 64}}])
    monkeypatch.setattr(al, "_fetch", _fetcher([]))
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    with pytest.raises(RuntimeError, match="does not match"):
        al._get_micromamba(tmp_path / "bin" / "micromamba", tmp_path)
    assert not (tmp_path / "bin" / "micromamba").exists() and not (tmp_path / "micromamba.tar.bz2").exists()


def test_micromamba_with_the_right_fingerprint_is_used(tmp_path, monkeypatch, acting):
    tar = _tarball()
    _list(tmp_path, monkeypatch, [{"id": "micromamba", "kind": "archive", "version": "2.9.0",
                                   "address": "https://micro.mamba.pm/api/micromamba/{platform}/{version}",
                                   "sha256": {"linux-64": hashlib.sha256(tar).hexdigest()}}])
    monkeypatch.setattr(al, "_fetch", _fetcher([], tar=tar))
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    al._get_micromamba(tmp_path / "bin" / "micromamba", tmp_path)
    assert (tmp_path / "bin" / "micromamba").is_file()


def test_the_model_is_fetched_by_the_rows_file_list_and_each_file_is_checked(tmp_path, monkeypatch, acting):
    good = {"acoustic/a.bin": b"one", "dictionary/d.txt": b"two"}
    rows = [{"id": "aligner-model", "kind": "hf-files", "hub": "https://huggingface.co", "repo": al.MODEL_REPO,
             "revision": al.MODEL_REV,
             "files": [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in good.items()]}]
    _list(tmp_path, monkeypatch, rows)
    seen = []
    monkeypatch.setattr(al, "_fetch", _fetcher(seen, files=good))
    al._get_models(tmp_path / "m", tmp_path)
    assert not any("/api/models/" in u for u in seen)                                # the pinned list, not a live listing
    assert all("/resolve/%s/" % al.MODEL_REV in u for u in seen) and len(seen) == 2
    assert (tmp_path / "m" / ".complete").is_file()


def test_a_model_file_with_the_wrong_fingerprint_stops_the_install(tmp_path, monkeypatch, acting):
    rows = [{"id": "aligner-model", "kind": "hf-files", "hub": "https://huggingface.co", "repo": al.MODEL_REPO,
             "revision": al.MODEL_REV, "files": [{"path": "acoustic/a.bin", "size": 3, "sha256": "0" * 64}]}]
    _list(tmp_path, monkeypatch, rows)
    monkeypatch.setattr(al, "_fetch", _fetcher([], files={"acoustic/a.bin": b"one"}))
    with pytest.raises(RuntimeError, match="does not match"):
        al._get_models(tmp_path / "m", tmp_path)
    assert not (tmp_path / "m" / ".complete").exists() and not (tmp_path / "m" / "acoustic" / "a.bin").exists()


def test_offline_stops_the_aligner_install_before_any_fetch(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    seen = []
    monkeypatch.setattr(al, "ROOT", tmp_path)
    monkeypatch.setattr(al, "DONE", tmp_path / "installed.json")
    monkeypatch.setattr(al.crissa_egress, "urlopen", lambda *a, **k: seen.append(a) or (_ for _ in ()).throw(AssertionError))
    al._STATE.update(error=None, step=None)
    al.install()
    assert seen == [] and "offline mode is on" in (al._STATE["error"] or "").lower()     # build 31: the one question's sentence


def test_the_aligner_kill_switch_gives_back_latest_and_the_live_listing(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PINNED_ALIGNER", "0")
    seen = []
    monkeypatch.setattr(al, "_fetch", _fetcher(seen))
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    al._get_micromamba(tmp_path / "bin" / "micromamba", tmp_path)
    assert seen == ["https://micro.mamba.pm/api/micromamba/linux-64/latest"]


def test_the_status_sources_name_the_pinned_micromamba(monkeypatch, acting):
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    src = al.status().get("sources") or []
    assert src and "/linux-64/%s" % _row("micromamba")["version"] in src[0] and not src[0].endswith("latest")


# ---- road 3: the Krew box's pull -------------------------------------------------------------------------------------

PY = "/env/bin/python"


def test_the_hub_library_installs_at_the_tested_version(acting):
    run = Run()
    ok, _ = krew.ensure_hub_lib(run=run, which=lambda n: "/bin/uv", exe=PY, in_venv=True)
    assert ok and run.calls == [["/bin/uv", "pip", "install", "--python", PY,
                                 "huggingface_hub==%s" % _row("pip-huggingface-hub")["version"]]]


def test_the_hub_library_kill_switch_gives_back_the_bare_name(monkeypatch):
    monkeypatch.setenv("CRISSA_PINNED_KREW_PULL", "0")
    run = Run()
    krew.ensure_hub_lib(run=run, which=lambda n: None, exe=PY, in_venv=False)
    assert run.calls[0][-1] == "huggingface_hub"


def _main_rig(tmp_path, monkeypatch, fetch_calls, folder=None):
    fake_mod = SimpleNamespace(REPO_OK=re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$"), hub_lib_present=lambda: True,
                               card_memory=lambda: {"free": None}, weight_bytes=lambda p: None, gb_word=str, GB=1e9)
    monkeypatch.setattr(krew, "_mod", lambda: fake_mod)
    monkeypatch.setattr(krew, "model_facts", lambda repo: {"license": "apache-2.0", "bytes": 10})
    monkeypatch.setattr(krew, "disk_gate", lambda *a, **k: (True, ""))
    monkeypatch.setattr(krew, "fetch", lambda repo, cache, revision=None: fetch_calls.append((repo, revision)) or str(folder or tmp_path))
    return tmp_path / "status.json"


def _status(p):
    return json.loads(Path(p).read_text())


def test_offline_refuses_the_model_pull_before_anything_is_fetched(tmp_path, monkeypatch):
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls)
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 1
    assert calls == [] and _status(st)["phase"] == "failed" and "offline mode is on" in _status(st)["note"]


def test_a_listed_model_is_fetched_at_its_pinned_revision_and_checked(tmp_path, monkeypatch, acting):
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "w.bin").write_bytes(b"weights")
    pulls = [{"id": "t", "kind": "brain", "repo": "Org/Tiny", "revision": "a" * 40,
              "files": [{"path": "w.bin", "size": 7, "sha256": hashlib.sha256(b"weights").hexdigest()}]}]
    _list(tmp_path, monkeypatch, [], pulls)
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls, folder=snap)
    seen_notes = []
    orig = krew._write
    monkeypatch.setattr(krew, "_write", lambda path, /, **kw: seen_notes.append(kw.get("note")) or orig(path, **kw))
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 0
    assert calls == [("Org/Tiny", "a" * 40)] and _status(st)["phase"] == "done"
    assert "From: https://huggingface.co/Org/Tiny/tree/" + "a" * 40 in json.dumps(seen_notes)


def test_a_listed_model_whose_file_does_not_match_is_refused(tmp_path, monkeypatch, acting):
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "w.bin").write_bytes(b"tampered")
    pulls = [{"id": "t", "kind": "brain", "repo": "Org/Tiny", "revision": "a" * 40,
              "files": [{"path": "w.bin", "size": 8, "sha256": hashlib.sha256(b"weights").hexdigest()}]}]
    _list(tmp_path, monkeypatch, [], pulls)
    st = _main_rig(tmp_path, monkeypatch, [], folder=snap)
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 1
    assert _status(st)["phase"] == "failed" and "w.bin" in _status(st)["note"]


def test_a_model_not_on_the_tested_list_is_reported_unverified_and_still_pulls_by_default(tmp_path, monkeypatch):
    _list(tmp_path, monkeypatch, [])
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls)
    seen = []
    orig = krew._write
    monkeypatch.setattr(krew, "_write", lambda path, /, **kw: seen.append(kw) or orig(path, **kw))
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 0
    assert calls == [("Org/Tiny", None)]
    assert any("not on the tested list" in (k.get("note") or "") for k in seen)
    assert any("From: https://huggingface.co/Org/Tiny" in (k.get("note") or "") for k in seen)


def test_a_model_not_on_the_tested_list_is_refused_when_the_switch_says_refuse(tmp_path, monkeypatch):
    _list(tmp_path, monkeypatch, [])
    monkeypatch.setenv("CRISSA_KREW_PULL_UNLISTED", "refuse")
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls)
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 1
    assert calls == [] and "not on the tested list" in _status(st)["note"]


def test_the_krew_kill_switch_gives_back_the_earlier_pull(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PINNED_KREW_PULL", "0")
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls)
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 1 and calls == []     # build 31, one offline switch: offline mode stops the pull whatever this switch says
    assert "Offline mode is on" in _status(st)["note"]
    monkeypatch.setenv("CRISSA_ONE_QUESTION", "0")                                         # both kill switches = the earlier pull, as before build 31
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 0 and calls == [("Org/Tiny", None)]


# ---- ROUND 2: the shipped value is "report" -------------------------------------------------------------------------

def _log(tmp_path):
    f = tmp_path / "pinned.log"
    return f.read_text() if f.exists() else ""


def test_every_switch_ships_as_report_and_the_three_values_read():
    for k in ROADS:
        assert pp.mode({v: k for k, v in pp.SWITCHES.items()}[k], {}) == "report"
    for raw, want in (("0", "0"), ("off", "0"), ("1", "1"), ("on", "1"), ("report", "report"), ("", "report"), ("junk", "report")):
        assert pp.mode("aligner", {"CRISSA_PINNED_ALIGNER": raw}) == want
    assert pp.acts("aligner", {"CRISSA_PINNED_ALIGNER": "1"}) and not pp.acts("aligner", {})


def test_the_switch_list_names_all_three_with_report_in_the_code_default():
    src = (ROOT / "lib" / "crissa_pinned_pulls.py").read_text()
    for k in ROADS:
        assert 'e.get("%s", "report")' % k in src
    names = json.loads((ROOT / "config" / "crissa-switches.json").read_text())
    text = json.dumps(names)
    for k in ROADS:
        assert k in text


def test_report_packages_issue_the_earlier_commands_byte_for_byte(tmp_path, capsys):
    _venv(tmp_path)
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy", "opencv-python-headless", "Pillow"], root=tmp_path, run=run)
    assert ok
    vpy = str(tmp_path / ".venv" / "bin" / "python")
    assert run.calls == [[vpy, "-m", "pip", "install", "--disable-pip-version-check", "numpy", "opencv-python-headless", "Pillow"]]
    out = capsys.readouterr().out
    assert "From: https://pypi.org" in out
    assert "would install numpy==%s" % _row("pip-numpy")["version"] in out and "no fingerprint yet" in out
    assert "would install numpy==" in _log(tmp_path)


def test_report_packages_still_refuse_offline(tmp_path, monkeypatch):
    _venv(tmp_path)
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    run = Run()
    ok, why = launcher.install_app_packages(["numpy"], root=tmp_path, run=run)
    assert not ok and "offline mode is on" in why and run.calls == []


def test_zero_is_the_earlier_road_and_silent(tmp_path, monkeypatch, capsys):
    _venv(tmp_path)
    monkeypatch.setenv("CRISSA_PINNED_APP_PACKAGES", "0")
    launcher.install_app_packages(["numpy"], root=tmp_path, run=Run())
    assert "would" not in capsys.readouterr().out and _log(tmp_path) == ""


def test_acting_packages_that_fail_say_which_and_the_way_back(tmp_path, monkeypatch):
    _venv(tmp_path)
    monkeypatch.setenv("CRISSA_PINNED_APP_PACKAGES", "1")

    def bad(argv, **kw):
        return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: No matching distribution found for numpy==2.5.5")
    ok, why = launcher.install_app_packages(["numpy", "Pillow"], root=tmp_path, run=bad)
    assert not ok and "numpy==%s" % _row("pip-numpy")["version"] in why and "Pillow==" in why
    assert "CRISSA_PINNED_APP_PACKAGES=report" in why


def test_report_micromamba_uses_latest_unpacks_and_only_says_what_the_pin_would_do(tmp_path, monkeypatch, capsys):
    _list(tmp_path, monkeypatch, [{"id": "micromamba", "kind": "archive", "version": "2.9.0",
                                   "address": "https://micro.mamba.pm/api/micromamba/{platform}/{version}",
                                   "sha256": {"linux-64": "0" * 64}}])
    seen = []
    monkeypatch.setattr(al, "_fetch", _fetcher(seen))
    monkeypatch.setattr(al, "_conda_platform", lambda: "linux-64")
    al._get_micromamba(tmp_path / "bin" / "micromamba", tmp_path)
    assert seen == ["https://micro.mamba.pm/api/micromamba/linux-64/latest"] and (tmp_path / "bin" / "micromamba").is_file()
    out = capsys.readouterr().out
    assert "DOES NOT MATCH" in out and "2.9.0" in out and "latest" in out
    assert "DOES NOT MATCH" in _log(tmp_path)


def test_report_model_uses_the_live_listing_keeps_files_and_logs_a_mismatch(tmp_path, monkeypatch):
    rows = [{"id": "aligner-model", "kind": "hf-files", "hub": "https://huggingface.co", "repo": al.MODEL_REPO,
             "revision": al.MODEL_REV, "files": [{"path": "acoustic/a.bin", "size": 3, "sha256": "0" * 64}]}]
    _list(tmp_path, monkeypatch, rows)
    seen = []

    def fetch(url, dest, timeout=120.0):
        seen.append(url)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if "/api/models/" in url:
            dest.write_text(json.dumps([{"type": "file", "path": "acoustic/a.bin"}, {"type": "file", "path": "g2p/z.bin"}]))
        else:
            dest.write_bytes(b"one")
    monkeypatch.setattr(al, "_fetch", fetch)
    al._get_models(tmp_path / "m", tmp_path)
    assert any("/api/models/" in u for u in seen)
    assert (tmp_path / "m" / "acoustic" / "a.bin").exists() and (tmp_path / "m" / ".complete").exists()
    assert "DOES NOT MATCH for acoustic/a.bin" in _log(tmp_path) and "1 not on the tested list" in _log(tmp_path)


def test_report_aligner_still_refuses_offline_and_says_the_address(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_OFFLINE", "1")
    with pytest.raises(RuntimeError, match="offline mode is on"):
        al._fetch("https://x.test/a", tmp_path / "a")


def test_report_krew_installs_the_bare_library_and_says_the_pinned_one(tmp_path):
    run = Run()
    krew.ensure_hub_lib(run=run, which=lambda n: None, exe=PY, in_venv=False)
    assert run.calls == [[PY, "-m", "pip", "install", "--user", "huggingface_hub"]]
    assert "would install huggingface_hub==%s" % _row("pip-huggingface-hub")["version"] in _log(tmp_path)


def test_report_krew_pull_fetches_the_latest_pulls_even_on_a_mismatch_and_logs_it(tmp_path, monkeypatch):
    snap = tmp_path / "snap"
    snap.mkdir()
    (snap / "w.bin").write_bytes(b"tampered")
    pulls = [{"id": "t", "kind": "brain", "repo": "Org/Tiny", "revision": "a" * 40,
              "files": [{"path": "w.bin", "size": 8, "sha256": hashlib.sha256(b"weights").hexdigest()}]}]
    _list(tmp_path, monkeypatch, [], pulls)
    calls = []
    st = _main_rig(tmp_path, monkeypatch, calls, folder=snap)
    notes = []
    orig = krew._write
    monkeypatch.setattr(krew, "_write", lambda path, /, **kw: notes.append(kw.get("note")) or orig(path, **kw))
    assert krew.main(["--repo", "Org/Tiny", "--status", str(st)]) == 0
    assert calls == [("Org/Tiny", None)] and _status(st)["phase"] == "done"
    assert any("From: https://huggingface.co/Org/Tiny " in (n or "") and "/tree/" not in (n or "") for n in notes)
    assert "DO NOT MATCH" in _log(tmp_path) and "aaaaaaaaaaaa" in _log(tmp_path)


# ---- build 31, L8: one row per Python (3.10 to 3.13) for each pinned app package ---------------------------------------

PYS = ((3, 10), (3, 11), (3, 12), (3, 13))
APP_ROWS = ("pip-numpy", "pip-opencv-python-headless", "pip-pillow", "pip-segno")


def _venv_py(tmp_path, version):
    _venv(tmp_path)
    (tmp_path / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\nversion = %s\n" % version)


def test_every_app_package_row_says_what_each_python_from_3_10_to_3_13_gets():
    for rid in APP_ROWS:
        by = _row(rid).get("by_python")
        assert by, rid
        for py in PYS:
            hits = [e for e in by if pp.python_matches(e["python"], py)]
            assert len(hits) == 1, (rid, py)          # one row per Python, never two
            e = hits[0]
            if e.get("version") is None:
                assert e.get("sha256") is None and e.get("why"), (rid, py)   # a row not provable stays null AND says why


def test_a_fingerprint_given_is_a_list_of_64_hex_wheels_of_that_python_only():
    seen = 0
    for rid in APP_ROWS:
        for e in _row(rid)["by_python"]:
            if e.get("sha256"):
                seen += 1
                assert isinstance(e["sha256"], list) and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in e["sha256"])
                assert e["version"]
    assert seen >= 2


def test_the_row_is_chosen_by_the_python_and_each_python_gets_a_version_that_python_can_run():
    assert pp.pip_pins(["numpy"], py=(3, 11))[0][0] == "numpy==2.4.3"          # 2.5 needs Python 3.12
    assert pp.pip_pins(["numpy"], py=(3, 12))[0][0] == "numpy==2.5.5"
    assert pp.pip_pins(["Pillow"], py=(3, 12))[0][0] == "Pillow==13.0.0"
    assert pp.pip_pins(["segno"], py=(3, 10))[0][0] == "segno==1.6.6"
    assert pp.pip_pins(["opencv-python-headless"], py=(3, 13))[0][0] == "opencv-python-headless==4.14.0.94"


def test_a_python_with_no_proven_row_gets_the_plain_name_and_a_plain_line_not_a_stop():
    spec, rw = pp.pip_pins(["numpy"], py=(3, 10))[0]
    assert spec == "numpy" and rw["version"] is None
    assert "no tested version of numpy for Python 3.10" in pp.no_row_line(rw, (3, 10))
    spec, rw = pp.pip_pins(["Pillow"], py=(3, 9))[0]              # outside the span: the same
    assert spec == "Pillow" and rw["version"] is None
    assert "Python 3.9" in pp.no_row_line(rw, (3, 9))


def test_python_matches_reads_the_span_forms():
    assert pp.python_matches("3.12", (3, 12)) and not pp.python_matches("3.12", (3, 13))
    assert pp.python_matches("3.11-3.13", (3, 12)) and not pp.python_matches("3.11-3.13", (3, 14))
    assert pp.python_matches(">=3.12", (3, 14)) and not pp.python_matches(">=3.12", (3, 11))
    assert not pp.python_matches("garbage", (3, 12))


def test_a_row_without_by_python_still_applies_to_every_python(tmp_path, monkeypatch):
    _list(tmp_path, monkeypatch, [{"id": "pip-numpy", "kind": "pip", "package": "numpy", "version": "9.9.9",
                                   "address": "https://pypi.org", "sha256": None}])
    assert pp.pip_pins(["numpy"], py=(3, 10))[0][0] == "numpy==9.9.9"


def test_the_venvs_own_python_picks_the_row_not_the_python_running_the_launcher(tmp_path, monkeypatch, capsys, acting):
    _venv_py(tmp_path, "3.11.9")
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy"], root=tmp_path, run=run)
    assert ok
    assert "numpy==2.4.3" in next(c for c in run.calls if "pip" in c) or any(
        "--require-hashes" in c for c in run.calls)
    assert "Python 3.11" in capsys.readouterr().out


def test_acting_road_on_a_python_with_no_row_installs_the_plain_name_and_says_so(tmp_path, capsys, acting):
    _venv_py(tmp_path, "3.10.12")
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy", "segno"], root=tmp_path, run=run)
    assert ok                                                       # never a stop
    flat = [a for c in run.calls for a in c]
    assert "numpy" in flat and "numpy==2.5.5" not in flat and any(a.startswith("segno==") for a in flat)
    out = capsys.readouterr().out
    assert "no tested version of numpy for Python 3.10" in out and "the earlier install is used" in out


def test_report_road_names_the_python_row_it_would_use_and_runs_the_earlier_command(tmp_path, capsys):
    _venv_py(tmp_path, "3.13.1")
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy", "Pillow"], root=tmp_path, run=run)
    assert ok
    vpy = str(tmp_path / ".venv" / "bin" / "python")
    assert run.calls == [[vpy, "-m", "pip", "install", "--disable-pip-version-check", "numpy", "Pillow"]]
    out = capsys.readouterr().out
    assert "Python 3.13" in out and "would install Pillow==13.0.0" in out
    assert "no tested version of numpy for Python 3.13" in out


def test_a_python_row_with_fingerprints_installs_by_hash_with_that_pythons_list(tmp_path, monkeypatch, acting):
    _venv_py(tmp_path, "3.12.2")
    _list(tmp_path, monkeypatch, [{"id": "pip-numpy", "kind": "pip", "package": "numpy", "version": "9.9.9",
                                   "address": "https://pypi.org", "sha256": None,
                                   "by_python": [{"python": "3.12", "version": "1.0.0", "sha256": ["ab" * 32, "cd" * 32]},
                                                 {"python": "3.11", "version": "0.9.0", "sha256": None}]}])
    run = Run()
    ok, _ = launcher.install_app_packages(["numpy"], root=tmp_path, run=run)
    assert ok
    pip = next(c for c in run.calls if "--require-hashes" in c)
    text = Path(pip[pip.index("-r") + 1]).read_text()
    assert text.startswith("numpy==1.0.0") and "--hash=sha256:" + "ab" * 32 in text and "--hash=sha256:" + "cd" * 32 in text


def test_the_venv_python_version_falls_back_to_the_running_python(tmp_path):
    _venv(tmp_path)
    assert pp.venv_python_version(tmp_path / ".venv" / "bin" / "python") == tuple(sys.version_info[:2])
    _venv_py(tmp_path / "x", "3.10.4")
    assert pp.venv_python_version(tmp_path / "x" / ".venv" / "bin" / "python") == (3, 10)
