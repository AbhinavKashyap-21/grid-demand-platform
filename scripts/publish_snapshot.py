"""Put the snapshot folder on the repository's `snapshot` release, where the public demo reads it.

    python scripts/publish_snapshot.py [--folder data/snapshot] [--repo owner/name] [--tag snapshot]
                                       [--dry-run]

Needs the GitHub CLI, signed in or with GH_TOKEN, with write access to the repository's contents. The files
are checked against their manifest first and uploaded before it, so a reader that sees a new manifest finds
the files it names. The release is replaced every day, so nobody should link to one of its files. It is marked
a pre-release so that GitHub does not show a data file as the repository's latest version.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from grid import publish  # noqa: E402

NOTES = (
    "Daily snapshot of the data behind the Grid Demand dashboard. It is replaced every day, so do not link "
    "to these files. Built {built}.\n\n"
    "The public demo reads the files from here. Demand and generation: U.S. Energy Information "
    "Administration (EIA). Weather: Open-Meteo.com (CC BY 4.0)."
)


def gh(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", check=check)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--folder", type=Path, default=ROOT / "data" / "snapshot")
    parser.add_argument("--repo", help="owner/name; by default the repository of this checkout")
    parser.add_argument("--tag", default="snapshot")
    parser.add_argument("--dry-run", action="store_true", help="check the folder and say what would happen")
    args = parser.parse_args()

    manifest = publish.read_manifest(args.folder)
    if manifest is None:
        sys.exit(f"{args.folder} has no valid manifest. Run scripts/snapshot.py first.")
    if wrong := publish.problems(args.folder, manifest):
        sys.exit("The folder does not match its manifest:\n  " + "\n  ".join(wrong))
    repo = args.repo or gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").stdout.strip()
    files = [str(args.folder / name) for name in publish.names()]
    print(f"{len(files)} files built {manifest['built_at']} for release '{args.tag}' of {repo}")
    if args.dry_run:
        print("dry run: nothing uploaded")
        return

    notes = NOTES.format(built=manifest["built_at"])
    if gh("release", "view", args.tag, "--repo", repo, check=False).returncode != 0:
        gh("release", "create", args.tag, "--repo", repo, "--title", "Daily snapshot", "--notes", notes,
           "--prerelease")
        print("created the release")
    else:
        gh("release", "edit", args.tag, "--repo", repo, "--notes", notes, "--prerelease")
    gh("release", "upload", args.tag, "--repo", repo, "--clobber", *files)
    gh("release", "upload", args.tag, "--repo", repo, "--clobber", str(args.folder / publish.MANIFEST))
    print(f"published: https://github.com/{repo}/releases/download/{args.tag}/{publish.MANIFEST}")


if __name__ == "__main__":
    main()
