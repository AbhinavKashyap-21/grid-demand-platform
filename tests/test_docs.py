"""Pages say things the code has to keep true: links that open, runbooks alerts name, scripts that exist."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "README.md", ROOT / "evals" / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
RUNBOOKS = ROOT / "docs" / "runbooks"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"^\s*(```|~~~)")


def outside_code(text: str) -> list[str]:
    """The lines of a page that are not inside a fenced block."""
    lines, inside = [], False
    for line in text.splitlines():
        if FENCE.match(line):
            inside = not inside
        elif not inside:
            lines.append(line)
    return lines


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, no punctuation, hyphens for spaces."""
    text = re.sub(r"[^\w\- ]", "", heading.replace("`", "").strip().lower())
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    found: set[str] = set()
    for line in outside_code(path.read_text(encoding="utf-8")):
        if match := re.match(r"#{1,6}\s+(.*)", line):
            base = slug(match.group(1))
            found |= {base, *(f"{base}-{n}" for n in range(1, 5))}
    return found


def links(path: Path):
    for line in outside_code(path.read_text(encoding="utf-8")):
        for target in LINK.findall(re.sub(r"`[^`]*`", "", line)):
            if not target.startswith(("http://", "https://", "mailto:")):
                yield target


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_every_link_in_a_page_opens_a_file_and_a_heading_that_exist(page):
    broken = []
    for target in links(page):
        name, _, anchor = target.partition("#")
        file = (page.parent / name).resolve() if name else page
        if not file.exists():
            broken.append(f"{target}: no such file")
        elif anchor and file.suffix == ".md" and anchor not in anchors(file):
            broken.append(f"{target}: no such heading")
    assert not broken, "\n".join(broken)


def test_every_page_an_alert_points_to_exists():
    source = (ROOT / "src" / "grid" / "ops" / "watchdog.py").read_text(encoding="utf-8")
    named = set(re.findall(r'"([a-z][a-z-]+\.md)"', source))
    assert named >= {"daily-run-failed.md", "model-error.md", "public-app-down.md"}
    assert not [name for name in named if not (RUNBOOKS / name).exists()]


def test_the_runbook_index_lists_every_runbook_and_the_adr_index_every_decision():
    index = (RUNBOOKS / "README.md").read_text(encoding="utf-8")
    pages = [p.name for p in RUNBOOKS.glob("*.md") if p.name != "README.md"]
    missing = [name for name in pages if f"({name}" not in index]
    assert not missing, f"not in the runbook index: {missing}"
    adrs = ROOT / "docs" / "adr"
    listing = (adrs / "README.md").read_text(encoding="utf-8")
    missing = [p.name for p in adrs.glob("0*.md") if f"({p.name})" not in listing]
    assert not missing, f"not in the decision index: {missing}"


def test_the_document_covers_each_problem_in_the_architecture_documents_runbook_table():
    """EIA down, weather missing, gate blocked, quota, model error, assistant wrong: each has a page."""
    index = (RUNBOOKS / "README.md").read_text(encoding="utf-8").lower()
    for problem in ("eia", "weather", "quality gate", "quota", "model error", "assistant"):
        assert problem in index, problem
    for name in ("assistant-answers-wrongly.md", "quota-or-model-down.md"):
        assert (RUNBOOKS / name).exists(), name


def test_every_script_and_workflow_a_page_tells_you_to_run_exists():
    missing = set()
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        for name in re.findall(r"\bscripts/([a-z_0-9]+\.py)", text):
            if not (ROOT / "scripts" / name).exists():
                missing.add(f"{page.name}: scripts/{name}")
        for name in re.findall(r"\b([a-z-]+)\.yml\b", text):
            workflow = ROOT / ".github" / "workflows" / f"{name}.yml"
            if name in {"daily", "watchdog", "deploy-dev", "ci"} and not workflow.exists():
                missing.add(f"{page.name}: {name}.yml")
    assert not missing, sorted(missing)
