"""The scripts inside the dashboard's hand-built parts, as the page assembles them, must at least parse.
They are written into a page at run time, so a slip would otherwise show only in a browser."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[1] / "app" / "web"
PARTS = sorted(p.stem for p in WEB.glob("*.html") if "/*COMMON*/" in p.read_text(encoding="utf-8"))


def assembled(name: str) -> list[str]:
    text = (WEB / f"{name}.html").read_text(encoding="utf-8")
    page = WEB / f"{name}.js"
    text = text.replace("/*COMMON*/", (WEB / "common.js").read_text(encoding="utf-8"))
    text = text.replace("/*PAGE*/", page.read_text(encoding="utf-8") if page.exists() else "")
    return re.findall(r"<script>(.*?)</script>", text.replace("__DATA__", "{}"), re.S)


def test_there_are_parts_to_check():
    assert {"overview", "intro", "askintro"} <= set(PARTS)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed")
@pytest.mark.parametrize("name", PARTS)
def test_each_part_parses(name, tmp_path):
    for i, script in enumerate(assembled(name)):
        file = tmp_path / f"{name}-{i}.js"
        file.write_text(script, encoding="utf-8")
        run = subprocess.run(["node", "--check", str(file)], capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, f"{name}: {run.stderr[:400]}"
