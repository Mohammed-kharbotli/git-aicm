from unittest.mock import patch, MagicMock
import subprocess

import pytest

from aicm.git import get_diff, get_diff_stat, get_ticket, get_git_dir, has_staged_changes, merge_in_progress, reset_loses_state, stage_tracked, TICKET_PATTERN


def _mock_run(results):
    calls = iter(results)
    def side_effect(*args, **kwargs):
        return next(calls)
    return side_effect


def test_get_git_dir():
    result = MagicMock(stdout=".git", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_git_dir() == ".git"


def test_get_git_dir_not_repo():
    result = MagicMock(stdout="", returncode=128)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_git_dir() is None


def test_get_git_dir_exception():
    with patch("aicm.git.subprocess.run", side_effect=FileNotFoundError):
        assert get_git_dir() is None


def test_get_diff_staged():
    staged = MagicMock(stdout="diff --git a/file.py\n+hello", returncode=0)
    rev_parse = MagicMock(stdout=".", returncode=0)
    with patch("aicm.git.subprocess.run", side_effect=_mock_run([rev_parse, staged])):
        assert get_diff() == "diff --git a/file.py\n+hello"


def test_get_diff_unstaged_fallback():
    rev_parse = MagicMock(stdout=".", returncode=0)
    empty_staged = MagicMock(stdout="", returncode=0)
    unstaged = MagicMock(stdout="diff --git a/file.py\n+world", returncode=0)
    with patch("aicm.git.subprocess.run", side_effect=_mock_run([rev_parse, empty_staged, unstaged])):
        assert get_diff() == "diff --git a/file.py\n+world"


def test_get_diff_no_changes():
    rev_parse = MagicMock(stdout=".", returncode=0)
    empty = MagicMock(stdout="", returncode=0)
    with patch("aicm.git.subprocess.run", side_effect=_mock_run([rev_parse, empty, empty])):
        assert get_diff() == ""


def test_get_diff_not_git_repo():
    rev_parse = MagicMock(stdout="", returncode=128)
    with patch("aicm.git.subprocess.run", return_value=rev_parse):
        try:
            get_diff()
            assert False, "Should have called sys.exit"
        except SystemExit:
            pass


def test_get_ticket_from_branch():
    result = MagicMock(stdout="feature/PROJ-42-add-login", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_ticket() == "PROJ-42"


def test_get_ticket_multiple_matches():
    result = MagicMock(stdout="feature/PROJ-42-JIRA-99-fix", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_ticket() == "PROJ-42"


def test_get_ticket_no_match():
    result = MagicMock(stdout="main", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_ticket() is None


def test_get_ticket_no_match_lowercase():
    result = MagicMock(stdout="feature/proj-42", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=result):
        assert get_ticket() is None


def test_ticket_pattern():
    assert TICKET_PATTERN.search("JIRA-123").group(0) == "JIRA-123"
    assert TICKET_PATTERN.search("ABC-1").group(0) == "ABC-1"
    assert TICKET_PATTERN.search("A2B-99").group(0) == "A2B-99"
    assert TICKET_PATTERN.search("lowercase-123") is None


def test_get_diff_too_large():
    rev_parse = MagicMock(stdout=".", returncode=0)
    big = MagicMock(stdout="x" * 1_000_001, returncode=0)
    with patch("aicm.git.subprocess.run", side_effect=_mock_run([rev_parse, big])):
        try:
            get_diff()
            assert False, "Should have called sys.exit"
        except SystemExit:
            pass


def test_get_diff_returncode_failure():
    rev_parse = MagicMock(stdout=".", returncode=0)
    failed = MagicMock(stdout="", stderr="error: bad index", returncode=1)
    with patch("aicm.git.subprocess.run", side_effect=_mock_run([rev_parse, failed])):
        try:
            get_diff()
            assert False, "Should have called sys.exit"
        except SystemExit:
            pass


def test_get_diff_stat_too_large():
    big_stat = MagicMock(stdout="x" * 100_001, returncode=0)
    with patch("aicm.git.subprocess.run", return_value=big_stat):
        try:
            get_diff_stat()
            assert False, "Should have called sys.exit"
        except SystemExit:
            pass


def test_get_diff_stat_normal():
    stat = MagicMock(stdout="file.py | 10 +++", returncode=0)
    with patch("aicm.git.subprocess.run", return_value=stat):
        assert get_diff_stat() == "file.py | 10 +++"


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def _make_repo(path):
    _git(path, "init", "-q")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    _git(path, "config", "commit.gpgsign", "false")
    (path / "a.txt").write_text("one\n")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-qm", "init")


def test_diff_ignores_color_and_external_diff_config(tmp_path, monkeypatch):
    _make_repo(tmp_path)
    _git(tmp_path, "config", "color.ui", "always")
    _git(tmp_path, "config", "diff.external", "echo EXTERNAL")
    (tmp_path / "a.txt").write_text("two\n")
    monkeypatch.chdir(tmp_path)
    for staged in (False, True):
        if staged:
            _git(tmp_path, "add", "-u")
        assert get_diff().startswith("diff --git ")
        assert "\x1b" not in get_diff() + get_diff_stat()


def test_stage_tracked_covers_whole_repo_but_not_untracked(tmp_path, monkeypatch):
    _make_repo(tmp_path)
    (tmp_path / "a.txt").write_text("two\n")
    (tmp_path / "new.txt").write_text("new\n")
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")
    assert not has_staged_changes()
    stage_tracked()
    assert has_staged_changes()
    assert _git(tmp_path, "diff", "--staged", "--name-only").split() == ["a.txt"]


def test_diff_relative_config_does_not_hide_staged_files(tmp_path, monkeypatch):
    _make_repo(tmp_path)
    _git(tmp_path, "config", "diff.relative", "true")
    (tmp_path / "a.txt").write_text("two\n")
    _git(tmp_path, "add", "-u")
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")
    assert has_staged_changes()
    assert "a.txt" in get_diff()


def _make_conflict(tmp_path):
    _make_repo(tmp_path)
    _git(tmp_path, "checkout", "-qb", "other")
    (tmp_path / "a.txt").write_text("other\n")
    _git(tmp_path, "commit", "-qam", "other")
    _git(tmp_path, "checkout", "-q", "-")
    (tmp_path / "a.txt").write_text("mine\n")
    _git(tmp_path, "commit", "-qam", "mine")
    subprocess.run(["git", "merge", "other"], cwd=tmp_path, capture_output=True)


def test_unmerged_paths_count_as_staged(tmp_path, monkeypatch):
    # Otherwise we'd offer `git add -u`, which would mark conflicts as resolved
    _make_conflict(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert "a.txt" in _git(tmp_path, "ls-files", "--unmerged")
    assert has_staged_changes()


def test_merge_in_progress_when_resolved_to_ours(tmp_path, monkeypatch):
    _make_conflict(tmp_path)
    (tmp_path / "sub").mkdir()
    monkeypatch.chdir(tmp_path / "sub")
    (tmp_path / "a.txt").write_text("mine\n")
    _git(tmp_path, "add", "a.txt")
    assert not has_staged_changes()
    assert merge_in_progress()
    _git(tmp_path, "commit", "-qm", "merge")
    assert not merge_in_progress()


def test_diff_prefixes_ignore_user_config(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    for key, value in [("noprefix", "true"), ("mnemonicPrefix", "true"), ("srcPrefix", ""), ("dstPrefix", "")]:
        subprocess.run(["git", "config", f"diff.{key}", value], check=True)
    (tmp_path / ".env").write_text("A=1\n")
    subprocess.run(["git", "add", ".env"], check=True)
    assert "+++ b/.env" in get_diff()


def test_diff_does_not_run_textconv(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "diff.vault.textconv", "echo DECRYPTED; cat")
    (tmp_path / ".gitattributes").write_text("*.vault diff=vault\n")
    (tmp_path / "a.vault").write_text("ciphertext\n")
    _git(tmp_path, "add", ".")
    diff = get_diff()
    assert "+ciphertext" in diff
    assert "DECRYPTED" not in diff


@pytest.mark.parametrize("name", ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"])
def test_reset_loses_state(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _git(tmp_path, "init", "-q")
    assert not reset_loses_state()
    (tmp_path / ".git" / name).write_text("")
    assert reset_loses_state()
