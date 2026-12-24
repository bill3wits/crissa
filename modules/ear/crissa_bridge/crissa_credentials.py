"""crissa_credentials: the User's outside-tool accounts, kept WRITE-ONLY (build 31, slice 1: the mail tool).

WHERE: <Vault>/credentials/<name>, one 0600 file per account in a 0700 folder. The Vault is the User's own folder the file skill
already refuses her every read of (the path comes from the tools pack's local settings, `vault_folders`, default ~/Vault).
CRISSA_CREDENTIALS_DIR replaces the folder (a test, an install's own place). If the desktop keyring (python `secretstorage`)
can be used, the secret is kept there and the file holds only the account address; CRISSA_CREDENTIALS_KEYRING=0 keeps it
in the file.

WRITE-ONLY BY DESIGN: save(), has(), account(), remove() answer yes / no / the address. Nothing here returns a secret to a
caller that can reach a tool result, a log, a prompt, the Wall or a reply. The one reader, get_for_tool(), answers only the
named tool module, and what it returns prints as '***' (repr, str, json fails): it can be used to sign in and for nothing else.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
# tool name -> the module that may read its secret (checked against the caller's module, beside the token)
TOOL_MODULES = {"mail": ("crissa_bridge.mail_call", "modules.ear.crissa_bridge.mail_call"),
                "mail-owner": ("crissa_bridge.mail_call", "modules.ear.crissa_bridge.mail_call")}
_TOKEN = object()                       # the sign-in's key; handed out by tool_token() to the allowed module only


class Sealed:
    """A secret in a box that prints as '***'. .reveal() is for the sign-in call and nothing else."""
    __slots__ = ("_v",)

    def __init__(self, v: str):
        object.__setattr__(self, "_v", v)

    def __setattr__(self, k, v):
        raise AttributeError("sealed")

    def __repr__(self) -> str:
        return "***"

    __str__ = __repr__

    def __reduce__(self):
        raise TypeError("a sealed secret is never copied out")

    def __format__(self, spec: str) -> str:
        return "***"

    def reveal(self) -> str:
        return self._v


def _on(v) -> bool:
    return str(v or "").strip().lower() in ("1", "true", "yes", "on")


def _state_home() -> Path:
    env = os.environ.get("CRISSA_HOME")
    if env:
        return Path(env).expanduser()
    try:
        import crissa_home
        return Path(crissa_home.HOME)
    except Exception:  # noqa: BLE001
        return Path.home() / ".crissa"


def vault_dir() -> Path:
    raw = os.environ.get("CRISSA_CREDENTIALS_DIR")
    if raw:
        return Path(raw).expanduser()
    vault = "~/Vault"
    try:
        d = json.loads((_state_home() / "tools" / "settings.json").read_text(encoding="utf-8"))
        v = ((d.get("file_skill") or {}).get("vault_folders") or [None])[0]
        if v:
            vault = str(v).replace("<HOME>", str(_state_home()))
    except (OSError, ValueError, AttributeError):
        pass
    return Path(os.path.expanduser(vault)) / "credentials"


def _path(name: str) -> Path:
    if not NAME_RE.match(str(name or "")):
        raise ValueError("a credential name is lower-case letters, digits, - and _")
    return vault_dir() / name


def _keyring_on() -> bool:
    if str(os.environ.get("CRISSA_CREDENTIALS_KEYRING", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    try:
        import secretstorage  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _keyring_item(create: bool, name: str, secret: str | None = None):
    import secretstorage
    conn = secretstorage.dbus_init()
    col = secretstorage.get_default_collection(conn)
    if col.is_locked():
        col.unlock()
    attrs = {"application": "crissa", "credential": name}
    for it in col.search_items(attrs):
        if create:
            it.delete()
        else:
            return it
    if create:
        col.create_item("crissa " + name, attrs, secret.encode("utf-8"), replace=True)
    return None


def _write_private(p: Path, data: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(p.parent, 0o700)
    tmp = p.with_name(p.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, data.encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(tmp, p)


NOTE_KEYS = ("imap_host", "smtp_host", "copy_to", "drafts_folder")
_HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
_ADDR_RE = re.compile(r"^[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+$")
_FOLDER_RE = re.compile(r"^[A-Za-z0-9 ._\[\]/-]{1,80}$")


def check_notes(d: dict) -> dict:
    """The NOT-secret settings kept beside an account (the mail servers, the owner's copy address, the Drafts folder's name).
    Returns the cleaned dict; ValueError for a key we do not keep or a value that is not plain (a host with a scheme, a slash
    or a space is refused). An empty value clears the note."""
    out = {}
    for k, v in (d or {}).items():
        if k not in NOTE_KEYS:
            raise ValueError("no such setting: %s" % k)
        v = str(v or "").strip()
        if not v:
            out[k] = ""
        elif k.endswith("_host") and not _HOST_RE.match(v):
            raise ValueError("a server name is letters, digits, dots and dashes only")
        elif k == "copy_to" and not _ADDR_RE.match(v):
            raise ValueError("give one plain address")
        elif k == "drafts_folder" and not _FOLDER_RE.match(v):
            raise ValueError("not a plain folder name")
        else:
            out[k] = v
    return out


def notes(name: str) -> dict:
    """The kept notes (never a secret): {imap_host, smtp_host, copy_to, drafts_folder}, the ones that are set."""
    try:
        n = _read(name).get("notes")
    except ValueError:
        return {}
    return {k: str(v) for k, v in (n or {}).items() if k in NOTE_KEYS and v} if isinstance(n, dict) else {}


def set_notes(name: str, d: dict) -> bool:
    """Merge notes into an existing account's record (ValueError on a bad value). False when no account is saved."""
    clean = check_notes(d)
    rec = _read(name)
    if not rec.get("account"):
        return False
    cur = dict(rec.get("notes") or {})
    for k, v in clean.items():
        if v:
            cur[k] = v
        else:
            cur.pop(k, None)
    rec["notes"] = cur
    _write_private(_path(name), json.dumps(rec))
    return True


def save(name: str, account: str, secret: str) -> bool:
    """Keep an account and its secret. True when kept. The secret is never returned or printed. Saved notes are kept."""
    account, secret = str(account or "").strip(), str(secret or "")
    if not account or not secret or len(account) > 200 or len(secret) > 500 or "\n" in account:
        return False
    p = _path(name)
    rec = {"account": account}
    kept = _read(name).get("notes")
    if isinstance(kept, dict) and kept:
        rec["notes"] = kept
    if _keyring_on():
        try:
            _keyring_item(True, name, secret)
            rec["store"] = "keyring"
        except Exception:  # noqa: BLE001 - no keyring that works: the file
            rec["store"] = "file"
    else:
        rec["store"] = "file"
    if rec["store"] == "file":
        rec["secret"] = secret
    _write_private(p, json.dumps(rec))
    return True


def _read(name: str) -> dict:
    try:
        d = json.loads(_path(name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def has(name: str) -> bool:
    try:
        d = _read(name)
    except ValueError:
        return False
    return bool(d.get("account")) and (d.get("store") == "keyring" or bool(d.get("secret")))


def account(name: str) -> str:
    """The account address (not a secret: the panel shows it)."""
    try:
        return str(_read(name).get("account") or "")
    except ValueError:
        return ""


def remove(name: str) -> bool:
    try:
        p = _path(name)
    except ValueError:
        return False
    d = _read(name)
    if d.get("store") == "keyring":
        try:
            import secretstorage
            for it in secretstorage.get_default_collection(secretstorage.dbus_init()).search_items(
                    {"application": "crissa", "credential": name}):
                it.delete()
        except Exception:  # noqa: BLE001
            pass
    try:
        p.unlink()
        return True
    except OSError:
        return False


def tool_token(tool: str):
    """The key for get_for_tool, handed only to the module that tool names (checked by the caller's module name)."""
    caller = sys._getframe(1).f_globals.get("__name__", "")
    return _TOKEN if caller in TOOL_MODULES.get(tool, ()) else None


def get_for_tool(name: str, tool_token_value):
    """(account, Sealed secret) for the tool's own sign-in, or None. Only with the token and only for the named tool's module."""
    if tool_token_value is not _TOKEN:
        return None
    caller = sys._getframe(1).f_globals.get("__name__", "")
    if caller not in TOOL_MODULES.get(name, ()):
        return None
    try:
        d = _read(name)
        if not d.get("account"):
            return None
        if d.get("store") == "keyring":
            it = _keyring_item(False, name)
            if it is None:
                return None
            secret = it.get_secret().decode("utf-8")
        else:
            secret = str(d.get("secret") or "")
        return (str(d["account"]), Sealed(secret)) if secret else None
    except Exception:  # noqa: BLE001
        return None
