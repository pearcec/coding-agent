# Coding Agent

An autonomous coding agent triggered by `/agent` comments on GitHub issues and PRs.
Runs entirely in GitHub Actions — no local runner required.

## How It Works

| Trigger | What happens |
|---------|-------------|
| `/agent <task>` on an **issue** | Agent reads the issue, creates a branch, implements the request, opens a PR |
| `/agent <task>` on a **PR** | Agent reads the PR diff + comment, pushes fixes to the existing branch |

### Flow

1. You comment `/agent implement this` on an issue or PR
2. GitHub Actions picks it up and runs `agent.py`
3. The **planner** reads the context and writes `.agent/plan.md`
4. The **coder** implements the plan, committing after each step
5. On completion: a PR is opened (issue path) or a push happens (PR path)

## Setup

### 1. Create a dedicated Anthropic API key

Go to [console.anthropic.com](https://console.anthropic.com) → API Keys → New Key.
Name it something identifiable (e.g. `my-repo-coding-agent`).

> Use a **dedicated key**, not your personal Claude Code key. This allows
> independent rate limiting and revocation.

### 2. Add the secret to your repo

```bash
gh secret set ANTHROPIC_API_KEY -R owner/repo
# paste the key when prompted
```

### 3. Copy the workflow

The `.github/workflows/agent.yml` file is already included. The `GITHUB_TOKEN`
secret is automatic — no setup needed.

### 4. Test it

Create an issue:
> Add a `hello_world()` function to `main.py`

Comment:
```
/agent implement this
```

Watch the Actions tab.

## Security

All Bash tool invocations go through `security.py` — a `PreToolUse` hook that
enforces an allowlist.

See [SPEC.md](SPEC.md) for the full specification.

### What's allowed

- File inspection: `ls`, `cat`, `head`, `tail`, `wc`, `grep`
- File ops: `cp`, `mkdir`, `chmod +x` only
- Node.js: `npm`, `node`
- Version control: `git`
- Process mgmt: `ps`, `lsof`, `sleep`, `pkill node/npm/vite/next/npx`
- Init script: `./init.sh`

### What's blocked

`curl`, `wget`, `rm`, `python`, `bash`, `sh`, `echo`, `touch`, `kill`,
`chmod 777`, and anything not on the allowlist.

## Running tests locally

```bash
pip install pytest
python -m pytest test_security.py -v
```

No API key needed for the security tests.

## Project Structure

```
coding-agent/
├── SPEC.md                     # Security hook contract specification
├── agent.py                    # Main async orchestrator
├── security.py                 # Bash allowlist PreToolUse hook
├── test_security.py            # Security hook test suite
├── github_tools.py             # GitHub API helpers (PyGithub)
├── prompts/
│   ├── planner.md              # Planner system prompt
│   └── coder.md                # Coder system prompt
├── requirements.txt
├── .github/
│   └── workflows/
│       └── agent.yml           # Actions workflow
└── README.md
```

## Customization

- **Prompts**: Edit `prompts/planner.md` and `prompts/coder.md` to change agent behavior
- **Allowlist**: Edit `ALLOWED_COMMANDS` in `security.py` to add/remove allowed tools
- **Max turns**: Adjust `max_turns` in `agent.py` (default: 50 for coder, 10 for planner)
- **Base branch**: `create_pull_request` defaults to `main` — change in `github_tools.py` if needed
