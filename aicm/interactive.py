import os
import re
import subprocess
import sys
import tempfile

from aicm.git import get_git_dir


class EditorError(Exception):
    pass


def _msg_path():
    git_dir = get_git_dir()
    if not git_dir:
        return None
    return os.path.join(git_dir, "AICM_MSG")


def save_message(message):
    path = _msg_path()
    if path:
        with open(path, "w") as f:
            f.write(message)
    return path


def load_message():
    path = _msg_path()
    if path and os.path.exists(path):
        with open(path) as f:
            return f.read().strip()
    return None


def clear_message():
    path = _msg_path()
    if path and os.path.exists(path):
        os.unlink(path)


def _validate_commit_message(message):
    if not message or not message.strip():
        return False, "Empty commit message"

    if re.search(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', message):
        return False, "Commit message contains control characters"

    if len(message) > 2000:
        return False, "Commit message is extremely long - please edit to be more concise"

    return True, None


def _try_commit(message, skip_hooks=False):
    cmd = ["git", "commit", "-m", message]
    if skip_hooks:
        cmd.append("--no-verify")
    try:
        subprocess.run(cmd, check=True)
        return True
    except subprocess.CalledProcessError:
        print("Commit failed (hook or git error). Message preserved.", file=sys.stderr)
        return False


def interactive_commit(message):
    if not sys.stdin.isatty():
        print("Not a terminal, skipping interactive commit.", file=sys.stderr)
        return

    hook_failed = False

    while True:
        is_valid, error = _validate_commit_message(message)
        if not is_valid:
            print(f"Invalid commit message: {error}", file=sys.stderr)
        try:
            if not is_valid:
                choice = input("\n[e]dit / [r]eject? ").strip().lower()
            elif hook_failed:
                choice = input("\n[c]ommit / [e]dit / [s]kip hooks / [f]ix & retry later / [r]eject? ").strip().lower()
            else:
                choice = input("\n[c]ommit / [e]dit / [r]eject? ").strip().lower()
        except EOFError:
            print("\nAborted (input closed).", file=sys.stderr)
            return
        if not is_valid and choice not in ("e", "r"):
            print("Invalid choice. Use: e or r")
        elif choice == "c":
            if _try_commit(message):
                clear_message()
                return
            hook_failed = True
            continue
        elif choice == "s" and hook_failed:
            if _try_commit(message, skip_hooks=True):
                clear_message()
                return
            continue
        elif choice == "f" and hook_failed:
            save_message(message)
            print("Message saved. Fix your code, then run: git aicm")
            return
        elif choice == "e":
            try:
                edited_message = edit_message(message)
            except EditorError as e:
                print(e, file=sys.stderr)
                continue
            if edited_message:
                # Kept even if invalid, so the next edit starts from it
                message = edited_message
                if not _validate_commit_message(message)[0]:
                    continue
                if _try_commit(message):
                    clear_message()
                    return
                hook_failed = True
                continue
            else:
                print("Empty message, commit aborted.")
                return
        elif choice == "r":
            print("Commit aborted.")
            return
        else:
            if hook_failed:
                print("Invalid choice. Use: c, e, s, f, or r")
            else:
                print("Invalid choice. Use: c, e, or r")


def edit_message(message):
    editor = os.environ.get("EDITOR", "vi")
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".txt", mode="w", delete=False) as f:
            f.write(message)
            path = f.name

        try:
            subprocess.run([editor, path], check=True)
        except subprocess.CalledProcessError as e:
            raise EditorError(f"Editor failed: {e}")
        except OSError as e:
            raise EditorError(f"Cannot run editor '{editor}': {e.strerror}. Set EDITOR environment variable.")

        with open(path) as edited:
            edited_message = edited.read().strip()
            return edited_message if edited_message else None
    finally:
        if path and os.path.exists(path):
            os.unlink(path)
