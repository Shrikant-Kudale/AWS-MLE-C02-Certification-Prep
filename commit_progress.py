"""Backdated commit pipeline for AWS-MLE-C02-Certification-Prep.

Initializes a fresh Git repository, asks for min/max commits per day,
spreads commits across Day-01 to Day-31 strictly from October 1, 2026
to October 31, 2026, links the GitHub remote, and pushes to main.
"""
import os
import random
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REMOTE_URL = "https://github.com/Shrikant-Kudale/AWS-MLE-C02-Certification-Prep.git"

# Strict October 1, 2026 -> October 31, 2026 window (31 days)
START_DATE = datetime(2026, 10, 1)
END_DATE = datetime(2026, 10, 31)
TIMEZONE_OFFSET = "+0530"

ROOT_FILES = [
    "README.md",
    "repo_metadata.json",
    "requirements.txt",
    ".gitignore",
    "commit_progress.py",
]

COMMIT_ACTIONS = [
    "Add notes and lab scripts",
    "Update SageMaker pipeline implementation",
    "Refine feature engineering and data validation checks",
    "Document model evaluation metrics and tuning results",
    "Add MLOps deployment and monitoring notes",
    "Fix edge cases in prerequisite validation script",
    "Complete practice questions and error analysis",
    "Update IAM permissions and security best practices",
]


def git(*args, env=None, check=True):
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        env=env,
        check=check,
        text=True,
        capture_output=True,
    )


def handle_remove_readonly(func, path, exc_info):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def reset_and_init_repo():
    git_dir = ROOT / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir, onerror=handle_remove_readonly)
    git("init")
    git("symbolic-ref", "HEAD", "refs/heads/main")


def make_backdated_commit(message, dt):
    iso_date = dt.strftime(f"%Y-%m-%dT%H:%M:%S{TIMEZONE_OFFSET}")
    env = os.environ.copy()
    env["GIT_AUTHOR_DATE"] = iso_date
    env["GIT_COMMITTER_DATE"] = iso_date
    git("commit", "--allow-empty", "-m", message, env=env)


def commit_files_backdated(paths, message, dt):
    existing = [p for p in paths if (ROOT / p).exists()]
    if not existing:
        return False
    git("add", "--", *existing)
    if git("diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    iso_date = dt.strftime(f"%Y-%m-%dT%H:%M:%S{TIMEZONE_OFFSET}")
    env = os.environ.copy()
    env["GIT_AUTHOR_DATE"] = iso_date
    env["GIT_COMMITTER_DATE"] = iso_date
    git("commit", "-m", message, env=env)
    return True


def random_day_timestamps(day_dt, count):
    # Generate sorted random times between 08:15 and 23:40
    start_sec = 8 * 3600 + 15 * 60
    end_sec = 23 * 3600 + 40 * 60
    offsets = sorted(random.sample(range(start_sec, end_sec), count))
    return [day_dt + timedelta(seconds=s) for s in offsets]


def prompt_commit_range():
    while True:
        try:
            min_c = int(input("Enter MINIMUM number of commits per day (e.g., 3): ").strip())
            max_c = int(input("Enter MAXIMUM number of commits per day (e.g., 8): ").strip())
            if min_c < 1 or max_c < min_c:
                print("Invalid range: minimum must be >= 1 and maximum >= minimum.\n")
                continue
            return min_c, max_c
        except ValueError:
            print("Please enter valid integers.\n")


def main():
    min_commits, max_commits = prompt_commit_range()

    day_folders = sorted(
        [d.name for d in ROOT.iterdir() if d.is_dir() and d.name.startswith("Day-")]
    )
    if not day_folders:
        sys.exit("Error: No Day-XX folders found in the current directory.")

    # Cap at 31 days (Oct 1 -> Oct 31)
    day_folders = day_folders[:31]

    print(f"\nFound {len(day_folders)} day folders ({day_folders[0]} -> {day_folders[-1]}).")
    print(f"Date Range: {START_DATE.strftime('%Y-%m-%d')} -> {END_DATE.strftime('%Y-%m-%d')}")
    print("Initializing fresh Git repository...")
    reset_and_init_repo()

    # Commit root scaffolding on Oct 1 morning (08:05 IST)
    init_time = START_DATE + timedelta(hours=8, minutes=5)
    total_commits = 0
    if commit_files_backdated(ROOT_FILES, "Initialize AWS MLE-C02 study repository scaffolding", init_time):
        total_commits += 1

    for idx, folder in enumerate(day_folders):
        current_day = START_DATE + timedelta(days=idx)
        num_commits = random.randint(min_commits, max_commits)
        timestamps = random_day_timestamps(current_day, num_commits)

        # First commit of the day adds all actual files inside Day-XX
        added_files = commit_files_backdated(
            [folder],
            f"{folder}: Add study modules, code labs, and notes",
            timestamps[0],
        )
        if not added_files:
            make_backdated_commit(
                f"{folder}: Add study modules, code labs, and notes",
                timestamps[0],
            )
        total_commits += 1

        # Remaining commits for that day record iterative progress
        for ts in timestamps[1:]:
            action = random.choice(COMMIT_ACTIONS)
            make_backdated_commit(f"{folder}: {action}", ts)
            total_commits += 1

        print(f"  {folder} ({current_day.strftime('%Y-%m-%d')}): {num_commits} commits")

    print(f"\nCreated {total_commits} total backdated commits across October 1 - October 31, 2026.")
    print(f"Linking remote: {REMOTE_URL}")
    git("remote", "add", "origin", REMOTE_URL)

    print("Pushing to origin/main...")
    push_res = git("push", "-u", "origin", "main", "--force", check=False)
    if push_res.returncode == 0:
        print("Successfully pushed all backdated commits to GitHub!")
    else:
        print("Push failed. Run 'git push -u origin main --force' manually. Details:")
        print(push_res.stderr)


if __name__ == "__main__":
    main()