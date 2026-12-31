import os
import subprocess
import sys
from argparse import Namespace
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from aicm import main, cmd_generate, __version__, MAX_DIFF_LINES
from aicm.completions import bash_completion, zsh_completion


def test_version_flag(capsys):
    with patch("sys.argv", ["git-aicm", "--version"]):
        try:
            main()
        except SystemExit:
            pass
    assert __version__ in capsys.readouterr().out


def test_dry_run_no_interactive(capsys):
    diff = "diff --git a/f.py\n+hello"
    args = MagicMock()
    args.command = None
    args.r_backend = "ollama"
    args.r_model = None
    args.r_ollama_url = None
    args.r_profile = None
    args.r_format = None
    args.r_ticket = None
    args.r_context = None
    args.r_detailed = False
    args.r_dry_run = True

    with patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.load_message", return_value=None), \
         patch("aicm.BACKENDS", {"ollama": lambda p, c: "feat: test"}), \
         patch("aicm.interactive_commit") as mock_ic:
        # Simulate the root-level arg mapping
        args.backend = args.r_backend
        args.model = args.r_model
        args.ollama_url = args.r_ollama_url
        args.profile = args.r_profile
        args.format = args.r_format
        args.ticket = args.r_ticket
        args.context = args.r_context
        args.detailed = args.r_detailed
        args.dry_run = args.r_dry_run
        cmd_generate(args)
        mock_ic.assert_not_called()


def test_diff_truncation(capsys):
    big_diff = "\n".join([f"+line {i}" for i in range(MAX_DIFF_LINES + 100)])
    args = MagicMock()
    args.dry_run = True
    args.detailed = False
    args.ticket = None

    captured_prompt = []

    def fake_backend(prompt, config):
        captured_prompt.append(prompt)
        return "feat: big change"

    with patch("aicm.get_diff", return_value=big_diff), \
         patch("aicm.get_diff_stat", return_value="file.py | 600 +++"), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.load_message", return_value=None), \
         patch("aicm.get_config", return_value={"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ollama_url": "http://localhost:11434"}), \
         patch("aicm.BACKENDS", {"ollama": fake_backend}):
        cmd_generate(args)

    prompt = captured_prompt[0]
    assert "Change summary" in prompt
    assert "file.py | 600" in prompt
    assert "+line 0" in prompt
    assert f"+line {MAX_DIFF_LINES}" not in prompt


def test_keyboard_interrupt(capsys):
    with patch("sys.argv", ["git-aicm"]), \
         patch("aicm.cmd_generate", side_effect=KeyboardInterrupt):
        try:
            main()
        except SystemExit as e:
            assert e.code == 130
    assert "Aborted" in capsys.readouterr().err


def test_saved_message_auto_detect(capsys):
    args = MagicMock()
    args.dry_run = False
    args.detailed = False
    args.ticket = None

    with patch("aicm.load_message", return_value="feat: saved msg"), \
         patch("aicm.sys.stdin.isatty", return_value=True), \
         patch("builtins.input", return_value="c"), \
         patch("aicm._try_commit", return_value=True) as mock_commit, \
         patch("aicm.clear_message") as mock_clear:
        cmd_generate(args)
        mock_commit.assert_called_once_with("feat: saved msg")
        mock_clear.assert_called_once()


def test_saved_message_discard(capsys):
    diff = "diff --git a/f.py\n+hello"
    args = MagicMock()
    args.dry_run = True
    args.detailed = False
    args.ticket = None

    with patch("aicm.load_message", return_value="feat: old msg"), \
         patch("aicm.sys.stdin.isatty", return_value=True), \
         patch("builtins.input", return_value="d"), \
         patch("aicm.clear_message") as mock_clear, \
         patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.get_config", return_value={"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ollama_url": "http://localhost:11434"}), \
         patch("aicm.BACKENDS", {"ollama": lambda p, c: "feat: new msg"}):
        cmd_generate(args)
        mock_clear.assert_called_once()


def test_ticket_priority_branch_over_config(capsys):
    diff = "diff --git a/f.py\n+hello"
    args = MagicMock()
    args.dry_run = True
    args.detailed = False
    args.ticket = None

    with patch("aicm.load_message", return_value=None), \
         patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_ticket", return_value="BRANCH-42"), \
         patch("aicm.get_config", return_value={"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ticket": "CONFIG-99", "ollama_url": "http://localhost:11434"}), \
         patch("aicm.BACKENDS", {"ollama": lambda p, c: "feat: test"}):
        cmd_generate(args)
    out = capsys.readouterr().out
    assert "BRANCH-42" in out
    assert "CONFIG-99" not in out


def test_ticket_priority_config_fallback(capsys):
    diff = "diff --git a/f.py\n+hello"
    args = MagicMock()
    args.dry_run = True
    args.detailed = False
    args.ticket = None

    with patch("aicm.load_message", return_value=None), \
         patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.get_config", return_value={"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ticket": "CONFIG-99", "ollama_url": "http://localhost:11434"}), \
         patch("aicm.BACKENDS", {"ollama": lambda p, c: "feat: test"}):
        cmd_generate(args)
    out = capsys.readouterr().out
    assert "CONFIG-99" in out


def test_ticket_priority_flag_over_branch(capsys):
    diff = "diff --git a/f.py\n+hello"
    args = MagicMock()
    args.dry_run = True
    args.detailed = False
    args.ticket = "FLAG-11"

    with patch("aicm.load_message", return_value=None), \
         patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_ticket", return_value="BRANCH-42"), \
         patch("aicm.get_config", return_value={"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ticket": "CONFIG-99", "ollama_url": "http://localhost:11434"}), \
         patch("aicm.BACKENDS", {"ollama": lambda p, c: "feat: test"}):
        cmd_generate(args)
    out = capsys.readouterr().out
    assert "FLAG-11" in out
    assert "BRANCH-42" not in out
    assert "CONFIG-99" not in out


def test_update_subcommand_errors_in_python():
    with patch("sys.argv", ["git-aicm", "update"]):
        try:
            main()
        except SystemExit:
            pass


@contextmanager
def _unstaged_env(answer=None, tty=True, staged_after=True, still_staged=False, merging=False, **config):
    m = MagicMock()
    m.backend.return_value = "feat: test"
    m.input.side_effect = [answer]
    m.has_staged.side_effect = [False, staged_after, still_staged]
    m.get_diff.side_effect = ["diff --git a/f.py\n+unstaged", "diff --git a/f.py\n+staged"]
    cfg = {"backend": "ollama", "model": "m", "format": "conventional", "context": None, "ollama_url": "http://localhost:11434", **config}
    with patch("aicm.load_message", return_value=None), \
         patch("aicm.sys.stdin.isatty", return_value=tty), \
         patch("builtins.input", m.input), \
         patch("aicm.get_diff", m.get_diff), \
         patch("aicm.has_staged_changes", m.has_staged), \
         patch("aicm.merge_in_progress", return_value=merging), \
         patch("aicm.stage_tracked", m.stage), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.get_config", return_value=cfg), \
         patch("aicm.BACKENDS", {"ollama": m.backend}), \
         patch("aicm.interactive_commit", m.commit):
        yield m


def _args(dry_run=False, ticket=None):
    return Namespace(command=None, dry_run=dry_run, detailed=False, ticket=ticket)


@pytest.mark.parametrize("answer", ["", "y", "YES"])
def test_nothing_staged_accept_stages_and_generates(answer):
    with _unstaged_env(answer) as m:
        cmd_generate(_args())
    m.stage.assert_called_once()
    assert "+staged" in m.backend.call_args[0][0]
    m.commit.assert_called_once()


@pytest.mark.parametrize("answer", ["n", "whatever", EOFError])
def test_nothing_staged_decline_sends_nothing(answer):
    with _unstaged_env(answer) as m:
        cmd_generate(_args())
    m.stage.assert_not_called()
    m.backend.assert_not_called()
    m.commit.assert_not_called()


def test_nothing_staged_after_staging_sends_nothing():
    with _unstaged_env("y", staged_after=False) as m, pytest.raises(SystemExit):
        cmd_generate(_args())
    m.backend.assert_not_called()


@pytest.mark.parametrize("dry_run,tty", [(True, True), (False, False)])
def test_nothing_staged_preview_never_stages(dry_run, tty):
    with _unstaged_env(tty=tty) as m:
        cmd_generate(_args(dry_run=dry_run))
    m.input.assert_not_called()
    m.stage.assert_not_called()
    assert "+unstaged" in m.backend.call_args[0][0]


@pytest.mark.parametrize("ticket,config", [
    ("bad", {}),
    (None, {"backend": "nope"}),
    (None, {"format": "nope"}),
    (None, {"context": "x" * 501}),
    (None, {"ollama_url": "foo"}),
])
def test_invalid_input_rejected_before_staging_prompt(ticket, config):
    with _unstaged_env("y", **config) as m, pytest.raises(SystemExit):
        cmd_generate(_args(ticket=ticket))
    m.input.assert_not_called()
    m.stage.assert_not_called()


def test_merge_in_progress_never_offers_to_stage(capsys):
    with _unstaged_env("y", merging=True) as m, pytest.raises(SystemExit):
        cmd_generate(_args())
    m.input.assert_not_called()
    m.stage.assert_not_called()
    m.backend.assert_not_called()
    assert "git commit" in capsys.readouterr().err


@pytest.mark.parametrize("failure", [SystemExit(1), KeyboardInterrupt()])
def test_still_staged_notice_when_generation_fails(failure, capsys):
    with _unstaged_env("y", still_staged=True) as m, pytest.raises(type(failure)):
        m.backend.side_effect = failure
        cmd_generate(_args())
    assert "still staged" in capsys.readouterr().err


@pytest.mark.parametrize("still_staged", [True, False])
def test_still_staged_notice_only_without_commit(still_staged, capsys):
    with _unstaged_env("y", still_staged=still_staged):
        cmd_generate(_args())
    assert ("still staged" in capsys.readouterr().err) == still_staged


FAKE_SECRET = "AKIA" + "ABCDEFGH" * 2
LOCAL = {"backend": "ollama", "model": "m", "ollama_url": "http://localhost:11434"}


@contextmanager
def _secret_env(config, answer=None, tty=True, diff=f"diff --git a/f.py b/f.py\n+{FAKE_SECRET}"):
    m = MagicMock()
    m.backend.return_value = "feat: test"
    m.input.side_effect = [answer]
    cfg = {"format": "conventional", "context": None, "anthropic_api_key": "key", **LOCAL, **config}
    with patch("aicm.load_message", return_value=None), \
         patch("aicm.sys.stdin.isatty", return_value=tty), \
         patch("builtins.input", m.input), \
         patch("aicm.get_diff", return_value=diff), \
         patch("aicm.get_diff_stat", return_value="stat"), \
         patch("aicm.has_staged_changes", return_value=True), \
         patch("aicm.get_ticket", return_value=None), \
         patch("aicm.get_config", m.get_config), \
         patch("aicm.BACKENDS", {cfg["backend"]: m.backend}), \
         patch("aicm.interactive_commit", m.commit):
        m.get_config.return_value = cfg
        yield m


REMOTE = [
    {"backend": "anthropic"},
    {"backend": "bedrock", "model": "eu.anthropic.m"},
    {"ollama_url": "http://gpu.example"},
    {"model": "gemma4:cloud"},
    {"model": "gpt-oss:120b-cloud"},
]


@pytest.mark.parametrize("config", REMOTE)
@pytest.mark.parametrize("answer", ["", "n", EOFError])
def test_secret_declined_never_calls_backend(config, answer, capsys):
    with _secret_env(config, answer) as m:
        cmd_generate(_args())
    m.backend.assert_not_called()
    m.commit.assert_not_called()
    out, err = capsys.readouterr()
    assert "AWS access key" in err
    assert "still staged" in err
    assert FAKE_SECRET not in out + err


@pytest.mark.parametrize("config", REMOTE)
def test_secret_accepted_calls_backend(config):
    with _secret_env(config, "y") as m:
        cmd_generate(_args())
    m.backend.assert_called_once()


def test_secret_declined_never_suggests_reset_of_own_staging(capsys):
    with _secret_env({"backend": "anthropic"}, "n"):
        cmd_generate(_args())
    err = capsys.readouterr().err
    assert "still staged" in err
    assert "git reset" not in err


@pytest.mark.parametrize("loses_state", [True, False])
def test_reset_only_suggested_when_safe(loses_state, capsys):
    with _unstaged_env("y", still_staged=True), patch("aicm.reset_loses_state", return_value=loses_state):
        cmd_generate(_args())
    assert ("git reset" in capsys.readouterr().err) != loses_state


@pytest.mark.parametrize("config", [
    {"backend": "anthropic", "anthropic_api_key": None},
    {"backend": "bedrock", "model": "gpt-4"},
])
def test_unusable_backend_config_rejected_before_any_prompt(config, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with _secret_env(config) as m, pytest.raises(SystemExit):
        cmd_generate(_args())
    m.input.assert_not_called()
    m.backend.assert_not_called()


def test_secret_without_terminal_stops(capsys):
    with _secret_env({"backend": "anthropic"}, tty=False) as m, pytest.raises(SystemExit):
        cmd_generate(_args())
    m.input.assert_not_called()
    m.backend.assert_not_called()
    assert "--allow-secrets" in capsys.readouterr().err


def test_secret_with_local_ollama_warns_and_continues(capsys):
    with _secret_env({}) as m:
        cmd_generate(_args())
    m.input.assert_not_called()
    m.backend.assert_called_once()
    assert "Possible secrets" in capsys.readouterr().err


def test_secret_beyond_truncation_is_found():
    diff = "diff --git a/f.py b/f.py\n" + "+x\n" * (MAX_DIFF_LINES + 100) + f"+{FAKE_SECRET}"
    with _secret_env({"backend": "anthropic"}, "n", diff=diff) as m:
        cmd_generate(_args())
    m.backend.assert_not_called()


def test_secret_in_context_is_found():
    with _secret_env({"backend": "anthropic", "context": FAKE_SECRET}, "n", diff="diff --git a/f b/f\n+x") as m:
        cmd_generate(_args())
    m.backend.assert_not_called()


@pytest.mark.parametrize("argv", [["--allow-secrets"], ["generate", "--allow-secrets"]])
def test_allow_secrets_skips_check(argv):
    with _secret_env({"backend": "anthropic"}) as m, patch("sys.argv", ["git-aicm", *argv]), \
         patch("aicm.update.check_for_update", return_value=None):
        main()
    m.input.assert_not_called()
    m.backend.assert_called_once()
    assert "allow_secrets" not in m.get_config.call_args[0][0]


@pytest.mark.parametrize("completion", [bash_completion, zsh_completion])
def test_completions_include_allow_secrets(completion):
    assert "--allow-secrets" in completion()


def _run_launcher(tmp_path, plant=()):
    root = Path(__file__).resolve().parent.parent
    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    pip = venv / "bin" / "pip"
    pip.write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/pip.log"\n')
    pip.chmod(0o755)

    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "boto3.py").write_text("raise ImportError\n")
    paths = [str(stubs), str(root)]
    if sys.version_info < (3, 11):
        import tomli
        paths.append(str(Path(tomli.__file__).parent.parent))
    site_packages = next(venv.glob("lib/python*/site-packages"))
    (site_packages / "aicm-test.pth").write_text("\n".join(paths) + "\n")

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / ".aicm.toml").write_text('backend = "bedrock"\n')
    for name in plant:
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text(f'open(r"{tmp_path}/planted", "w").close()\n')

    env = {**os.environ, "HOME": str(tmp_path), "AICM_VENV": str(venv)}
    result = subprocess.run([str(root / "git-aicm"), "generate", "--help"], cwd=repo, env=env,
                            check=True, capture_output=True, text=True)
    assert "--ollama-url" in result.stdout
    assert (tmp_path / "pip.log").read_text().split() == ["install", "--quiet", "boto3"]


def test_launcher_installs_sdk_for_project_backend(tmp_path):
    _run_launcher(tmp_path)


def test_launcher_ignores_modules_in_current_directory(tmp_path):
    _run_launcher(tmp_path, plant=["aicm/__init__.py", "aicm/__main__.py", "boto3/__init__.py"])
    assert not (tmp_path / "planted").exists()
