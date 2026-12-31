import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

CONFIG_PATH = Path.home() / ".aicm.toml"
PROJECT_CONFIG_NAME = ".aicm.toml"

VALID_KEYS = {
    "backend", "model", "ollama_url", "profile", "format",
    "anthropic_api_key", "ticket",
}

VALID_BACKENDS = {"ollama", "bedrock", "anthropic"}
VALID_FORMATS = {"conventional", "simple"}

DEFAULTS = {
    "backend": "ollama",
    "model": None,
    "ollama_url": "http://localhost:11434",
    "profile": None,
    "format": "conventional",
}

MODEL_DEFAULTS = {
    "bedrock": "eu.anthropic.claude-sonnet-4-20250514-v1:0",
    "ollama": "qwen2.5-coder:7b",
    "anthropic": "claude-sonnet-4-20250514",
}

BACKEND_DEPS = {
    "bedrock": "boto3",
    "anthropic": "anthropic",
}

_TICKET_RE = re.compile(r"[A-Z][A-Z0-9]+-\d+")


def validate_config_value(key, value):
    if key not in VALID_KEYS:
        return f"Invalid config key: {key}. Valid keys: {', '.join(sorted(VALID_KEYS))}"
    if not isinstance(value, str) or not value.strip():
        return f"Value for '{key}' must be a non-empty string"
    if len(value) > 500:
        return f"Value for '{key}' is too long (max 500 chars)"
    if not value.isprintable():
        return f"Value for '{key}' must not contain control characters"
    if key == "backend" and value not in VALID_BACKENDS:
        return f"Invalid backend: {value}. Use: {', '.join(sorted(VALID_BACKENDS))}"
    if key == "format" and value not in VALID_FORMATS:
        return f"Invalid format: {value}. Use: {', '.join(sorted(VALID_FORMATS))}"
    if key == "ollama_url" and not value.startswith(("http://", "https://")):
        return f"Invalid URL: {value}. Must start with http:// or https://"
    if key == "model" and not re.match(r'^[a-zA-Z0-9._:/-]+$', value):
        return f"Invalid model name: {value}. Only alphanumeric, dots, colons, slashes, hyphens allowed"
    if key == "profile" and not re.match(r'^[a-zA-Z0-9_-]+$', value):
        return f"Invalid profile name: {value}. Only alphanumeric, hyphens, underscores allowed"
    if key == "anthropic_api_key" and not re.match(r'^sk-ant-[a-zA-Z0-9_-]+$', value):
        return "Invalid API key format. Anthropic keys start with 'sk-ant-'"
    if key == "ticket" and not _TICKET_RE.fullmatch(value):
        return f"Invalid ticket format: {value}. Expected: PROJ-123"
    return None


def is_loopback_url(url):
    try:
        host = urlsplit(url).hostname or ""
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _load_toml(path):
    if not path.exists():
        return {}
    if sys.version_info >= (3, 11):
        import tomllib
    else:
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
        filtered = {}
        for k, v in data.items():
            if k not in VALID_KEYS:
                continue
            if validate_config_value(k, v) is None:
                filtered[k] = v
        return filtered
    except Exception:
        return {}


def _get_project_root():
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True
        )
        if result.returncode == 0:
            return Path(result.stdout.strip())
        return None
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


def load_config():
    return _load_toml(CONFIG_PATH)


def load_project_config():
    root = _get_project_root()
    if not root:
        return {}
    return _load_toml(root / PROJECT_CONFIG_NAME)


def save_config(config, project=False):
    if project:
        root = _get_project_root()
        if not root:
            from aicm.utils import err
            err("Not a git repository. Cannot create project config.")
        path = root / PROJECT_CONFIG_NAME
    else:
        path = CONFIG_PATH
    lines = []
    for k, v in config.items():
        if v is not None:
            escaped = str(v).replace('\\', '\\\\').replace('"', '\\"')
            lines.append(f'{k} = "{escaped}"')
    try:
        # Private from the start, and before the content is written if the file exists
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w") as f:
            os.chmod(path, 0o600)
            f.write("\n".join(lines) + "\n")
    except OSError as e:
        from aicm.utils import err
        err(f"Cannot write config to {path}: {e}")


def _drop_untrusted_url(project, global_config, warn):
    """A cloned repository must not be able to redirect diffs to another server."""
    url = project.get("ollama_url")
    if not url or is_loopback_url(url) or url == global_config.get("ollama_url"):
        return project
    if warn:
        print(f"Warning: Ignoring non-local ollama_url from project config: {url}\n"
              f"To use it, run: git aicm config -g ollama_url <url> (or pass --ollama-url)", file=sys.stderr)
    return {k: v for k, v in project.items() if k != "ollama_url"}


def get_config(cli_overrides=None):
    cli = cli_overrides or {}
    global_config = load_config()
    project = load_project_config()
    if project.get("anthropic_api_key"):
        print("Warning: anthropic_api_key is stored in the project config and could be committed. Move it with:\n"
              "  git aicm config -g anthropic_api_key <key>\n"
              "  git aicm config --unset anthropic_api_key", file=sys.stderr)
    project = _drop_untrusted_url(project, global_config, warn=not cli.get("ollama_url"))

    config = dict(DEFAULTS)
    configured_backend = None
    models = []
    for layer in (global_config, project, cli):
        layer = {k: v for k, v in layer.items() if v is not None}
        configured_backend = layer.get("backend", configured_backend)
        if layer.get("model"):
            models.append((configured_backend, layer["model"]))
        config.update(layer)
    # A model only applies to the backend it was set for; one set without any backend always applies
    config["model"] = next(
        (model for backend, model in reversed(models) if backend in (None, config["backend"])),
        MODEL_DEFAULTS.get(config["backend"], ""),
    )
    return config
