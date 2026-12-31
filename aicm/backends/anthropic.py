import os

from aicm.utils import err, retry


def config_error(config):
    if not (config.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")):
        return "No API key. Set ANTHROPIC_API_KEY env var or add anthropic_api_key to ~/.aicm.toml"
    return None


def generate(prompt, config):
    try:
        import anthropic
    except ImportError:
        err("anthropic not installed. Run: git-aicm reinstall, then pip install anthropic in the venv")
    api_key = config.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY")
    try:
        client = anthropic.Anthropic(api_key=api_key)

        def _call():
            message = []
            with client.messages.stream(
                model=config["model"],
                max_tokens=256,
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                for text in stream.text_stream:
                    print(text, end="", flush=True)
                    message.append(text)
            print()
            return "".join(message)

        return retry(_call, retries=2, delay=2.0)
    except Exception as e:
        estr = str(e)
        if "authentication" in estr.lower() or "api key" in estr.lower():
            err("Invalid Anthropic API key. Check your ANTHROPIC_API_KEY.")
        err(f"Anthropic error: {e}")


def setup(config):
    import re

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key:
        print("\nANTHROPIC_API_KEY found in environment.")
        if _validate_api_key(api_key):
            print("API key validated successfully.")
        else:
            err("API key validation failed. Check your ANTHROPIC_API_KEY.")
    else:
        try:
            api_key = input("\nAnthropic API key: ").strip()
        except EOFError:
            return config
        if api_key:
            # Basic validation - Anthropic keys start with 'sk-ant-'
            if not re.match(r'^sk-ant-[a-zA-Z0-9_-]+$', api_key):
                err("Invalid API key format. Anthropic keys start with 'sk-ant-'")

            # Test the key
            if _validate_api_key(api_key):
                config["anthropic_api_key"] = api_key
                print("API key validated and saved.")
            else:
                err("API key validation failed. Check your key and try again.")
        else:
            err("API key required. Get one at https://console.anthropic.com/")
    return config


def _validate_api_key(api_key):
    import re

    if not re.match(r'^sk-ant-[a-zA-Z0-9_-]{20,}$', api_key):
        return False

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)
        client.models.list(limit=1)
        return True
    except anthropic.AuthenticationError:
        return False
    except (anthropic.APIConnectionError, anthropic.RateLimitError):
        return True
    except Exception:
        return False
