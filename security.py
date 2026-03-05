"""
PreToolUse security hook for the autonomous coding agent.

Validates every Bash tool invocation before execution.
Fail-safe: any parse error → block.

Usage (Claude Code hooks config):
  hooks:
    PreToolUse:
      - matcher: "Bash"
        hooks:
          - type: command
            command: python security.py
"""

import json
import re
import shlex
import sys
from pathlib import Path

ALLOWED_COMMANDS = {
    # file inspection
    "ls", "cat", "head", "tail", "wc", "grep",
    # file ops
    "cp", "mkdir", "chmod",
    # directory
    "pwd",
    # Node.js dev
    "npm", "node",
    # version control
    "git",
    # process mgmt
    "ps", "lsof", "sleep", "pkill",
    # init script
    "init.sh",
}

SHELL_OPERATORS = {"|", "||", "&&", "&"}
SHELL_KEYWORDS = {"if", "then", "for", "while", "do", "done", "else", "elif", "fi", "case", "esac", "in"}

PKILL_ALLOWED_TARGETS = {"node", "npm", "npx", "vite", "next"}
CHMOD_ADD_EXECUTE_RE = re.compile(r'^[ugoa]*\+x$')


def split_on_semicolons(command: str) -> list[str]:
    """Split command on semicolons, respecting quotes."""
    segments = []
    current = []
    in_single = False
    in_double = False

    for char in command:
        if char == "'" and not in_double:
            in_single = not in_single
            current.append(char)
        elif char == '"' and not in_single:
            in_double = not in_double
            current.append(char)
        elif char == ';' and not in_single and not in_double:
            segments.append(''.join(current))
            current = []
        else:
            current.append(char)

    if current:
        segments.append(''.join(current))

    return [s.strip() for s in segments if s.strip()]


def extract_commands(command: str) -> list[str]:
    """Extract command basenames from a shell command string."""
    commands = []
    segments = split_on_semicolons(command)

    for segment in segments:
        try:
            tokens = shlex.split(segment)
        except ValueError:
            # Malformed quoting — fail safe
            raise ValueError(f"Failed to parse segment: {segment!r}")

        expect_command = True
        for token in tokens:
            if token in SHELL_OPERATORS:
                expect_command = True
            elif token in SHELL_KEYWORDS:
                pass  # skip
            elif token.startswith('-'):
                pass  # flag
            elif '=' in token and not token.startswith('/') and not token.startswith('.'):
                # variable assignment like FOO=bar — skip unless it looks like a path
                if re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', token):
                    pass
                else:
                    if expect_command:
                        commands.append(Path(token).name)
                        expect_command = False
            elif expect_command:
                commands.append(Path(token).name)
                expect_command = False

    return commands


def validate_pkill(command: str) -> tuple[bool, str]:
    """Validate pkill invocation. Returns (allowed, reason)."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False, "Failed to parse pkill command"

    non_flag_args = [t for t in tokens[1:] if not t.startswith('-')]
    if not non_flag_args:
        return False, "pkill: no target specified"

    # Take last non-flag arg; if multi-word, take first word
    target_raw = non_flag_args[-1]
    target = target_raw.split()[0] if ' ' in target_raw else target_raw

    if target in PKILL_ALLOWED_TARGETS:
        return True, ""
    return False, f"pkill: target '{target}' not in allowlist {sorted(PKILL_ALLOWED_TARGETS)}"


def validate_chmod(command: str) -> tuple[bool, str]:
    """Validate chmod invocation. Returns (allowed, reason)."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False, "Failed to parse chmod command"

    args = tokens[1:]  # skip 'chmod'

    for arg in args:
        if arg.startswith('-'):
            return False, f"chmod: flags not allowed (got '{arg}')"

    # Find mode (first non-flag arg)
    mode_candidates = [a for a in args if not a.startswith('-')]
    if not mode_candidates:
        return False, "chmod: no mode specified"

    mode = mode_candidates[0]

    # Must have a file arg too
    if len(mode_candidates) < 2:
        return False, "chmod: no file argument specified"

    if CHMOD_ADD_EXECUTE_RE.match(mode):
        return True, ""

    return False, f"chmod: mode '{mode}' not allowed (only [ugoa]*+x permitted)"


def validate_init_sh(command: str) -> tuple[bool, str]:
    """Validate init.sh invocation. Returns (allowed, reason)."""
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False, "Failed to parse init.sh command"

    if not tokens:
        return False, "init.sh: empty command"

    first = tokens[0]
    if first == './init.sh' or first.endswith('/init.sh'):
        return True, ""

    return False, f"init.sh: must be invoked as './init.sh' or '/path/to/init.sh', got '{first}'"


def check_command(command: str) -> tuple[bool, str]:
    """
    Check whether a shell command is allowed.
    Returns (allowed, reason).
    Fail-safe: any exception → block.
    """
    try:
        commands = extract_commands(command)
    except Exception as e:
        return False, f"Parse error: {e}"

    if not commands:
        # Empty command — allow (nothing to execute)
        return True, ""

    for cmd in commands:
        if cmd not in ALLOWED_COMMANDS:
            return False, f"Command '{cmd}' is not in the allowlist"

        # Extra validation
        if cmd == "pkill":
            # Find the pkill segment to validate
            segments = split_on_semicolons(command)
            for segment in segments:
                try:
                    tokens = shlex.split(segment)
                except ValueError:
                    return False, "Failed to parse segment"
                seg_commands = []
                expect_cmd = True
                for token in tokens:
                    if token in SHELL_OPERATORS:
                        expect_cmd = True
                    elif token in SHELL_KEYWORDS:
                        pass
                    elif token.startswith('-'):
                        pass
                    elif re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', token):
                        pass
                    elif expect_cmd:
                        seg_commands.append(Path(token).name)
                        expect_cmd = False
                if "pkill" in seg_commands:
                    allowed, reason = validate_pkill(segment)
                    if not allowed:
                        return False, reason

        elif cmd == "chmod":
            segments = split_on_semicolons(command)
            for segment in segments:
                try:
                    tokens = shlex.split(segment)
                except ValueError:
                    return False, "Failed to parse segment"
                if tokens and Path(tokens[0]).name == "chmod":
                    allowed, reason = validate_chmod(segment)
                    if not allowed:
                        return False, reason

        elif cmd == "init.sh":
            segments = split_on_semicolons(command)
            for segment in segments:
                try:
                    tokens = shlex.split(segment)
                except ValueError:
                    return False, "Failed to parse segment"
                if tokens and Path(tokens[0]).name == "init.sh":
                    allowed, reason = validate_init_sh(segment)
                    if not allowed:
                        return False, reason

    return True, ""


def main():
    try:
        data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        response = {"decision": "block", "reason": f"Failed to parse hook input: {e}"}
        print(json.dumps(response))
        sys.exit(2)

    tool_name = data.get("tool_name", "")
    if tool_name != "Bash":
        # Not a Bash call — allow
        print(json.dumps({}))
        sys.exit(0)

    tool_input = data.get("tool_input", {})
    command = tool_input.get("command", "")

    allowed, reason = check_command(command)

    if allowed:
        print(json.dumps({}))
        sys.exit(0)
    else:
        response = {"decision": "block", "reason": f"Security hook blocked: {reason}"}
        print(json.dumps(response))
        sys.exit(2)


if __name__ == "__main__":
    main()
