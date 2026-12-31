import os
import re
import subprocess

from aicm.utils import err

TICKET_PATTERN = re.compile(r"[A-Z][A-Z0-9]+-\d+")

# Keep output plain, repo-wide and with a/ b/ prefixes regardless of user config.
# textconv drivers can decrypt files, so they must not run either
_DIFF_CMD = ["git", "-c", "diff.relative=false", "diff", "--src-prefix=a/", "--dst-prefix=b/",
             "--no-color", "--no-ext-diff", "--no-textconv"]


def get_git_dir():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-dir"], capture_output=True, text=True
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


def _staged_or_unstaged(*extra_args):
    try:
        proc = subprocess.run(
            [*_DIFF_CMD, "--staged", *extra_args], capture_output=True, text=True
        )
        if proc.returncode != 0:
            err(f"Git command failed: {proc.stderr.strip()}")
        result = proc.stdout.strip()
        if not result:
            proc = subprocess.run(
                [*_DIFF_CMD, *extra_args], capture_output=True, text=True
            )
            if proc.returncode != 0:
                err(f"Git command failed: {proc.stderr.strip()}")
            result = proc.stdout.strip()
        return result
    except (subprocess.SubprocessError, FileNotFoundError) as e:
        err(f"Git command failed: {e}")
    return ""


def has_staged_changes():
    try:
        proc = subprocess.run(
            [*_DIFF_CMD, "--staged", "--quiet"], capture_output=True, text=True
        )
    except (subprocess.SubprocessError, FileNotFoundError) as e:
        err(f"Git command failed: {e}")
    if proc.returncode not in (0, 1):
        err(f"Git command failed: {proc.stderr.strip()}")
    return proc.returncode == 1


def _has_git_file(*names):
    git_dir = get_git_dir()
    return bool(git_dir) and any(os.path.exists(os.path.join(git_dir, name)) for name in names)


def merge_in_progress():
    return _has_git_file("MERGE_HEAD")


def reset_loses_state():
    """git reset would end a merge, cherry-pick or revert that is in progress."""
    return _has_git_file("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")


def stage_tracked():
    try:
        proc = subprocess.run(["git", "add", "-u"], capture_output=True, text=True)
    except (subprocess.SubprocessError, FileNotFoundError) as e:
        err(f"Git command failed: {e}")
    if proc.returncode != 0:
        err(f"Git command failed: {proc.stderr.strip()}")


def get_diff():
    if not get_git_dir():
        err("Not a git repository. Run this from inside a git project.")
    diff = _staged_or_unstaged()
    if diff and len(diff) > 1_000_000:
        err("Diff is too large (>1MB). Break your changes into smaller commits.")
    return diff


def get_diff_stat():
    stat = _staged_or_unstaged("--stat")
    if stat and len(stat) > 100_000:
        err("Diff stat is too large (>100KB). Break your changes into smaller commits.")
    return stat


def get_ticket():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True
        )
        branch = result.stdout.strip()

        # Validate git command output
        if not branch or result.returncode != 0 or len(branch) > 200:
            return None

        # Additional validation for branch name format
        if not re.match(r'^[a-zA-Z0-9/_.-]+$', branch):
            return None

        # Find all ticket matches and return the first valid one
        matches = TICKET_PATTERN.findall(branch)
        if not matches:
            return None

        # Additional validation - ensure ticket format is reasonable (inclusive bounds)
        ticket = matches[0]
        if len(ticket) < 3 or len(ticket) > 20:
            return None

        return ticket
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
