"""The Hermes skill and its helper script."""

import filecmp
from pathlib import Path
import re
import subprocess
import sys

import yaml

ROOT = Path(__file__).parent.parent
SKILL = ROOT / "skills/autoautopark"
SCRIPT = SKILL / "scripts/aap.py"


def run(*args, ok=True):
    done = subprocess.run(
        [sys.executable, SCRIPT, *map(str, args)], capture_output=True, text=True
    )
    assert (done.returncode == 0) is ok, done.stdout + done.stderr
    return done.stdout + done.stderr


def test_bundled_copy_is_current():
    def same(a, b):
        cmp = filecmp.dircmp(a, b, ignore=["__pycache__"])
        assert not (cmp.left_only or cmp.right_only or cmp.diff_files), (
            "run sync_skill.py"
        )
        for sub in cmp.common_dirs:
            same(a / sub, b / sub)

    same(ROOT / "custom_components/autoautopark", SKILL / "assets/autoautopark")


def test_frontmatter():
    text = (SKILL / "SKILL.md").read_text()
    front = yaml.safe_load(text.split("---")[1])
    assert front["name"] == "autoautopark" == SKILL.name
    assert len(front["description"]) <= 60
    assert front["description"].endswith(".")
    for link in re.findall(r"references/[\w-]+\.md", text):
        assert (SKILL / link).is_file(), link


def test_install_update_rollback(tmp_path):
    assert "no configuration.yaml" in run("install", "--config-dir", tmp_path, ok=False)
    (tmp_path / "configuration.yaml").touch()
    (tmp_path / ".storage").mkdir()
    (tmp_path / ".storage/autoautopark.x").write_text("state")
    other = tmp_path / "custom_components/other"
    other.mkdir(parents=True)

    run("install", "--config-dir", tmp_path)
    target = tmp_path / "custom_components/autoautopark"
    assert not target.exists(), "nothing happens without --yes"
    run("install", "--config-dir", tmp_path, "--yes")
    (target / "marker").touch()
    run("install", "--config-dir", tmp_path, "--yes")
    assert not (target / "marker").exists()
    run("rollback", "--config-dir", tmp_path, "--yes")
    assert (target / "marker").exists()
    assert (tmp_path / ".storage/autoautopark.x").read_text() == "state"
    assert sorted(p.name for p in target.parent.iterdir()) == ["autoautopark", "other"]


def test_no_tokens_in_the_repository():
    token = re.compile(r"eyJ[\w-]{20,}")
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in {".py", ".md", ".yaml", ".json", ".toml"}:
            assert not token.search(path.read_text()), path


def test_iphone_guide_is_current():
    guide = (ROOT / "apple-shortcuts/README.md").read_text()
    assert (SKILL / "references/iphone.md").read_text() == guide, "run sync_skill.py"
