"""Scan existing task work dirs for stored GitHub credentials.

Does NOT print token values. Reports only the file path and that a leak
was found, so stdout can be safely shown to reviewers / in logs.

Usage (from factory/runner/):
    python scripts/check_credentials.py
    python scripts/check_credentials.py --cleanup   # also delete leaky work dirs
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

TOKEN_MARKERS = ("x-access-token:", "ghp_", "github_pat_", "ghs_")


def scan() -> list[Path]:
    """Return .git/config files that embed a credential."""
    leaks: list[Path] = []
    for cfg in config.WORK_ROOT.glob("*/.git/config"):
        try:
            text = cfg.read_text(errors="replace")
        except OSError:
            continue
        if any(marker in text for marker in TOKEN_MARKERS):
            leaks.append(cfg)
    return leaks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cleanup", action="store_true",
                        help="delete work/<issue>/ dirs that contain a leaked token")
    args = parser.parse_args()

    leaks = scan()
    if not leaks:
        print(f"OK: no credential leaks under {config.WORK_ROOT}")
        return 0

    print(f"LEAK: {len(leaks)} work dir(s) have credentials in .git/config:")
    for p in leaks:
        print(f"  - {p}")

    if args.cleanup:
        for p in leaks:
            issue_dir = p.parent.parent  # work/<issue>/
            print(f"deleting {issue_dir}")
            shutil.rmtree(issue_dir, ignore_errors=True)
        print("cleanup done. Re-run tasks to recreate work dirs with the new git_ops.")
    else:
        print("\nRotate the token at https://github.com/settings/tokens, update .env,")
        print("then rerun with --cleanup to remove the leaky work dirs.")

    return 1


if __name__ == "__main__":
    sys.exit(main())
