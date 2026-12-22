"""Turn the watchdog's findings into GitHub issues: one for each problem, a comment each day it goes on,
closed when it is over. GitHub mails the issues it opens; that is the email the document asks for.
"""

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from grid.ops.watchdog import Finding, Job, Run

LABEL = "watchdog"
RUNBOOKS = "docs/runbooks"
WORKFLOW = "daily.yml"


def moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC) if text else None


def issue_title(finding: Finding) -> str:
    return f"Watchdog: {finding.title}"


def issue_body(finding: Finding, repo: str, run_url: str) -> str:
    link = f"https://github.com/{repo}/blob/main/{RUNBOOKS}/{finding.runbook}"
    book = f"\n\nWhat to do: [{finding.runbook}]({link})" if finding.runbook else ""
    return (
        f"{finding.detail}{book}\n\n"
        f"Found by the daily check ({run_url}). This issue is updated while the problem goes on and closed "
        f"when the check passes again."
    )


@dataclass
class Plan:
    create: list[Finding] = field(default_factory=list)
    update: list[tuple[int, Finding]] = field(default_factory=list)
    close: list[int] = field(default_factory=list)


def plan(findings: list[Finding], open_issues: list[dict]) -> Plan:
    """What to do so that the open issues are exactly the problems found now."""
    alerts = {issue_title(f): f for f in findings if f.alert}
    opened = {issue["title"]: issue["number"] for issue in open_issues}
    return Plan(
        create=[f for title, f in alerts.items() if title not in opened],
        update=[(opened[title], f) for title, f in alerts.items() if title in opened],
        close=[number for title, number in opened.items() if title not in alerts],
    )


class GitHub:
    """The few `gh` commands the check needs. `run` is replaced in tests."""

    def __init__(self, repo: str, run: Callable[..., subprocess.CompletedProcess] = subprocess.run):
        self.repo, self.run = repo, run

    def gh(self, *args: str) -> str:
        done = self.run(["gh", *args, "--repo", self.repo], capture_output=True, text=True, encoding="utf-8")
        if done.returncode != 0:
            raise RuntimeError(f"gh {args[0]} {args[1]} failed: {done.stderr.strip()[:300]}")
        return done.stdout

    def api(self, path: str) -> dict:
        done = self.run(["gh", "api", path], capture_output=True, text=True, encoding="utf-8")
        if done.returncode != 0:
            raise RuntimeError(f"gh api {path.split('?')[0]} failed: {done.stderr.strip()[:300]}")
        return json.loads(done.stdout)

    def daily_run(self, now: datetime) -> Run | None:
        """The newest run of the daily workflow that started today (UTC), with how each of its jobs ended."""
        runs = self.api(f"repos/{self.repo}/actions/workflows/{WORKFLOW}/runs?per_page=10")["workflow_runs"]
        today = [r for r in runs if r["created_at"].startswith(now.date().isoformat())]
        if not today:
            return None
        latest = max(today, key=lambda r: r["created_at"])
        jobs = self.api(f"repos/{self.repo}/actions/runs/{latest['id']}/jobs?per_page=30")["jobs"]
        return Run(
            latest["html_url"],
            {j["name"]: Job(j["conclusion"], moment(j.get("completed_at"))) for j in jobs},
        )

    def open_issues(self) -> list[dict]:
        out = self.gh(
            "issue", "list", "--label", LABEL, "--state", "open", "--limit", "100", "--json", "number,title"
        )
        return json.loads(out or "[]")

    def ensure_label(self) -> None:
        self.gh(
            "label",
            "create",
            LABEL,
            "--color",
            "D93F0B",
            "--force",
            "--description",
            "Opened by the daily check; closed when the problem is over",
        )

    def create(self, title: str, body: str) -> None:
        self.gh("issue", "create", "--title", title, "--body", body, "--label", LABEL)

    def comment(self, number: int, body: str) -> None:
        self.gh("issue", "comment", str(number), "--body", body)

    def close(self, number: int, body: str) -> None:
        self.gh("issue", "close", str(number), "--comment", body)


def apply(findings: list[Finding], github: GitHub, run_url: str) -> list[str]:
    """Do the plan. Every step is tried, and what could not be done is returned: an alert that was not
    delivered is a failure of the check itself."""
    failed: list[str] = []

    def attempt(what: str, action: Callable[[], None]) -> None:
        try:
            action()
        except RuntimeError as error:
            failed.append(f"{what}: {error}")

    try:
        github.ensure_label()
        todo = plan(findings, github.open_issues())
    except RuntimeError as error:
        return [f"could not read the open issues: {error}"]
    for finding in todo.create:
        attempt(
            issue_title(finding),
            lambda f=finding: github.create(issue_title(f), issue_body(f, github.repo, run_url)),
        )
    for number, finding in todo.update:
        attempt(
            f"#{number}",
            lambda n=number, f=finding: github.comment(n, f"Still the case. {f.detail}\n\n{run_url}"),
        )
    for number in todo.close:
        attempt(f"#{number}", lambda n=number: github.close(n, f"The daily check passes again. {run_url}"))
    return failed
