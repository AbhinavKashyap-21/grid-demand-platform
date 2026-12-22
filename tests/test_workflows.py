"""The workflows as files: what the document asks of them, checked without running them."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def load(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))


def triggers(doc: dict) -> dict:
    return doc.get("on", doc.get(True))  # YAML 1.1 reads a bare `on` as true


def steps(doc: dict):
    for job in doc["jobs"].values():
        yield from job.get("steps", [])


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_full_commit(path):
    for step in steps(yaml.safe_load(path.read_text(encoding="utf-8"))):
        ref = step.get("uses")
        if ref and not ref.startswith("./"):
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), f"{path.name}: {ref} is not a commit"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_every_workflow_says_what_its_token_may_do_and_never_runs_forks_with_secrets(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert "permissions" in doc, f"{path.name} leaves the token's permissions to the repository default"
    assert "pull_request_target" not in triggers(doc)


def test_the_daily_run_starts_at_ten_past_one_and_the_watchdog_after_the_three_oclock_deadline():
    assert triggers(load("daily.yml"))["schedule"] == [{"cron": "10 13 * * *"}]
    (cron,) = triggers(load("watchdog.yml"))["schedule"]
    minute, hour, *rest = cron["cron"].split()
    assert rest == ["*", "*", "*"] and (int(hour), int(minute)) > (15, 0)


def test_the_watchdog_can_open_issues_and_read_runs_but_holds_no_secret():
    doc = load("watchdog.yml")
    assert doc["permissions"] == {"contents": "read", "actions": "read", "issues": "write"}
    text = (ROOT / ".github" / "workflows" / "watchdog.yml").read_text(encoding="utf-8")
    assert "secrets." not in text, "the check must work with no credential of ours: it looks from outside"
    assert doc["jobs"]["check"]["timeout-minutes"] <= 15


def test_the_snapshot_is_published_only_after_the_run_and_with_its_own_narrow_identity():
    doc = load("daily.yml")
    extract, publish = doc["jobs"]["extract-and-run"], doc["jobs"]["publish"]
    assert publish["needs"] == "extract-and-run" and publish["timeout-minutes"] <= 30
    assert doc["permissions"] == {"contents": "read"}  # the extract job can only read the repository
    assert "permissions" not in extract and publish["permissions"] == {"contents": "write"}
    assert set(publish["env"]) >= {
        "DATABRICKS_HOST",
        "DATABRICKS_CLIENT_ID",
        "DATABRICKS_CLIENT_SECRET",
        "GH_TOKEN",
    }
    assert "SNAPSHOT_CLIENT_ID" in publish["env"]["DATABRICKS_CLIENT_ID"]
    assert "SNAPSHOT_CLIENT_SECRET" in publish["env"]["DATABRICKS_CLIENT_SECRET"]
    assert "SNAPSHOT_" not in str(extract) and "EXTRACT_" not in str(publish)  # each job has only its own key


def test_without_the_snapshot_identity_the_publish_job_says_so_and_does_nothing():
    publish = load("daily.yml")["jobs"]["publish"]
    check, *rest = publish["steps"]
    assert check["id"] == "ready" and "::warning::" in check["run"]
    assert all(step.get("if") == "steps.ready.outputs.go == 'true'" for step in rest)
    commands = [step["run"] for step in rest if "run" in step]
    assert commands.index("python scripts/snapshot.py") < commands.index("python scripts/publish_snapshot.py")


# ---- the bundle: who may manage what, whoever deploys ----


def bundle(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))


def test_every_variable_the_bundle_uses_is_declared():
    declared = set(bundle("databricks.yml")["variables"])
    used = set()
    for path in [ROOT / "databricks.yml", *sorted((ROOT / "resources").glob("*.yml"))]:
        used |= set(re.findall(r"\$\{var\.([a-z_]+)\}", path.read_text(encoding="utf-8")))
    assert used <= declared, sorted(used - declared)


def test_the_daily_job_keeps_the_deployer_and_the_extractor_whoever_deploys():
    """A laptop deploy would lock CI out if sp-deploy were not named: the bundle owns the whole list."""
    job = bundle("resources/daily.job.yml")["resources"]["jobs"]["daily"]
    granted = {(p["level"], p["service_principal_name"]) for p in job["permissions"]}
    assert granted == {("CAN_MANAGE_RUN", "${var.extract_sp_id}"), ("CAN_MANAGE", "${var.deploy_sp_id}")}
    lookups = bundle("databricks.yml")["variables"]
    assert lookups["deploy_sp_id"]["lookup"] == {"service_principal": "sp-deploy"}
    assert lookups["extract_sp_id"]["lookup"] == {"service_principal": "sp-extract"}
