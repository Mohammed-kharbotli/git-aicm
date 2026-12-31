import argparse
import sys
from importlib.metadata import version as _pkg_version

from aicm.backends import BACKENDS, config_error
from aicm.completions import cmd_completions
from aicm.config import (
    VALID_KEYS,
    get_config,
    is_loopback_url,
    load_config,
    load_project_config,
    save_config,
    validate_config_value,
)
from aicm.git import (
    TICKET_PATTERN,
    get_diff,
    get_diff_stat,
    get_ticket,
    has_staged_changes,
    merge_in_progress,
    reset_loses_state,
    stage_tracked,
)
from aicm.interactive import _try_commit, clear_message, interactive_commit, load_message
from aicm.prompts import FORMATS, get_prompt
from aicm.secret_scan import scan
from aicm.setup import cmd_setup
from aicm.utils import err

try:
    __version__ = _pkg_version("git-aicm")
except Exception:
    __version__ = "0.1.0"

MAX_DIFF_LINES = 500

_DOC_EXTENSIONS = {".md", ".rst", ".txt", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json"}


def _prioritize_code_hunks(lines, limit):
    code_lines = []
    doc_lines = []
    current = code_lines
    for line in lines:
        if line.startswith("diff --git"):
            parts = line.split()
            path = parts[-1] if parts else ""
            current = doc_lines if any(path.endswith(ext) for ext in _DOC_EXTENSIONS) else code_lines
        current.append(line)
    combined = code_lines + doc_lines
    return "\n".join(combined[:limit])


def _format_setting(key, value):
    return f"{key} = {'sk-ant-***' if key == 'anthropic_api_key' else value}"


def cmd_config(args):
    use_global = getattr(args, "global_config", False)
    config = load_config() if use_global else load_project_config()
    key = args.key
    value = args.value
    unset = getattr(args, "unset", False)

    if not key:
        if not config:
            label = "global" if use_global else "project"
            print(f"No {label} config file. Run 'git aicm config <key> <value>'.")
            return
        for k, v in config.items():
            print(_format_setting(k, v))
        return

    if key not in VALID_KEYS:
        err(f"Invalid config key: {key}. Valid keys: {', '.join(sorted(VALID_KEYS))}")

    if unset:
        if key in config:
            del config[key]
            save_config(config, project=not use_global)
            label = "global" if use_global else "project"
            print(f"{key} unset ({label})")
        else:
            label = "global" if use_global else "project"
            print(f"{key} is not set ({label})")
        return

    if value is None:
        if key in config:
            print(config[key])
        else:
            print(f"{key} is not set")
        return

    if key == "anthropic_api_key" and not use_global:
        err("Refusing to save an API key in the project config, where it could be committed.\n"
            "Use: git aicm config -g anthropic_api_key <key>, or set ANTHROPIC_API_KEY")

    error = validate_config_value(key, value)
    if error:
        err(error)

    if key == "ollama_url" and not use_global and not is_loopback_url(value) \
            and value != load_config().get("ollama_url"):
        err("A non-local ollama_url is ignored in the project config.\n"
            f"Use: git aicm config -g ollama_url {value}")

    config[key] = value
    save_config(config, project=not use_global)
    label = "global" if use_global else "project"
    print(f"{_format_setting(key, value)} ({label})")


def _offer_to_stage():
    if merge_in_progress():
        err("Merge in progress with nothing staged. Finish it with: git commit")
    try:
        choice = input("Nothing staged. Stage all tracked changes? [Y/n] ").strip().lower()
    except EOFError:
        return False
    if choice not in ("", "y", "yes"):
        return False
    stage_tracked()
    if not has_staged_changes():
        err("Nothing to commit after staging tracked changes.")
    return True


def _stays_local(config):
    # Ollama cloud models go through the local server to ollama.com
    is_cloud_model = config.get("model", "").lower().endswith((":cloud", "-cloud"))
    return config["backend"] == "ollama" and is_loopback_url(config["ollama_url"]) and not is_cloud_model


def _confirm_secrets(config, diff, context):
    findings = scan(diff, context)
    if not findings:
        return True
    print("Warning: Possible secrets found:", file=sys.stderr)
    for path, kind in findings:
        print(f"  {path}: {kind}", file=sys.stderr)
    if _stays_local(config):
        print("The model runs locally, continuing.", file=sys.stderr)
        return True
    print(f"This would be sent to a remote service (backend: {config['backend']}).", file=sys.stderr)
    if not sys.stdin.isatty():
        err("Nothing was sent. To send anyway, use --allow-secrets")
    try:
        return input("Send anyway? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def cmd_generate(args):
    saved = load_message()
    if saved and sys.stdin.isatty():
        print(f"Found saved message:\n\n{saved}\n")
        try:
            choice = input("[c]ommit / [e]dit / [d]iscard and regenerate? ").strip().lower()
        except EOFError:
            return
        if choice == "c":
            if _try_commit(saved):
                clear_message()
            return
        elif choice == "e":
            interactive_commit(saved)
            return
        elif choice == "d":
            clear_message()
        else:
            return

    cli_overrides = {k: v for k, v in vars(args).items() if k not in ("command", "dry_run", "detailed", "ticket", "allow_secrets")}
    config = get_config(cli_overrides)
    config["detailed"] = getattr(args, "detailed", False)

    if config["backend"] not in BACKENDS:
        err(f"Unknown backend: {config['backend']}. Use: {', '.join(BACKENDS)}")

    error = config_error(config)
    if error:
        err(error)

    fmt = config.get("format", "conventional")
    if fmt not in FORMATS:
        err(f"Unknown format: {fmt}. Use: {', '.join(FORMATS)}")

    context = config.get("context")
    if context and len(context) > 500:
        err("Context is too long (max 500 characters).")

    ticket = getattr(args, "ticket", None)
    if ticket and not TICKET_PATTERN.fullmatch(ticket):
        err(f"Invalid ticket format: {ticket}. Expected format: PROJ-123")

    dry_run = getattr(args, "dry_run", False)

    diff = get_diff()
    if not diff:
        err("No changes found (staged or unstaged).")

    # Dry runs and non-interactive runs only preview, so they never touch the index
    staged_here = not dry_run and sys.stdin.isatty() and not has_staged_changes()
    if staged_here and not _offer_to_stage():
        print("Nothing staged, aborted.")
        return

    declined = False
    try:
        if staged_here:
            diff = get_diff()
        if not getattr(args, "allow_secrets", False) and not _confirm_secrets(config, diff, context):
            declined = True
            print("Aborted, nothing was sent.")
            return
        _generate_and_commit(config, fmt, diff, context, ticket, dry_run)
    finally:
        if (staged_here or declined) and has_staged_changes():
            # Never suggest dropping what the user staged themselves
            hint = " To unstage them: git reset" if staged_here and not reset_loses_state() else ""
            print(f"Your changes are still staged.{hint}", file=sys.stderr)


def _generate_and_commit(config, fmt, diff, context, ticket, dry_run):
    stat = None
    lines = diff.splitlines()
    if len(lines) > MAX_DIFF_LINES:
        print(f"Diff is {len(lines)} lines, summarizing with stats + key hunks.", file=sys.stderr)
        stat = get_diff_stat()
        diff = _prioritize_code_hunks(lines, MAX_DIFF_LINES)

    detailed = config.get("detailed", False)
    message = BACKENDS[config["backend"]](get_prompt(fmt, diff, stat=stat, context=context, detailed=detailed), config)
    if not message:
        err("Backend returned an empty message. Try again or use a different model.")

    # Ticket priority: --ticket flag > branch name > config file
    if not ticket:
        ticket = get_ticket()
        if ticket and not TICKET_PATTERN.fullmatch(ticket):
            print(f"Warning: Invalid ticket format from branch: {ticket}. Skipping.", file=sys.stderr)
            ticket = None

    if not ticket:
        ticket = config.get("ticket")
        if ticket and not TICKET_PATTERN.fullmatch(ticket):
            print(f"Warning: Invalid ticket format in config: {ticket}. Skipping.", file=sys.stderr)
            ticket = None

    if ticket:
        message = f"{message.rstrip()}\n\nRefs: {ticket}"
        print(f"\nRefs: {ticket}")

    if dry_run:
        return

    interactive_commit(message)


def main():
    parser = argparse.ArgumentParser(
        prog="git-aicm",
        description="AI-powered git commit message generator",
        epilog="""Examples:
  git aicm                    # Generate commit message (default: ollama)
  git aicm --detailed         # Include bullet points explaining changes
  git aicm --backend bedrock  # Use AWS Bedrock instead
  git aicm --context "deprecation fix"  # Give AI context about the change
  git aicm --dry-run          # Preview message without committing
  git aicm setup              # Interactive configuration
  git aicm config backend     # View current backend
  git aicm config backend ollama  # Set backend to ollama""",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", action="version", version=f"git-aicm {__version__}")
    sub = parser.add_subparsers(dest="command", title="Commands", metavar="COMMAND")

    sub.add_parser("setup", help="Interactive setup wizard")
    sub.add_parser("update", help="Update git-aicm to the latest version")

    cfg = sub.add_parser("config", help="View or set config values")
    cfg.add_argument("key", nargs="?", help="Config key to get or set")
    cfg.add_argument("value", nargs="?", help="Value to set")
    cfg.add_argument("--global", "-g", action="store_true", dest="global_config", help="Use global config instead of project")
    cfg.add_argument("--unset", action="store_true", help="Remove a config key")

    comp = sub.add_parser("completions", help="Generate shell completions")
    comp.add_argument("shell", choices=["bash", "zsh"], help="Shell type")

    gen = sub.add_parser("generate", help="Generate a commit message (default command)")
    gen.add_argument("--backend", choices=BACKENDS.keys(), help="LLM backend to use")
    gen.add_argument("--model", help="Model name to use")
    gen.add_argument("--ollama-url", dest="ollama_url", help="Ollama server URL")
    gen.add_argument("--profile", help="AWS profile name")
    gen.add_argument("--format", choices=FORMATS, help="Commit message format")
    gen.add_argument("--ticket", help="Ticket reference (e.g. PROJ-123)")
    gen.add_argument("--context", help="Extra context for the AI (e.g. 'deprecation fix')")
    gen.add_argument("--detailed", action="store_true", help="Include bullet points explaining changes")
    gen.add_argument("--dry-run", action="store_true", help="Print message without committing")
    gen.add_argument("--allow-secrets", action="store_true", help="Skip the secret check")

    # Root level arguments (for when no subcommand is used)
    parser.add_argument("--backend", choices=BACKENDS.keys(), dest="r_backend", metavar="BACKEND", help="LLM backend to use")
    parser.add_argument("--model", dest="r_model", metavar="MODEL", help="Model name to use")
    parser.add_argument("--ollama-url", dest="r_ollama_url", metavar="URL", help="Ollama server URL")
    parser.add_argument("--profile", dest="r_profile", metavar="PROFILE", help="AWS profile name")
    parser.add_argument("--format", choices=FORMATS, dest="r_format", metavar="FORMAT", help="Commit message format")
    parser.add_argument("--ticket", dest="r_ticket", metavar="TICKET", help="Ticket reference (e.g. PROJ-123)")
    parser.add_argument("--context", dest="r_context", metavar="CONTEXT", help="Extra context for the AI (e.g. 'deprecation fix')")
    parser.add_argument("--detailed", action="store_true", dest="r_detailed", help="Include bullet points explaining changes")
    parser.add_argument("--dry-run", action="store_true", dest="r_dry_run", help="Print message without committing")
    parser.add_argument("--allow-secrets", action="store_true", dest="r_allow_secrets", help="Skip the secret check")

    args = parser.parse_args()

    try:
        if args.command == "update":
            err("Update must be run via the git-aicm wrapper. Run: git aicm update")
        elif args.command == "setup":
            cmd_setup(args)
        elif args.command == "config":
            cmd_config(args)
        elif args.command == "completions":
            cmd_completions(args)
        elif args.command == "generate":
            cmd_generate(args)
        else:
            args.backend = args.r_backend
            args.model = args.r_model
            args.ollama_url = args.r_ollama_url
            args.profile = args.r_profile
            args.format = args.r_format
            args.ticket = args.r_ticket
            args.context = args.r_context
            args.detailed = args.r_detailed
            args.dry_run = args.r_dry_run
            args.allow_secrets = args.r_allow_secrets
            args.command = None
            cmd_generate(args)
    except KeyboardInterrupt:
        print("\nAborted.", file=sys.stderr)
        sys.exit(130)

    try:
        from aicm.update import check_for_update
        latest = check_for_update(__version__)
        if latest:
            print(f"\nUpdate available: {__version__} → {latest}. Run: git aicm update", file=sys.stderr)
    except (Exception, KeyboardInterrupt):
        pass
