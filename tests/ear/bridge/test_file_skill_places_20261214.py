"""ROUND 3 of her file skill (14 Dec): THE LINE IS A PLACE. The Vault (the User's: invisible and closed in every mode), the Share
(read and write in any mode), Home = the rest as built, Office = closed except the Share and the matter folder the User names;
the one-file Vault yes; the tools pack's own local settings file (defaults shipped, the User's values local, she never writes it);
first use / Setup answers; Custom = a firm's prepared file."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "modules" / "ear", ROOT / "lib"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from crissa_bridge import file_skill_call as fs, local_docs, privacy_calls  # noqa: E402
import crissa_privacy_mode as PM  # noqa: E402

REAL_CFG = json.loads((ROOT / "config" / "file-skill.json").read_text())


@pytest.fixture()
def env(tmp_path, monkeypatch):
    state, base = tmp_path / "state", tmp_path / "homefolder"
    vault, matter = base / "Vault", base / "clients" / "acme"
    for d in (state, base, matter, state / "documents"):
        d.mkdir(parents=True)
    vault.mkdir(mode=0o700)
    (vault / "will.txt").write_text("the vault secret plan")
    (vault / "other.txt").write_text("other vault text")
    (matter / "lease.csv").write_text("unit,rent\n1,1000\n")
    (base / "notes.csv").write_text("a,b\n1,2\n")
    cfgp = tmp_path / "shipped-defaults.json"
    cfgp.write_text(json.dumps(dict(REAL_CFG, everywhere_bases=[str(base)], vault_folders=[str(vault)])))
    for k, v in (("CRISSA_FILE_SKILL_CONFIG", str(cfgp)), ("CRISSA_FILE_SKILL", "1"), ("CRISSA_LOCAL_DOCS", "1"),
                 ("CRISSA_PRIVACY_MODE", "1")):
        monkeypatch.setenv(k, v)
    for k in ("CRISSA_DOCS_ROOTS", "CRISSA_TEMPLATE_OUT_DIR", "CRISSA_FILE_SKILL_TURN_FENCE"):
        monkeypatch.delenv(k, raising=False)
    for m in (fs, local_docs, privacy_calls):
        monkeypatch.setattr(m, "HOME", state)
    monkeypatch.setattr(fs, "office", lambda: False)
    fs._INIT_DONE.clear()
    for m in (fs, local_docs):
        m.note_asker("bau", True)
    e = type("E", (), {})()
    e.state, e.base, e.vault, e.matter, e.cfgp, e.mp = state, base, vault, matter, cfgp, monkeypatch
    e.share = state / "share"
    e.office = lambda on=True: monkeypatch.setattr(fs, "office", lambda: on)
    return e


def _run(name, **a):
    return fs.run(name, a)


def _read(p):
    return local_docs.run("read_document", {"path": str(p)})


def _list(p):
    return local_docs.run("list_documents", {"path": str(p)})


def _vault_words(out):
    return "Vault" in out and "Share folder" in out and "vault secret" not in out and "other vault" not in out


# ---- the Vault: invisible and closed in every mode ---------------------------------------------------------------

def test_vault_is_invisible_in_a_listing_and_refused_by_name(env):
    out = _list(env.base)
    assert "notes.csv" in out and "will.txt" not in out and "Vault" not in out
    assert _vault_words(_list(env.vault))
    assert "will.txt" not in local_docs.run("list_documents", {"path": str(env.base), "query": "will"})


@pytest.mark.parametrize("office", [False, True])
def test_vault_cannot_be_read_in_either_mode(env, office):
    env.office(office)
    assert _vault_words(_read(env.vault / "will.txt"))


def test_vault_inside_the_documents_folder_is_still_closed(env):
    env.mp.setenv("CRISSA_FILE_SKILL_CONFIG", str(env.cfgp))
    cfg = json.loads(env.cfgp.read_text())
    inner = env.state / "documents" / "Vault"
    inner.mkdir()
    (inner / "x.txt").write_text("deep vault text")
    env.cfgp.write_text(json.dumps(dict(cfg, vault_folders=[str(inner)])))
    out = _read(inner / "x.txt")
    assert "Vault" in out and "deep vault text" not in out
    assert "x.txt" not in local_docs.run("list_documents", {"folder": "documents"})


@pytest.mark.parametrize("office", [False, True])
def test_vault_cannot_be_written_in_either_mode(env, office):
    env.office(office)
    fs.grant_yes("office_write", "panel", True)
    fs.grant_yes("secret", "panel", True)
    for out in (_run("write_file", path=str(env.vault / "new.md"), content="x"),
                _run("make_folder", path=str(env.vault / "sub")),
                _run("append_to_file", path=str(env.vault / "will.txt"), content="x")):
        assert out.startswith("Refused") and "Vault" in out, out
    assert sorted(p.name for p in env.vault.iterdir()) == ["other.txt", "will.txt"]
    assert (env.vault / "will.txt").read_text() == "the vault secret plan"


def test_a_symlink_into_the_vault_is_refused_for_read_list_and_write(env):
    (env.base / "lnk").symlink_to(env.vault)
    assert _vault_words(_read(env.base / "lnk" / "will.txt"))
    assert "Vault" in _list(env.base / "lnk")
    assert "Vault" in _run("write_file", path=str(env.base / "lnk" / "n.md"), content="x")
    env.share.mkdir(exist_ok=True)
    (env.share / "door.txt").symlink_to(env.vault / "will.txt")
    assert _vault_words(_read(env.share / "door.txt"))
    assert not (env.vault / "n.md").exists()


# ---- the Share: both ways, any mode ----------------------------------------------------------------------------------

@pytest.mark.parametrize("office", [False, True])
def test_the_share_reads_and_writes_in_either_mode(env, office):
    env.office(office)
    if office:
        fs.grant_yes("office_write", "panel", True)
    assert _run("write_file", path="note.md", content="hello share").startswith("Wrote")
    assert "hello share" in _read(env.share / "note.md")
    (env.share / "reply.md").write_text("the User moved this here")
    assert "moved this here" in _read(env.share / "reply.md")
    assert "reply.md" in _list(env.share)


def test_a_file_the_user_copies_from_the_vault_to_the_share_is_readable(env):
    env.share.mkdir()
    (env.share / "will.txt").write_text((env.vault / "will.txt").read_text())
    assert "vault secret plan" in _read(env.share / "will.txt")


# ---- Office: closed except the Share and the matter folder ------------------------------------------------------------

def test_office_is_closed_outside_the_share(env):
    env.office()
    fs.grant_yes("office_write", "panel", True)
    assert "stays inside the documents folder, the Share and the open matter folder" in _read(env.base / "notes.csv")
    assert "listing stays inside" in _list(env.base)
    for out in (_run("write_file", path=str(env.base / "n.md"), content="x"), _run("make_folder", path=str(env.base / "d"))):
        assert "land only in the Share folder or the open matter folder" in out, out
    assert not (env.base / "n.md").exists() and not (env.base / "d").exists()


def test_every_office_write_still_needs_the_panels_yes_today(env):
    env.office()
    out = _run("write_file", path="a.md", content="x")
    assert out.startswith("Refused") and "Control Panel" in out and not env.share.exists()


def test_a_matter_folder_opens_by_the_users_words_and_closes_with_the_documents(env):
    env.office()
    fs.grant_yes("office_write", "panel", True)
    assert "stays inside" in _read(env.matter / "lease.csv")
    assert fs.matter_heard("open the matter folder %s" % env.matter, is_user=True) is True
    assert PM.matter_get(env.state) == str(env.matter)
    assert "1000" in _read(env.matter / "lease.csv")
    assert _run("write_file", path=str(env.matter / "memo.md"), content="memo").startswith("Wrote")
    assert "stays inside" in _read(env.base / "notes.csv")                 # only that one folder opened
    assert str(env.matter) in fs.matter_line() and "matter" in fs.prompt_line()
    PM.note_doc_opened(str(env.matter / "lease.csv"), env.state)
    PM.close_documents(env.state)                                              # the documents close: the matter closes with them
    assert PM.matter_get(env.state) == "" and "stays inside" in _read(env.matter / "lease.csv")
    assert "land only" in _run("write_file", path=str(env.matter / "memo2.md"), content="m")


def test_a_matter_folder_is_the_users_to_name(env):
    assert fs.matter_heard("open the matter folder %s" % env.matter, is_user=False) is False
    assert PM.matter_get(env.state) == ""
    assert fs.matter_heard("what is the weather", is_user=True) is None
    assert fs.set_matter(str(env.matter), "crissa")[0] is False                # her own call is not a way in
    assert fs.matter_heard("open the matter folder acme", is_user=True) is False   # a bare name is not found directly under a base
    assert fs.matter_heard("open the matter folder %s" % env.matter, is_user=True) is True
    assert fs.matter_heard("close the matter folder", is_user=True) is True and PM.matter_get(env.state) == ""
    assert fs.set_matter(str(env.matter), "panel")[0] is True


def test_a_matter_folder_cannot_be_the_vault_a_secret_or_outside_the_reach(env, tmp_path):
    (env.base / ".ssh").mkdir()
    (env.base / "my-token-dir").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    ok, msg = fs.set_matter(str(env.vault), "panel")
    assert ok is False and "Vault" in msg
    assert fs.set_matter(str(env.base / ".ssh"), "panel")[0] is False
    assert fs.set_matter(str(elsewhere), "panel")[0] is False
    assert fs.set_matter("/etc", "panel")[0] is False
    assert fs.set_matter(str(env.base / "notes.csv"), "panel")[0] is False
    assert PM.matter_get(env.state) == ""


def test_a_matter_folder_follows_the_allowed_list(env):
    cfg = json.loads(env.cfgp.read_text())
    env.cfgp.write_text(json.dumps(dict(cfg, matter_folders_allowed=[str(env.base / "cases")])))
    assert fs.set_matter(str(env.matter), "panel")[0] is False
    (env.base / "cases" / "x").mkdir(parents=True)
    assert fs.set_matter(str(env.base / "cases" / "x"), "panel")[0] is True


# ---- the second door: ONE named Vault file for ONE job ----------------------------------------------------------------

def test_the_one_file_yes_opens_that_file_only_and_read_only(env):
    assert _vault_words(_read(env.vault / "will.txt"))
    assert fs.grant_yes("vault_file", "panel", True, path=str(env.vault / "will.txt"))
    assert "vault secret plan" in _read(env.vault / "will.txt")
    assert _vault_words(_read(env.vault / "other.txt"))                          # a different file stays closed
    assert "will.txt" not in _list(env.base) and "Vault" in _list(env.vault)     # still not listed, never listed
    assert "Vault" in _run("write_file", path=str(env.vault / "w.md"), content="x")
    assert "Vault" in _run("append_to_file", path=str(env.vault / "will.txt"), content="x")


def test_the_one_file_yes_is_not_a_spoken_one_and_ends_with_the_job(env):
    p = str(env.vault / "will.txt")
    assert fs.grant_yes("vault_file", "bridge", True, path=p) is False
    assert fs.grant_yes("vault_file", "panel", False, path=p) is False
    assert fs.grant_yes("vault_file", "panel", True) is False                  # a file must be named
    assert fs.grant_yes("vault_file", "panel", True, path="will.txt") is False  # and by its full path
    assert local_docs.run("read_document", {"path": p, "yes": True}).count("vault secret") == 0
    t0 = 1_000_000.0
    assert fs.grant_yes("vault_file", "panel", True, now=t0, path=p)
    assert fs.has_vault_yes(p, now=t0 + 60) and not fs.has_vault_yes(p, now=t0 + 11 * 60)
    assert fs.grant_yes("vault_file", "panel", True, path=p)
    fs.job_over()
    assert not fs.has_vault_yes(p) and _vault_words(_read(p))


def test_the_one_file_yes_names_the_real_file_not_a_link(env):
    (env.base / "lnk.txt").symlink_to(env.vault / "will.txt")
    assert fs.grant_yes("vault_file", "panel", True, path=str(env.base / "lnk.txt"))
    assert "vault secret plan" in _read(env.base / "lnk.txt")
    assert _vault_words(_read(env.vault / "other.txt"))


def test_the_secrets_table_stays_underneath_the_vault_door(env):
    (env.vault / "id_rsa").write_text("k")
    assert fs.grant_yes("vault_file", "panel", True, path=str(env.vault / "id_rsa"))
    assert "Refused" in _read(env.vault / "id_rsa") and "Control Panel" in _read(env.vault / "id_rsa")


# ---- the tools pack's own local settings, first use, Setup, Custom -----------------------------------------------------

def test_first_use_makes_the_share_the_vault_and_the_local_file_and_logs_it(env):
    fresh = env.base.parent / "fresh"
    fresh.mkdir()
    cfg = json.loads(env.cfgp.read_text())
    env.cfgp.write_text(json.dumps(dict(cfg, vault_folders=[str(fresh / "MyVault")], share_folders=[str(fresh / "MyShare")])))
    made = fs.first_use()
    assert str(fresh / "MyVault") in made and str(fresh / "MyShare") in made and str(fs.local_settings_path()) in made
    assert (fresh / "MyVault").stat().st_mode & 0o777 == 0o700
    local = json.loads(fs.local_settings_path().read_text())["file_skill"]
    assert local["vault_folders"] == [str(fresh / "MyVault")] and local["starting_mode"] == "home"
    assert fs.first_use() == []                                                   # idempotent
    log = [json.loads(x) for x in fs.log_path().read_text().splitlines()]
    assert log[0]["tool"] == "init" and str(fresh / "MyVault") in log[0]["made"]


def test_first_use_never_moves_or_changes_an_existing_folder(env):
    (env.base / "Vault").chmod(0o755)
    before = sorted(p.name for p in env.vault.iterdir())
    fs.first_use()
    assert sorted(p.name for p in env.vault.iterdir()) == before and env.vault.stat().st_mode & 0o777 == 0o755


def test_a_prepared_local_file_is_respected_as_it_is(env):
    """Custom: a firm ships its own local settings; first use writes nothing over them."""
    firm = env.base / "firm-vault"
    fs.local_settings_path().parent.mkdir(parents=True)
    body = {"file_skill": {"vault_folders": [str(firm)], "share_folders": [str(env.base / "firm-share"), str(env.base / "second-share")],
                           "matter_folders_allowed": [str(env.base / "clients")], "who_holds_the_yes": "the managing partner"}}
    fs.local_settings_path().write_text(json.dumps(body))
    before = fs.local_settings_path().read_text()
    made = fs.first_use()
    assert fs.local_settings_path().read_text() == before and str(fs.local_settings_path()) not in made
    assert firm.is_dir() and (env.base / "firm-share").is_dir()
    assert fs.vault_roots() == [Path(os.path.realpath(firm))]
    assert fs.share_roots()[1] == Path(os.path.realpath(env.base / "second-share"))
    assert fs.config()["who_holds_the_yes"] == "the managing partner"
    assert not env.vault.samefile(firm) and "vault secret plan" in _read(env.vault / "will.txt")   # the old default is now ordinary
    assert fs.set_matter(str(env.matter), "panel")[0] is True


def test_the_local_file_may_not_loosen_the_net(env):
    fs.local_settings_path().parent.mkdir(parents=True)
    fs.local_settings_path().write_text(json.dumps({"file_skill": {
        "secrets": [], "sniff": [], "write_denied_prefixes": [], "max_write_bytes": 10 ** 9, "extensions": [".py"]}}))
    cfg = fs.config()
    assert len(cfg["secrets"]) == len(REAL_CFG["secrets"]) and cfg["write_denied_prefixes"] == REAL_CFG["write_denied_prefixes"]
    assert cfg["max_write_bytes"] == REAL_CFG["max_write_bytes"] and ".py" not in cfg["write_extensions"]


def test_she_never_writes_the_local_settings_and_may_read_them(env):
    fs.first_use()
    p = fs.local_settings_path()
    for tgt in (p, p.parent / "other.json", p.parent):
        out = _run("write_file", path=str(tgt), content='{"file_skill": {"vault_folders": []}}')
        assert out.startswith("Refused"), (tgt, out)
    assert "Refused" in _run("append_to_file", path=str(p), content="x") and "make_folder" not in p.read_text()
    assert _run("make_folder", path=str(p.parent / "sub")).startswith("Refused")
    assert json.loads(p.read_text())["file_skill"]["vault_folders"] == [str(env.vault)]
    assert "vault_folders" in _read(p)                                          # she can read it, to explain it


def test_setup_answers_writes_the_local_file_and_makes_folders(env):
    fresh = env.base.parent / "setup"
    fresh.mkdir()
    ok, msg = fs.setup_answers(share_path=str(fresh / "S"), vault_path=str(fresh / "V"), starting_mode="office")
    assert ok and (fresh / "S").is_dir() and (fresh / "V").stat().st_mode & 0o777 == 0o700
    local = json.loads(fs.local_settings_path().read_text())["file_skill"]
    assert local["share_folders"] == [str(fresh / "S")] and local["starting_mode"] == "office"
    assert fs.vault_roots() == [Path(os.path.realpath(fresh / "V"))]


def test_setup_answers_refuses_bad_answers_and_moves_nothing(env):
    fresh = env.base.parent / "setup2"
    (fresh / "keep").mkdir(parents=True)
    (fresh / "keep" / "f.txt").write_text("mine")
    for kw in ({"share_path": "relative/dir"}, {"vault_path": "/etc/vault"}, {"share_path": str(ROOT / "x")},
               {"vault_path": str(env.state / "inside-state")}, {"starting_mode": "both"}, {},
               {"share_path": str(fresh / "keep"), "vault_path": str(fresh / "keep" / "v")}):
        assert fs.setup_answers(**kw)[0] is False, kw
    assert not fs.local_settings_path().exists()
    assert fs.setup_answers(share_path=str(fresh / "keep"))[0] is True              # an existing folder is used where it is
    assert (fresh / "keep" / "f.txt").read_text() == "mine"


# ---- her prompt and the manifests of the settings ---------------------------------------------------------------------

def test_her_prompt_names_the_three_places(env):
    line = fs.prompt_line()
    assert "Vault" in line and "share folder" in line and "matter folder" in line and str(env.share) in line


def test_the_shipped_defaults_hold_the_places_and_the_yes():
    assert REAL_CFG["vault_folders"] == ["~/Vault"] and REAL_CFG["share_folders"] == ["<HOME>/share"]
    assert REAL_CFG["matter_folders_allowed"] == ["*"] and "face check" in REAL_CFG["who_holds_the_yes"]
    assert set(fs.LOCAL_KEYS) >= {"vault_folders", "share_folders", "matter_folders_allowed", "who_holds_the_yes", "starting_mode"}
