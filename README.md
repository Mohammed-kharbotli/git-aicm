# git-aicm

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/Mohammed-kharbotli/git-aicm/actions/workflows/ci.yml/badge.svg)](https://github.com/Mohammed-kharbotli/git-aicm/actions/workflows/ci.yml)

Stop writing commit messages. Let AI read your diff and do the boring part — you just hit `c` to commit. 🚀

`git add . && git aicm` — that's it. Your diff goes to an LLM, a commit message streams back in real time, and you choose: commit, edit, or reject.

The default backend is **Ollama** with **qwen2.5-coder:7b** — fully local, fully free, no API keys needed.

> **Warning:** With a [remote backend](#what-leaves-your-machine), your diff, file names and `--context` leave your machine. This applies to Anthropic, Bedrock, a non-local `ollama_url`, and Ollama cloud models.

## Prerequisites

- Python 3.9+
- Git
- [Ollama](https://ollama.com) (default backend — local, free, no API keys)
- macOS or Linux (Windows users: use [WSL](https://learn.microsoft.com/en-us/windows/wsl/install))

**Install Ollama:**
```bash
# macOS (Homebrew)
brew install ollama

# Linux
curl -fsSL https://ollama.com/install.sh | sh

# Or download from https://ollama.com/download
```

Then pull the default model and start the server:
```bash
ollama pull qwen2.5-coder:7b
ollama serve
```

> **Note:** `git aicm setup` will offer to pull the model for you if it's not already available.

**Install Python:**
```bash
# macOS (Homebrew)
brew install python

# Ubuntu/Debian
sudo apt install python3 python3-pip python3-venv

# Windows (WSL)
# Install WSL, then follow the Ubuntu/Debian instructions above
```

## Installation

### Quick Install (Recommended)

Install with a single command:

```bash
curl -fsSL https://raw.githubusercontent.com/Mohammed-kharbotli/git-aicm/main/install.sh | bash
```

This will:
- Download and install git-aicm to `~/.local/share/git-aicm`
- Verify download integrity (checks essential files + SHA256 checksum), and stop if the checksum doesn't match
- Create a symlink in `~/.local/bin/git-aicm`
- Verify the installation
- Show next steps

### Manual Installation

1. Clone this repository:
```bash
git clone https://github.com/Mohammed-kharbotli/git-aicm.git
cd git-aicm
```

2. Make it available as a git subcommand:
```bash
ln -s "$(pwd)/git-aicm" /usr/local/bin/git-aicm
```

3. Run the setup wizard:
```bash
git aicm setup
```

The setup wizard will automatically create a Python virtual environment and install dependencies.

## Alternative Installation

If you prefer to manage the Python environment yourself:

```bash
# Bedrock users
pip install .[bedrock]

# Anthropic API users
pip install .[anthropic]

# Ollama users (no additional dependencies needed)
pip install .
```

Then symlink the installed executable:

```bash
ln -s /path/to/installed/git-aicm /usr/local/bin/git-aicm
```

## Uninstall

To remove git-aicm:

```bash
# Remove installation directory
rm -rf ~/.local/share/git-aicm

# Remove symlink
rm ~/.local/bin/git-aicm

# Remove venv
rm -rf ~/.venvs/git-aicm

# Remove config (optional)
rm ~/.aicm.toml

# Remove cache (optional)
rm -rf ~/.cache/git-aicm
```

## Usage

```bash
# stage your changes first
git add .

# generate a commit message (default: Ollama)
git aicm

# provide context so the AI knows *why* you're making the change
git aicm --context "fixing deprecation warnings for v2 migration"

# include bullet points explaining the changes
git aicm --detailed

# use Bedrock instead
git aicm --backend bedrock

# use a specific model
git aicm --backend ollama --model codellama

# dry run (print message without committing)
git aicm --dry-run

# skip the secret check
git aicm --allow-secrets
```

If nothing is staged, you'll be asked whether to stage all tracked changes (`git add -u`). Untracked files are never added, and answering no exits without sending anything. If you stage this way but don't commit, the changes stay staged. With `--dry-run` or without a terminal, unstaged changes are previewed and nothing is staged.

After generating, you'll be prompted to:
- **c** — commit with the generated message
- **e** — edit the message in your `$EDITOR` before committing
- **r** — reject and abort

If a commit fails (e.g. a pre-commit hook rejects it), the message is preserved and you can retry, edit, skip hooks, fix later, or reject. A message that is too long or contains control characters must be edited before it can be committed.

Choosing **f** (fix & retry later) saves the message to `.git/AICM_MSG` and exits so you can fix your code. Next time you run `git aicm`, it automatically detects the saved message and offers to commit, edit, or discard it.

## Configuration

Run the interactive setup wizard:

```bash
git aicm setup
```

This will:
1. Ask for your preferred backend and model
2. Pull the Ollama model (if not already available) or verify credentials
3. Save your config to `~/.aicm.toml`

### View or change individual settings:

```bash
# view all settings
git aicm config

# view a single setting
git aicm config backend

# set a single setting
git aicm config backend ollama
git aicm config model codellama
git aicm config format simple

# remove a setting
git aicm config --unset ticket
git aicm config -g --unset ticket
```

### Project-level config

Config commands default to project-level (`.aicm.toml` in the repository root). Use `--global` (or `-g`) to target the global config:

```bash
# set a project-specific backend (default)
git aicm config backend bedrock

# view project config
git aicm config

# set a global setting
git aicm config -g backend ollama

# view global config
git aicm config -g
```

Priority: CLI args > project config > global config > defaults.

A model only applies to the backend it was set for. If you switch to a backend that has no model configured, its default model is used. A model set without any backend applies to every backend.

A non-local `ollama_url` in a project config is ignored with a warning, so a cloned repository can't point git-aicm at its own server. Set it globally with `-g` or pass `--ollama-url`. A project config can still select a remote backend or an Ollama cloud model, so check `.aicm.toml` in repositories you don't trust.

### Manual config file

Create `~/.aicm.toml` (global) or `<repo-root>/.aicm.toml` (project):

```toml
backend = "ollama"
model = "qwen2.5-coder:7b"
ollama_url = "http://localhost:11434"
profile = "my-aws-profile"
format = "conventional"
```

CLI arguments override the config file:

```bash
# uses ollama from config, but overrides the model
git aicm --model codellama
```

## Commit Message Formats

| Format | Description | Example |
|--------|-------------|---------|
| `conventional` (default) | Conventional Commits | `fix(auth): validate token expiry` |
| `simple` | Plain summary | `validate token expiry` |

By default, messages are a **single summary line**. Add `--detailed` for bullet points:

```bash
# summary only (default)
git aicm

# summary + bullet points
git aicm --detailed

# change format
git aicm --format simple
```

## Ticket References

A `Refs: TICKET-123` line is automatically appended to the commit message.

**Priority order:**
1. `--ticket TICKET-123` — explicit flag
2. Auto-detected from branch name (e.g. `feature/PROJ-42-login` → `Refs: PROJ-42`)
3. Config file (`ticket` key in `.aicm.toml`)
4. No match — no `Refs:` line

```bash
# explicit ticket
git aicm --ticket PROJ-42

# auto-detect from branch name
git aicm

# set a default ticket in config
git aicm config ticket PROJ-42
```

The pattern matches any `UPPERCASE-NUMBER` format (e.g. `JIRA-123`, `PROJ-42`, `ABC-1`).

## Backends

| Backend | Requires | Set via |
|---------|----------|---------|
| `ollama` (default) | [Ollama](https://ollama.com) running locally | `--backend ollama` |
| `bedrock` | AWS credentials (see below) | `--backend bedrock` |
| `anthropic` | Anthropic API key | `--backend anthropic` |

### What leaves your machine

The prompt contains the diff (including removed and surrounding lines), the names of changed files, and your `--context` text. `--dry-run` sends it too. Where it goes depends on the configuration:

| Configuration | Sent to |
|---------------|---------|
| `ollama` with a local URL and a local model | Stays on your machine |
| `ollama` with a non-local `ollama_url` | That server |
| `ollama` with a cloud model (name ends in `:cloud` or `-cloud`) | ollama.com, even if `ollama_url` is local |
| `bedrock` | AWS |
| `anthropic` | Anthropic |

Only use a remote backend for code you are allowed to share with that provider. The [secret check](#secret-check) looks for credentials, not for confidential code.

## AWS Credentials (Bedrock)

To use the Bedrock backend, configure your AWS credentials:

```bash
aws configure
```

You'll be prompted for:
- AWS Access Key ID
- AWS Secret Access Key
- Default region (e.g. `us-east-1`)
- Output format (just press Enter)

Alternatively, set environment variables:

```bash
export AWS_ACCESS_KEY_ID=<your-access-key>
export AWS_SECRET_ACCESS_KEY=<your-secret-key>
export AWS_DEFAULT_REGION=us-east-1
```

Or use a named profile:

```bash
git aicm --profile my-aws-profile
```

## Anthropic API

Set your API key:

```bash
export ANTHROPIC_API_KEY=<your-key>
```

Or save it in the global config (saving it in the project config is refused, since that file could be committed):

```bash
git aicm config -g anthropic_api_key <your-key>
```

Or use the setup wizard which will prompt for it:

```bash
git aicm setup
```

## Troubleshooting

Reinstall the tool (resets the virtual environment):

```bash
git aicm reinstall
```

Switch to the recommended model (if upgrading from an older version):

```bash
ollama pull qwen2.5-coder:7b
git aicm config model qwen2.5-coder:7b
```

## Shell Completions

Tab completions for subcommands, backends, formats, and flags.

The setup wizard offers to install them automatically. To install manually:

```bash
# Zsh (add to ~/.zshrc)
eval "$(git-aicm completions zsh)"

# Bash (add to ~/.bashrc)
eval "$(git-aicm completions bash)"
```

## Context Flag

The AI only sees the diff — it doesn't know *why* you're making a change. Use `--context` to give it a hint:

```bash
git aicm --context "deprecation fix for Rails 8"
git aicm --context "tech debt cleanup from sprint 12"
git aicm --context "performance optimization for large datasets"
```

This helps the AI pick the right commit type (`fix:`, `chore:`, `perf:`, etc.) instead of defaulting to `feat:`.

## Secret Check

Before anything is sent, the full diff and `--context` are checked for likely secrets: private keys, AWS/GitHub/Anthropic/Slack keys, password/secret/token assignments, passwords in URLs, and changed `.env` files. Only the file and the type of secret are shown, never the value.

- **Remote** (Anthropic, Bedrock, a non-local `ollama_url`, Ollama cloud models): asks `Send anyway? [y/N]`. Without a terminal it stops.
- **Local Ollama**: warns and continues.

Use `--allow-secrets` to skip the check.

This is a safety net, not a guarantee. It matches known patterns, so it can miss secrets and flag harmless lines. Review what you stage, and rotate any secret that was sent or committed.

## How it works

1. Reads `git diff --staged` (if nothing is staged, offers to stage tracked changes; `--dry-run` falls back to `git diff`)
2. Checks the diff and context for likely secrets
3. Sends the diff + optional context to the configured LLM backend
4. Streams the generated commit message in real time
5. Appends ticket reference (from `--ticket` or branch name)
6. Lets you commit, edit, or reject the message

## Security Features

- **Secret check**: Likely secrets are flagged before a diff is sent to a remote backend
- **Input validation**: Config values and URLs validated against injection patterns; commit messages checked for control characters
- **Configuration validation**: Strict patterns for model names, profiles, URLs, API keys; unknown keys rejected; all values capped at 500 chars
- **Safe subprocess handling**: Proper error handling and returncode checking for all git commands
- **SSRF protection**: Ollama URL scheme validated to `http://`/`https://` only; config files written with `0o600` permissions
- **Retry on transient failures**: All backends retry API calls (2 retries, 2s delay) for network resilience
- **CI enforcement**: Automated tests + linting on every push/PR prevents regressions

## Updating

Update to the latest version:

```bash
git aicm update
```

git-aicm checks for new versions once per day (cached, non-blocking). If an update is available, a one-line notice is printed after your command completes.

## License

MIT
