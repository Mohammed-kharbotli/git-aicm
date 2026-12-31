import importlib
import pkgutil

BACKENDS = {}
SETUPS = {}
CONFIG_CHECKS = {}

# Whitelist of allowed backend modules for security
ALLOWED_BACKENDS = {"bedrock", "ollama", "anthropic"}


def config_error(config):
    """Why the configured backend cannot run, or None. Makes no network calls."""
    if not config.get("model"):
        return "No model specified. Set one with: git aicm config model <name>"
    check = CONFIG_CHECKS.get(config["backend"])
    return check(config) if check else None


for _, name, _ in pkgutil.iter_modules(__path__):
    if name not in ALLOWED_BACKENDS:
        continue
    module = importlib.import_module(f"{__name__}.{name}")
    if hasattr(module, "generate"):
        BACKENDS[name] = module.generate
    if hasattr(module, "config_error"):
        CONFIG_CHECKS[name] = module.config_error
    if hasattr(module, "setup"):
        SETUPS[name] = module.setup
