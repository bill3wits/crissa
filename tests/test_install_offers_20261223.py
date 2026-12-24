"""Build 30 (12-23): two more optional steps are OFFERED at install, as the card's fan is: the heat governor (one root step) and the
nightly review (a user unit). The kit never runs them: lib/crissa_install_offers.py returns the words and the commands. Fakes only."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import crissa_install_offers as O  # noqa: E402

TEMPLATE = ROOT / "config" / "crissa-public-templates" / "crissa" / "install.sh"


def _kit(tmp_path):
    (tmp_path / "scripts").mkdir()
    for n in ("heat-governor-install.sh", "dream-install.sh"):
        (tmp_path / "scripts" / n).write_text("#!/bin/sh\n")
    return tmp_path


def test_heat_offer_shape(tmp_path):
    o = O.heat_offer(kit_dir=_kit(tmp_path), env={}, unit_path=str(tmp_path / "none.service"), platform="linux")
    assert set(o) == {"text", "install", "undo", "status"}
    assert o["install"].startswith("sudo bash ") and o["install"].endswith("heat-governor-install.sh install")
    assert o["undo"].endswith("heat-governor-install.sh undo")
    assert "password" in o["text"] and "nothing is changed until you run it" in o["text"]


def test_night_offer_names_the_brain_and_says_report_only(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "agent.json").write_text(json.dumps({"url": "http://127.0.0.1:8000/v1"}))
    o = O.night_offer(kit_dir=_kit(tmp_path), env={}, unit_path=str(tmp_path / "none.timer"), platform="linux", home=home)
    assert set(o) == {"text", "install", "undo", "status"}
    assert "127.0.0.1:8000" in o["text"] and "report only" in o["text"]
    assert not o["install"].startswith("sudo")      # a user unit: no root
    assert o["install"].endswith("dream-install.sh install")


def test_night_offer_without_a_brain_says_so(tmp_path):
    o = O.night_offer(kit_dir=_kit(tmp_path), env={}, unit_path=str(tmp_path / "none.timer"), platform="linux", home=tmp_path / "nohome")
    assert o is not None and "no brain" in o["text"].lower()


def test_not_shown_when_in_or_killed_or_off_linux(tmp_path):
    kit = _kit(tmp_path)
    unit = tmp_path / "u"
    unit.write_text("x")
    for fn in (O.heat_offer, O.night_offer):
        assert fn(kit_dir=kit, env={}, unit_path=str(unit), platform="linux") is None          # already in
        assert fn(kit_dir=kit, env={}, unit_path=str(tmp_path / "no"), platform="darwin") is None
        assert fn(kit_dir=kit, env={}, unit_path=str(tmp_path / "no"), platform="win32") is None
    assert O.heat_offer(kit_dir=kit, env={"CRISSA_HEAT_GOVERNOR_OFFER": "0"}, unit_path=str(tmp_path / "no"), platform="linux") is None
    assert O.night_offer(kit_dir=kit, env={"CRISSA_DREAM_OFFER": "0"}, unit_path=str(tmp_path / "no"), platform="linux") is None
    # a kit that does not carry the install script offers nothing
    assert O.heat_offer(kit_dir=tmp_path / "empty", env={}, unit_path=str(tmp_path / "no"), platform="linux") is None


def test_the_template_blocks_only_print():
    t = TEMPLATE.read_text(encoding="utf-8")
    for name in ("heat-governor offer", "night-review offer"):
        m = re.search(r"# BEGIN %s\n(.*?)# END %s" % (name, name), t, re.S)
        assert m, name
        body = "\n".join(l for l in m.group(1).splitlines() if not l.lstrip().startswith("#"))
        assert "sudo" not in body and "systemctl" not in body
        assert "lib/crissa_install_offers.py" in body      # the PUBLIC file name: this template is not renamed by the kit's rule
    assert t.index("# END card-fan offer") < t.index("# BEGIN heat-governor offer") < t.index("# BEGIN night-review offer") \
        < t.index("Crissa is installed")


def test_both_files_are_in_the_ship_list():
    pk = json.loads((ROOT / "config" / "crissa-packages.json").read_text(encoding="utf-8"))["packages"]
    files = pk["crissa-flashhead"]["files"]
    assert "lib/crissa_install_offers.py" in files and "lib/crissa_card_fan.py" in files
    assert files.index("lib/crissa_install_offers.py") == files.index("lib/crissa_card_fan.py") + 1


def test_the_public_install_script_names_only_files_the_release_carries():
    """12-24, the build of 30 stopped at 'an old name in the public repo': the three offer blocks asked for lib/<old name>_card_fan.py and
    lib/<old name>_install_offers.py, which no release carries (the kit's rule renames the code, never this template), so a stranger's
    install would have shown NO offer, in silence. Every lib/ file the template tests for must be the renamed twin of a file in this tree."""
    t = TEMPLATE.read_text(encoding="utf-8")
    old = "zo" + "eyos"                                   # spelled apart: the kit's rename rule rewrites this test's text too
    assert old not in t.lower(), [l for l in t.splitlines() if old in l.lower()]
    asked = set(re.findall(r"lib/(crissa_\w+\.py)", t))
    assert {"crissa_card_fan.py", "crissa_install_offers.py"} <= asked
    for name in asked:
        assert (ROOT / "lib" / name.replace("crissa_", old + "_", 1)).exists() or (ROOT / "lib" / name).exists(), name
