# Security Hook Specification

## Overview

A `PreToolUse` hook validates every Bash tool invocation before execution.
Fail-safe: if parsing fails → block.

## Decision Model

```
ALLOW  ← command ∈ ALLOWED_COMMANDS ∧ passes extra validation (if applicable)
BLOCK  ← command ∉ ALLOWED_COMMANDS ∨ fails extra validation ∨ parse error
```

## Command Extraction Rules

**Input:** raw shell command string

**Steps:**
1. Split on semicolons (quote-aware — does not split inside quotes)
2. For each segment, `shlex`-tokenize
3. Walk tokens, tracking `expect_command` state:
   - Shell operators (`|`, `||`, `&&`, `&`) → set `expect_command = true`
   - Shell keywords (`if`, `then`, `for`, `while`, `do`, `done`, `else`, `elif`, `fi`, `case`, `esac`, `in`) → skip
   - Flags (starts with `-`) → skip
   - Variable assignments (`FOO=bar`) → skip
   - Otherwise when `expect_command = true` → record `basename(token)`, set `expect_command = false`

## Allowlist

```
ALLOWED_COMMANDS = {
  ls, cat, head, tail, wc, grep,    # file inspection
  cp, mkdir, chmod,                  # file ops (chmod extra-validated)
  pwd,                               # directory
  npm, node,                         # Node.js dev
  git,                               # version control
  ps, lsof, sleep, pkill,            # process mgmt (pkill extra-validated)
  init.sh,                           # init script (extra-validated)
}
```

## Extra Validation Rules

### `pkill`

- Parse with `shlex`; extract non-flag arguments
- Target = last non-flag arg; if multi-word, take first word
- **ALLOW** iff target ∈ `{node, npm, npx, vite, next}`
- **BLOCK** all other targets (`bash`, `python`, `chrome`, etc.)

### `chmod`

- Parse with `shlex`
- Flags (starts with `-`): **BLOCK** (no `-R` allowed)
- Mode: **ALLOW** iff matches `/^[ugoa]*\+x$/` (only adding execute permission)
- File arg required
- **BLOCK**: numeric modes (`777`, `755`), `+w`, `+r`, `-x`, recursive

### `init.sh`

- Token[0] must be `./init.sh` or end with `/init.sh`
- Arguments allowed
- **BLOCK**: `bash init.sh`, `sh init.sh`, `./setup.sh`, `./malicious.sh`
- **NOTE**: `./init.sh; rm -rf /` is blocked because `rm` is not in allowlist

## Test Matrix (from `test_security.py`)

### Command Extraction

| Input                          | Expected output |
|--------------------------------|-----------------|
| `ls -la`                       | `[ls]`          |
| `npm install && npm run build` | `[npm, npm]`    |
| `cat file.txt \| grep pattern` | `[cat, grep]`   |
| `/usr/bin/node script.js`      | `[node]`        |
| `VAR=value ls`                 | `[ls]`          |
| `git status \|\| git init`     | `[git, git]`    |

### Blocked Commands (sample)

```
shutdown, reboot, rm -rf /, dd, curl, wget, python, touch, echo, kill,
killall, pkill bash, pkill chrome, pkill python,
$(echo pkill) node, eval "pkill node", bash -c "pkill node",
chmod 777, chmod 755, chmod +w, chmod -R +x,
./setup.sh, ./malicious.sh, bash script.sh
```

### Allowed Commands (sample)

```
ls -la, cat README.md, head -100 f, grep -r pattern src/,
cp, mkdir -p, pwd, npm install, npm run build, node server.js,
git status, git commit, git add . && git commit,
ps aux, lsof -i :3000, sleep 2,
pkill node, pkill npm, pkill vite, pkill -f 'node server.js',
chmod +x init.sh, chmod u+x, chmod a+x,
./init.sh, ./init.sh --production, /path/to/init.sh,
chmod +x init.sh && ./init.sh
```

## Hook Interface (Claude Code `PreToolUse`)

**Input** (stdin JSON):
```json
{ "tool_name": "Bash", "tool_input": { "command": "..." } }
```

**Allow response:** `{}` or exit `0`

**Block response:**
```json
{ "decision": "block", "reason": "..." }
```
or exit `2`
