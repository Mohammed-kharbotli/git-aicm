import time

import pytest

from aicm.secret_scan import scan

# Fake keys are assembled at runtime so GitHub push protection does not trigger
FAKE_KEYS = {
    "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
    "AWS access key": "AKIA" + "ABCDEFGH" * 2,
    "GitHub token": "ghp" + "_" + "a1B2" * 9,
    "Anthropic API key": "sk-" + "ant-" + "a1B2" * 8,
    "Slack token": "xoxb" + "-" + "1234567890" * 2,
}
ASSIGNMENT = "password, secret or token assignment"


def _diff(line, path="app.py", old=None):
    return (f"diff --git a/{old or path} b/{path}\nindex 1..2 100644\n--- a/{old or path}\n+++ b/{path}\n"
            f"@@ -1 +1 @@\n{line}")


@pytest.mark.parametrize("kind", FAKE_KEYS)
@pytest.mark.parametrize("prefix", ["+", "-", " ", "+x = "])
def test_known_keys_found_on_all_line_types(kind, prefix):
    findings = scan(_diff(prefix + FAKE_KEYS[kind]))
    assert findings == [("app.py", kind)]
    assert FAKE_KEYS[kind] not in repr(findings)


@pytest.mark.parametrize("line,path", [
    ('password = "hunter22"', "app.py"),
    ('password: str = "hunter22"', "app.py"),
    ('"apiKey": "abcdef123"', "conf.json"),
    ('config["token"] = \'abcdef123\'', "app.py"),
    ("DB_PASSWORD=supersecret", "deploy.sh"),
    ("  password: hunter2", "values.yaml"),
    ("aws_secret_access_key = abc/def+ghi123", "credentials"),
    ('SECRET_KEY_BASE = "abcdef123"', "settings.py"),
    ('password = "correct horse battery"', "app.py"),
    ('password = b"hunter22"', "app.py"),
    ('password = f"hunter22"', "app.py"),
    ('password string = "hunter22"', "app.go"),
    ('password = "{abc123"', "app.py"),
    ("ENV DB_PASSWORD=supersecret", "Dockerfile"),
    ("ENV DB_PASSWORD=supersecret", "docker/Dockerfile.prod"),
    ("password=supersecret", "app.config"),
    ("password=supersecret", ".aws/credentials"),
    ("password: ${DB_PASS:-hunter22}", "compose.yml"),
    ('password: "${DB_PASS:-hunter22}"', "compose.yml"),
    (r'"password = \"hunter22\"\n"', "n.ipynb"),
    ("password: $ecret123!", "config.yml"),
    ("export DB_PASS=hunter2222", "deploy.sh"),
    ("SMTP_PASS: hunter2222", "values.yaml"),
    ('DB_PASS = "hunter2222"', "settings.py"),
    ("token: " + "aB3." * 220, "sa.yaml"),
    ("token: " + "aB3." * 220, "notes.txt"),
    ('token = "' + "aB3." * 220 + '"', "app.py"),
    (r'"{\"password\": \"hunter22\"}"', "data.json"),
])
def test_assignments_found(line, path):
    assert scan(_diff("+" + line, path)) == [(path, ASSIGNMENT)]


@pytest.mark.parametrize("line,path", [
    ("password = get_password()", "app.py"),
    ('password = os.environ["DB_PASSWORD"]', "app.py"),
    ("token = config.token_v2", "app.py"),
    ("def login(user, password: str):", "app.py"),
    ('if token == "identifier1":', "app.py"),
    ('token_env = "GITHUB_TOKEN"', "app.py"),
    ('token_url = "https://example.com/oauth"', "app.py"),
    ("max_tokens: 256000", "conf.yaml"),
    ("secretName: my-secret-1", "k8s.yaml"),
    ("secrets: inherit", "ci.yml"),
    ("token: ${{ secrets.GITHUB_TOKEN }}", "ci.yml"),
    ('api_key = "<your-key>"', "README.md"),
    ("export TOKEN=$OTHER_TOKEN", "run.sh"),
    ('DB_PASSWORD="$password"', "run.sh"),
    ('DB_PASSWORD="$(cat "$file")"', "run.sh"),
    ("export TOKEN=$OTHER_TOKEN2", "run.sh"),
    ("TOKEN_VALUE=$HOME/.token2", "run.sh"),
    ("password=$user1:$pass1", "run.sh"),
    ("ssl-pass-through: enabled", "values.yaml"),
    ("proxy_pass http://backend:8080;", "nginx.conf"),
    ("bypass: enabled1", "values.yaml"),
    ('"pass": "Test passed"', "en.json"),
    ("password: ${DB_PASS}", "compose.yml"),
    ("password: ${DB_PASS:?must be set}", "compose.yml"),
    ('password: "{{ vault_password }}"', "play.yml"),
    ('"token": "Invalid token given"', "en.json"),
    ('<input type="password" name="loginfield">', "a.html"),
    ("url: postgres://app:${DB_PASS}@db/app", "compose.yml"),
    ("url = f'postgres://{user}:{password}@db/app'", "app.py"),
    ("postgres://user:password@localhost/app", "README.md"),
    ("http://localhost:11434/a@b", "README.md"),
])
def test_harmless_lines_ignored(line, path):
    assert scan(_diff("+" + line, path)) == []


def test_password_in_url():
    line = "+DATABASE_URL: postgres://app:" + "hunter22@db/app"
    assert scan(_diff(line, "compose.yml")) == [("compose.yml", "password in URL")]


@pytest.mark.parametrize("path,flagged", [
    (".env", True), ("sub/.env.production", True), ("prod.env", True),
    (".env.example", False), (".env.sample", False), ("environment.py", False),
])
def test_env_files(path, flagged):
    assert scan(_diff("+DEBUG=1", path)) == ([(path, ".env file")] if flagged else [])


def test_env_file_deleted_or_renamed():
    deleted = "diff --git a/.env b/.env\n--- a/.env\n+++ /dev/null\n@@ -1 +0,0 @@\n-A=1"
    assert scan(deleted) == [(".env", ".env file")]
    assert (".env", ".env file") in scan(_diff("+A=1", "settings", old=".env"))


def test_secret_in_hunk_header():
    diff = _diff("+x").replace("@@ -1 +1 @@", '@@ -1 +1 @@ password = "hunter22"')
    assert scan(diff) == [("app.py", ASSIGNMENT)]


def test_content_that_looks_like_a_header_does_not_change_the_file():
    diff = _diff("--- a/other.py\n+" + FAKE_KEYS["AWS access key"])
    assert scan(diff) == [("app.py", "AWS access key")]


def test_context_scanned_and_findings_unique():
    key = FAKE_KEYS["GitHub token"]
    assert scan(_diff(f"+{key}\n+{key}"), f"rotate {key}") == [
        ("app.py", "GitHub token"), ("--context", "GitHub token")]
    assert scan("", "fix token: handle expiry") == []


@pytest.mark.parametrize("chunk", ["a", "token", "token='", "password ", "-----BEGIN A ", "token:a", 'password = "a ', "://a:", "${A:-"])
def test_long_lines_scan_quickly(chunk):
    start = time.monotonic()
    scan(_diff("+" + chunk * (1_000_000 // len(chunk)), "app.min.js"))
    assert time.monotonic() - start < 10
