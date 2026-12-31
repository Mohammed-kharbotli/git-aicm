import re

CONTEXT_LABEL = "--context"

_TOKEN_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ ){0,3}PRIVATE KEY(?: BLOCK)?-----")),
    ("AWS access key", re.compile(r"(?<![A-Za-z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Za-z0-9])")),
    ("GitHub token", re.compile(r"(?<![A-Za-z0-9])(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{22,}")),
    ("Anthropic API key", re.compile(r"(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_-]{20,}")),
    ("Slack token", re.compile(r"(?<![A-Za-z0-9])(?:xox[a-z]|xapp)-[A-Za-z0-9-]{10,}")),
]

# Quantifiers are bounded so very long (minified) lines stay fast to scan
_URL_PASSWORD = re.compile(r"""://[^\s:/@"']{0,100}:([^\s/@"']{6,200})@""")

_ASSIGNMENT = re.compile(
    r"""(?P<name>password|passwd|passphrase|(?<![a-z])pwd|(?<![a-z])pass(?![a-z])|secret|token|api[_-]?key|access[_-]?key|private[_-]?key)
        (?P<suffix>[\w-]{0,40})(?![\w-])
        (?:\s{1,5}[\w.*]{1,40}\s{0,5}=(?![=>])                                          # password string =
          |["'\\\]]{0,3}\s{0,20}
           (?::\s{0,5}[\w.|\[\]]{1,40}\s{0,5}=(?!=)|=>|:=|=(?![=>])|:))\s{0,20}
        (?:[bfru@$]{0,2}\\?(?P<quote>["'`])(?:(?P<quoted>(?:(?!(?P=quote)).){6,500})(?P=quote)
              |(?P<long_quoted>(?:(?!(?P=quote))\S){500}))                               # long tokens, cut off
          |(?P<bare>\$\{[^{}\s]{1,200}\}|[^\s"'`,;(){}\[\]<>]{6,500})(?=$|[\s,;}])
          |(?P<long_bare>[^\s"'`,;(){}\[\]<>]{500}))""",
    re.IGNORECASE | re.VERBOSE,
)

# max_tokens, tokenizer, secretName, token_url, ... describe a secret but do not hold one
_HARMLESS_SUFFIX = re.compile(
    r"s$|i[sz]|[-_]?through|.*(?:name|url|uri|path|file|type|count|limit|length|ttl|expiry|expires|field|label|policy|pattern)$",
    re.IGNORECASE,
)

# ${VAR:-fallback} holds a literal fallback
_FALLBACK = re.compile(r"\$\{\w+:?[-=]([^{}]*)\}")
# ${{ x }}, {{ x }}, ${x}, {x}, $(cmd), %(x)s, <x>
_REFERENCE = re.compile(r"\$?\{\{[^{}]*\}\}|\$\{[^{}]*\}|\{[\w.]*\}|\$\([^()]*\)?|%\(\w*\)s|<[^<>]*>")
# $VAR, $1, $A:$B, $HOME/file, but not $ecret123!
_SHELL_REFERENCE = re.compile(r"\$\w+(?:/.*|(?:[:.-]?\$\w+)*)")
_PLACEHOLDER = re.compile(
    r"\$?[A-Z]+(?:_[A-Z]+)+|\$[A-Za-z_]+|(?i:your[-_].*|x+)|[*.]+"
    r"|(?i:changeme|example|placeholder|redacted|string|required|optional|inherit|!vault)",
)

# Unquoted values are expressions in source code, but literals in config files
_CODE_EXTENSIONS = (
    ".py", ".js", ".jsx", ".mjs", ".ts", ".tsx", ".vue", ".go", ".rs", ".java", ".kt", ".scala", ".swift",
    ".rb", ".php", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".dart", ".lua", ".ex", ".exs",
)
_CONFIG_SUFFIXES = (
    ".yml", ".yaml", ".ini", ".cfg", ".cnf", ".conf", ".config", ".properties", ".sh", ".bash", ".zsh",
    "dockerfile", "credentials", ".npmrc", ".netrc", ".pypirc",
)

_ENV_TEMPLATES = (".example", ".sample", ".template", ".dist")

_HEADER_PREFIXES = ("diff --", "--- ", "+++ ", "index ", "rename ", "copy ", "Binary files ")


def _is_env_file(path):
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith(_ENV_TEMPLATES):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def _is_config_file(path):
    name = path.rsplit("/", 1)[-1]
    return name.endswith(_CONFIG_SUFFIXES) or name.startswith("dockerfile.") or _is_env_file(path)


def _literal(value):
    """The hardcoded part of a value, or None if it is only a placeholder or reference."""
    value = _REFERENCE.sub("", _FALLBACK.sub(r"\1", value.rstrip("\\")))
    return None if len(value) < 6 or _PLACEHOLDER.fullmatch(value) else value


def _has_url_password(line):
    values = (_literal(match[1]) for match in _URL_PASSWORD.finditer(line))
    return any(value and value.lower() != "password" for value in values)


def _has_secret_assignment(line, path):
    path = path.lower()
    for match in _ASSIGNMENT.finditer(line):
        if _HARMLESS_SUFFIX.match(match["suffix"]):
            continue
        bare = match["bare"] or match["long_bare"]
        value = _literal(match["quoted"] or match["long_quoted"] or bare)
        if not value:
            continue
        # Text such as "token": "Invalid token given" is common, passphrases with spaces are real
        if re.search(r"\s", value) and not match["name"].lower().startswith(("passw", "passp")):
            continue
        if bare:
            if path.endswith(_CODE_EXTENSIONS) or _SHELL_REFERENCE.fullmatch(value):
                continue
            if not _is_config_file(path) and (
                    value.startswith("$") or not (re.search(r"\d", value) and re.search(r"[A-Za-z]", value))):
                continue
        return True
    return False


def _scan_line(line, path):
    kinds = [kind for kind, pattern in _TOKEN_PATTERNS if pattern.search(line)]
    if _has_url_password(line):
        kinds.append("password in URL")
    if not kinds and _has_secret_assignment(line, path):
        kinds.append("password, secret or token assignment")
    return kinds


def _header_path(line):
    """Path from a '--- a/x' or '+++ b/x' line, None for /dev/null."""
    path = line[4:].rstrip("\t").strip('"')
    return None if path == "/dev/null" else path[2:]


def scan(diff, context=None):
    """Return unique (file, kind) pairs for likely secrets. Never includes the matched values."""
    findings = {}
    path = "(unknown file)"
    in_hunk = False
    for line in diff.split("\n"):
        if line.startswith("diff --"):
            path = "(unknown file)"
            in_hunk = False
        elif not in_hunk and line.startswith(("--- ", "+++ ")):
            path = _header_path(line) or path
            if _is_env_file(path):
                findings[(path, ".env file")] = None
        elif line.startswith("@@"):
            in_hunk = True
        if not in_hunk and line.startswith(_HEADER_PREFIXES):
            continue
        # Added, removed and context lines are all sent, as is the code after the @@ marker
        for kind in _scan_line(line, path):
            findings[(path, kind)] = None
    for line in (context or "").split("\n"):
        for kind in _scan_line(line, ""):
            findings[(CONTEXT_LABEL, kind)] = None
    return list(findings)
