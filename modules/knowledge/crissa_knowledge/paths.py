"""Where the knowledge module keeps its state: <state home>/knowledge (lib/crissa_home: CRISSA_HOME, else the avatar
manifest's state_home, else ~/.crissa)."""
from __future__ import annotations

import os
from pathlib import Path

from ._shared import PACK as _TREE_PACK, shared, switch

# the pack whose files the `kit` source reads: this tree, or CRISSA_KNOWLEDGE_PACK (the measure runs on a copy of the
# public repository; a test on a small tree)
PACK = Path(os.path.expanduser(os.environ["CRISSA_KNOWLEDGE_PACK"])) if os.environ.get("CRISSA_KNOWLEDGE_PACK") else _TREE_PACK
MODULE = Path(__file__).resolve().parents[1]
LOCKS = MODULE / "locks"
CONFIG = MODULE / "config"
ON_ENV = "CRISSA_KNOWLEDGE"


def home() -> Path:
    env = os.environ.get("CRISSA_HOME")
    if env:
        return Path(env).expanduser()
    return Path(shared("crissa_home").HOME)


def root() -> Path:
    return home() / "knowledge"


def db_path() -> Path:
    return root() / "index.db"


def env_dir() -> Path:
    return root() / "env"


def install_record() -> Path:
    return root() / "install.json"


def state_path() -> Path:
    return root() / "state.json"


def scan_path() -> Path:
    return root() / "scan.json"


def status_path() -> Path:
    return root() / "status.json"


def cache_dir() -> Path:
    return root() / "cache"


def friends_dir() -> Path:
    """<state home>/knowledge.d: an add-on's manifest (krew's) naming folders to index and an index of its own to read."""
    return home() / "knowledge.d"


def is_house() -> bool:
    try:
        return bool(shared("crissa_home").is_house())
    except Exception:  # noqa: BLE001
        return False


def on(env=None) -> bool:
    """CRISSA_KNOWLEDGE: 0 off, 1 on; unset = on in a pack, off on the house."""
    e = os.environ if env is None else env
    v = str(e.get(ON_ENV) or "").strip().lower()
    if v in ("0", "off", "false", "no"):
        return False
    if v in ("1", "on", "true", "yes"):
        return True
    return not is_house()


def installed() -> bool:
    return install_record().is_file()


__all__ = ["PACK", "MODULE", "LOCKS", "CONFIG", "ON_ENV", "home", "root", "db_path", "env_dir", "install_record",
           "state_path", "scan_path", "status_path", "cache_dir", "friends_dir", "is_house", "on", "installed", "switch"]
