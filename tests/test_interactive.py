import os
import subprocess
from unittest.mock import patch, call, MagicMock

import pytest

from aicm.interactive import interactive_commit, edit_message, save_message, load_message, clear_message


def test_commit_choice():
    with patch("builtins.input", return_value="c"), \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        interactive_commit("feat: test")
        mock_run.assert_called_once_with(["git", "commit", "-m", "feat: test"], check=True)


def test_reject_choice():
    with patch("builtins.input", return_value="r"), \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        interactive_commit("feat: test")
        mock_run.assert_not_called()


def test_non_tty_skips_prompt(capsys):
    with patch("aicm.interactive.sys") as mock_sys, \
         patch("aicm.interactive.subprocess.run") as mock_run:
        mock_sys.stdin.isatty.return_value = False
        mock_sys.stderr = __import__("sys").stderr
        interactive_commit("feat: test")
        mock_run.assert_not_called()
    assert "Not a terminal" in capsys.readouterr().err


def test_commit_failure_preserves_message():
    inputs = iter(["c", "r"])
    with patch("builtins.input", side_effect=inputs), \
         patch("aicm.interactive.subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("feat: test")


def test_commit_failure_then_skip_hooks():
    inputs = iter(["c", "s"])
    call_count = [0]
    def side_effect(*args, **kwargs):
        call_count[0] += 1
        if call_count[0] == 1:
            raise subprocess.CalledProcessError(1, "git")
    with patch("builtins.input", side_effect=inputs), \
         patch("aicm.interactive.subprocess.run", side_effect=side_effect) as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("feat: test")
        assert mock_run.call_count == 2
        mock_run.assert_called_with(
            ["git", "commit", "-m", "feat: test", "--no-verify"], check=True
        )


def test_commit_failure_then_fix(capsys):
    inputs = iter(["c", "f"])
    with patch("builtins.input", side_effect=inputs), \
         patch("aicm.interactive.subprocess.run", side_effect=subprocess.CalledProcessError(1, "git")), \
         patch("aicm.interactive.save_message", return_value="/tmp/AICM_MSG") as mock_save, \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("feat: test")
        mock_save.assert_called_once_with("feat: test")
    assert "Message saved" in capsys.readouterr().out


def test_save_load_clear_message(tmp_path):
    msg_file = tmp_path / "AICM_MSG"
    with patch("aicm.interactive.get_git_dir", return_value=str(tmp_path)):
        save_message("feat: saved")
        assert msg_file.exists()
        assert load_message() == "feat: saved"
        clear_message()
        assert not msg_file.exists()
        assert load_message() is None


def test_load_message_no_git_dir():
    with patch("aicm.interactive.get_git_dir", return_value=None):
        assert load_message() is None


def test_edit_message(tmp_path):
    with patch.dict(os.environ, {"EDITOR": "true"}):
        result = edit_message("original message")
        assert isinstance(result, str)


def test_skip_ignored_before_failure():
    # Pressing 's' before a failure should be ignored, then 'c' commits normally
    inputs = iter(["s", "c"])
    with patch("builtins.input", side_effect=inputs), \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        interactive_commit("feat: test")
        mock_run.assert_called_once_with(["git", "commit", "-m", "feat: test"], check=True)


def test_fix_ignored_before_failure():
    # Pressing 'f' before a failure should be ignored, then 'r' rejects
    inputs = iter(["f", "r"])
    with patch("builtins.input", side_effect=inputs), \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        interactive_commit("feat: test")
        mock_run.assert_not_called()


def test_invalid_message_cannot_be_committed():
    with patch("builtins.input", side_effect=["c", "r"]) as mock_input, \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("fix: bell \x07")
        assert mock_input.call_count == 2
        mock_run.assert_not_called()


def test_invalid_message_can_be_edited():
    with patch("builtins.input", return_value="e"), \
         patch("aicm.interactive.edit_message", return_value="fix: bell") as mock_edit, \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("fix: bell \x07")
        mock_edit.assert_called_once_with("fix: bell \x07")
        mock_run.assert_called_once_with(["git", "commit", "-m", "fix: bell"], check=True)


def test_invalid_edit_is_kept_for_next_edit():
    too_long = "x" * 2001
    with patch("builtins.input", side_effect=["e", "e"]), \
         patch("aicm.interactive.edit_message", side_effect=[too_long, "fix: short"]) as mock_edit, \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        mock_sys.stderr = MagicMock()
        interactive_commit("fix: original")
        mock_edit.assert_called_with(too_long)
        mock_run.assert_called_once_with(["git", "commit", "-m", "fix: short"], check=True)


def test_shell_syntax_in_message_is_allowed():
    message = "fix: quote ${HOME} and $(pwd)"
    with patch("builtins.input", return_value="c"), \
         patch("aicm.interactive.subprocess.run") as mock_run, \
         patch("aicm.interactive.clear_message"), \
         patch("aicm.interactive.sys") as mock_sys:
        mock_sys.stdin.isatty.return_value = True
        interactive_commit(message)
        mock_run.assert_called_once_with(["git", "commit", "-m", message], check=True)


@pytest.mark.parametrize("editor", ["false", "no-such-editor-aicm"])
def test_editor_failure_returns_to_prompt(editor, capsys):
    with patch.dict(os.environ, {"EDITOR": editor}), \
         patch("builtins.input", side_effect=["e", "r"]) as mock_input, \
         patch("aicm.interactive._try_commit") as mock_commit, \
         patch("aicm.interactive.sys.stdin.isatty", return_value=True):
        interactive_commit("feat: test")
    assert mock_input.call_count == 2
    mock_commit.assert_not_called()
    assert "ditor" in capsys.readouterr().err
