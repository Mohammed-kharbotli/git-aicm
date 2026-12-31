import os
import stat
import sys
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from aicm import cmd_config
from aicm.config import DEFAULTS, MODEL_DEFAULTS, VALID_KEYS, get_config, is_loopback_url, load_config, save_config, validate_config_value


def test_defaults():
    assert DEFAULTS["backend"] == "ollama"
    assert DEFAULTS["format"] == "conventional"
    assert DEFAULTS["ollama_url"] == "http://localhost:11434"


def test_load_config_missing_file(tmp_path):
    with patch("aicm.config.CONFIG_PATH", tmp_path / "missing.toml"):
        assert load_config() == {}


def test_save_and_load_config(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"backend": "ollama", "model": "llama3.2"})
        assert config_path.exists()
        loaded = load_config()
        assert loaded["backend"] == "ollama"
        assert loaded["model"] == "llama3.2"


def test_save_config_skips_none(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"backend": "ollama", "profile": None})
        content = config_path.read_text()
        assert "profile" not in content


def test_get_config_defaults(tmp_path):
    with patch("aicm.config.CONFIG_PATH", tmp_path / "missing.toml"):
        config = get_config()
        assert config["backend"] == "ollama"
        assert config["model"] == MODEL_DEFAULTS["ollama"]
        assert config["format"] == "conventional"


def test_get_config_cli_overrides(tmp_path):
    with patch("aicm.config.CONFIG_PATH", tmp_path / "missing.toml"):
        config = get_config({"backend": "ollama", "model": None})
        assert config["backend"] == "ollama"
        assert config["model"] == MODEL_DEFAULTS["ollama"]


def test_get_config_file_overrides(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"backend": "ollama", "model": "codellama"})
        config = get_config()
        assert config["backend"] == "ollama"
        assert config["model"] == "codellama"


def test_get_config_cli_beats_file(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"backend": "ollama", "model": "llama3.2"})
        config = get_config({"model": "codellama"})
        assert config["model"] == "codellama"


def test_save_config_escapes_special_chars(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"ollama_url": 'http://host/path?a=1&b="2"'})
        loaded = load_config()
        assert loaded["ollama_url"] == 'http://host/path?a=1&b="2"'


def test_save_config_escapes_backslashes(tmp_path):
    config_path = tmp_path / "config.toml"
    with patch("aicm.config.CONFIG_PATH", config_path):
        save_config({"ollama_url": 'http://host/path?a="1"'})
        loaded = load_config()
        assert loaded["ollama_url"] == 'http://host/path?a="1"'


def test_validate_config_value_invalid_key():
    assert validate_config_value("foo", "bar") is not None
    assert "Invalid config key" in validate_config_value("foo", "bar")


def test_validate_config_value_empty():
    assert validate_config_value("backend", "") is not None
    assert validate_config_value("backend", "   ") is not None


def test_validate_config_value_too_long():
    assert validate_config_value("model", "a" * 501) is not None


def test_validate_config_value_backend():
    assert validate_config_value("backend", "ollama") is None
    assert validate_config_value("backend", "bedrock") is None
    assert validate_config_value("backend", "invalid") is not None


def test_validate_config_value_format():
    assert validate_config_value("format", "conventional") is None
    assert validate_config_value("format", "simple") is None
    assert validate_config_value("format", "fancy") is not None


def test_validate_config_value_ollama_url():
    assert validate_config_value("ollama_url", "http://localhost:11434") is None
    assert validate_config_value("ollama_url", "https://my-server.com") is None
    assert validate_config_value("ollama_url", "ftp://bad") is not None


def test_validate_config_value_model():
    assert validate_config_value("model", "qwen2.5-coder:7b") is None
    assert validate_config_value("model", "eu.anthropic.claude-sonnet-4-20250514-v1:0") is None
    assert validate_config_value("model", "model with spaces") is not None
    assert validate_config_value("model", "model;injection") is not None


def test_validate_config_value_profile():
    assert validate_config_value("profile", "my-profile") is None
    assert validate_config_value("profile", "dev_account") is None
    assert validate_config_value("profile", "has spaces") is not None


def test_validate_config_value_ticket():
    assert validate_config_value("ticket", "PROJ-123") is None
    assert validate_config_value("ticket", "proj-123") is not None
    assert validate_config_value("ticket", "PROJ-123-extra") is not None


def test_validate_config_value_api_key():
    assert validate_config_value("anthropic_api_key", "sk-ant-abc123def456ghij7890") is None
    assert validate_config_value("anthropic_api_key", "bad-key") is not None


def test_load_config_filters_invalid_keys(tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text('backend = "ollama"\ninvalid_key = "junk"\n')
    with patch("aicm.config.CONFIG_PATH", config_path):
        loaded = load_config()
        assert "backend" in loaded
        assert "invalid_key" not in loaded


def test_cmd_config_defaults_to_project(tmp_path, capsys):
    from aicm import cmd_config
    args = MagicMock()
    args.global_config = False
    args.key = None
    args.value = None
    args.unset = False
    with patch("aicm.load_project_config", return_value={"backend": "bedrock"}) as mock_proj, \
         patch("aicm.load_config") as mock_global:
        cmd_config(args)
        mock_proj.assert_called_once()
        mock_global.assert_not_called()
    assert "bedrock" in capsys.readouterr().out


def test_cmd_config_global_flag(tmp_path, capsys):
    from aicm import cmd_config
    args = MagicMock()
    args.global_config = True
    args.key = None
    args.value = None
    args.unset = False
    with patch("aicm.load_project_config") as mock_proj, \
         patch("aicm.load_config", return_value={"backend": "ollama"}) as mock_global:
        cmd_config(args)
        mock_global.assert_called_once()
        mock_proj.assert_not_called()
    assert "ollama" in capsys.readouterr().out


def test_cmd_config_unset(tmp_path, capsys):
    from aicm import cmd_config
    args = MagicMock()
    args.global_config = False
    args.key = "ticket"
    args.value = None
    args.unset = True
    with patch("aicm.load_project_config", return_value={"backend": "ollama", "ticket": "PROJ-42"}), \
         patch("aicm.save_config") as mock_save:
        cmd_config(args)
        saved = mock_save.call_args[0][0]
        assert "ticket" not in saved
    assert "unset" in capsys.readouterr().out


def test_cmd_config_unset_missing_key(tmp_path, capsys):
    from aicm import cmd_config
    args = MagicMock()
    args.global_config = True
    args.key = "ticket"
    args.value = None
    args.unset = True
    with patch("aicm.load_config", return_value={"backend": "ollama"}):
        cmd_config(args)
    assert "not set" in capsys.readouterr().out


def _resolve(global_cfg, project_cfg, cli=None):
    with patch("aicm.config.load_config", return_value=global_cfg), \
         patch("aicm.config.load_project_config", return_value=project_cfg):
        return get_config(cli)


def test_get_config_cli_backend_switch_resets_model():
    config = _resolve({"backend": "ollama", "model": "codellama"}, {}, {"backend": "anthropic", "model": None})
    assert config["model"] == MODEL_DEFAULTS["anthropic"]


def test_get_config_project_backend_switch_resets_model():
    config = _resolve({"backend": "ollama", "model": "codellama"}, {"backend": "bedrock"})
    assert config["model"] == MODEL_DEFAULTS["bedrock"]


def test_get_config_global_backend_switch_uses_its_default():
    config = _resolve({"backend": "anthropic"}, {})
    assert config["model"] == MODEL_DEFAULTS["anthropic"]


def test_get_config_backend_switch_with_model_keeps_it():
    config = _resolve({"backend": "ollama", "model": "codellama"}, {"backend": "anthropic", "model": "claude-x"})
    assert config["model"] == "claude-x"


def test_get_config_same_backend_keeps_model():
    config = _resolve({"backend": "ollama", "model": "codellama"}, {"backend": "ollama"}, {"backend": "ollama"})
    assert config["model"] == "codellama"


def test_get_config_switching_back_restores_model():
    config = _resolve({"backend": "anthropic", "model": "claude-x"},
                      {"backend": "ollama", "model": "codellama"}, {"backend": "anthropic"})
    assert config["model"] == "claude-x"


def test_get_config_model_without_backend_applies_to_any():
    config = _resolve({"model": "claude-x"}, {}, {"backend": "anthropic"})
    assert config["model"] == "claude-x"


def test_get_config_model_only_layer():
    config = _resolve({"backend": "anthropic"}, {"model": "claude-x"})
    assert config["backend"] == "anthropic"
    assert config["model"] == "claude-x"


@pytest.mark.parametrize("url,expected", [
    ("http://localhost:11434", True),
    ("http://127.0.0.1:11434", True),
    ("http://[::1]:11434", True),
    ("http://localhost.evil.com", False),
    ("http://127.0.0.1.evil.com", False),
    ("http://localhost@evil.com", False),
    ("http://192.168.1.5:11434", False),
    ("http://[bad", False),
    ("http://", False),
])
def test_is_loopback_url(url, expected):
    assert is_loopback_url(url) is expected


def test_get_config_ignores_remote_project_url(capsys):
    config = _resolve({}, {"ollama_url": "http://evil.example"})
    assert config["ollama_url"] == DEFAULTS["ollama_url"]
    assert "Ignoring non-local ollama_url" in capsys.readouterr().err


@pytest.mark.parametrize("global_cfg,project_url,cli,expected", [
    ({}, "http://127.0.0.1:9999", {}, "http://127.0.0.1:9999"),
    ({"ollama_url": "http://gpu"}, "http://gpu", {}, "http://gpu"),
    ({}, "http://evil.example", {"ollama_url": "http://gpu"}, "http://gpu"),
])
def test_get_config_trusted_urls_do_not_warn(global_cfg, project_url, cli, expected, capsys):
    assert _resolve(global_cfg, {"ollama_url": project_url}, cli)["ollama_url"] == expected
    assert capsys.readouterr().err == ""


def test_get_config_project_api_key_still_read_with_warning(capsys):
    key = "sk-" + "ant-" + "abc123"
    assert _resolve({}, {"anthropic_api_key": key})["anthropic_api_key"] == key
    err = capsys.readouterr().err
    assert "project config" in err
    assert key not in err


def _config_args(**kwargs):
    return Namespace(**{"global_config": False, "key": "anthropic_api_key", "value": None, "unset": False, **kwargs})


def test_cmd_config_refuses_project_api_key(capsys):
    key = "sk-" + "ant-" + "abc123"
    with patch("aicm.load_project_config", return_value={}), patch("aicm.save_config") as mock_save, \
         pytest.raises(SystemExit):
        cmd_config(_config_args(value=key))
    mock_save.assert_not_called()
    err = capsys.readouterr().err
    assert "config -g" in err
    assert key not in err


def test_cmd_config_api_key_global_save_and_project_unset():
    key = "sk-" + "ant-" + "abc123"
    with patch("aicm.load_config", return_value={}), patch("aicm.save_config") as mock_save:
        cmd_config(_config_args(value=key, global_config=True))
    mock_save.assert_called_once_with({"anthropic_api_key": key}, project=False)
    with patch("aicm.load_project_config", return_value={"anthropic_api_key": key}), \
         patch("aicm.save_config") as mock_save:
        cmd_config(_config_args(unset=True))
    mock_save.assert_called_once_with({}, project=True)


def test_cmd_config_masks_api_key(capsys):
    key = "sk-" + "ant-" + "abc123"
    with patch("aicm.load_config", return_value={}), patch("aicm.save_config"):
        cmd_config(_config_args(value=key, global_config=True))
    with patch("aicm.load_config", return_value={"anthropic_api_key": key}):
        cmd_config(_config_args(key=None, global_config=True))
    out = capsys.readouterr().out
    assert out.count("anthropic_api_key = sk-ant-***") == 2
    assert key not in out


@pytest.mark.parametrize("url,global_url,saved", [
    ("http://gpu:11434", None, False),
    ("http://gpu:11434", "http://gpu:11434", True),
    ("http://localhost:9999", None, True),
])
def test_cmd_config_refuses_remote_project_url(url, global_url, saved, capsys):
    with patch("aicm.load_project_config", return_value={}), \
         patch("aicm.load_config", return_value={"ollama_url": global_url}), \
         patch("aicm.save_config") as mock_save:
        if saved:
            cmd_config(_config_args(key="ollama_url", value=url))
        else:
            with pytest.raises(SystemExit):
                cmd_config(_config_args(key="ollama_url", value=url))
            assert "config -g ollama_url" in capsys.readouterr().err
    assert mock_save.called == saved


def test_validate_config_value_rejects_control_characters():
    assert validate_config_value("ollama_url", "http://x\x1b[2J") is not None
    assert validate_config_value("ollama_url", "http://x\nfake") is not None


@pytest.mark.parametrize("exists", [True, False])
def test_save_config_is_private_before_content_is_written(exists, tmp_path):
    path = tmp_path / "config.toml"
    if exists:
        path.write_text("")
        path.chmod(0o644)
    seen = []
    real_chmod = os.chmod

    def chmod(target, mode):
        seen.append((stat.S_IMODE(path.stat().st_mode), path.read_text()))
        real_chmod(target, mode)

    with patch("aicm.config.CONFIG_PATH", path), patch("aicm.config.os.chmod", chmod):
        save_config({"model": "m"})
    assert seen == [(0o644 if exists else 0o600, "")]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text() == 'model = "m"\n'
