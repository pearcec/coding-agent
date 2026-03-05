"""
Autonomous Coding Agent

Triggered by /agent comments on GitHub issues and PRs.
Reads context, plans, implements, and opens/updates PRs.

Environment variables (set by GitHub Actions):
  ANTHROPIC_API_KEY  — Claude API key
  GITHUB_TOKEN       — GitHub token with contents/PRs/issues write
  REPO               — "owner/repo"
  EVENT_NAME         — "issue_comment" or "pull_request_review_comment"
  ISSUE_NUMBER       — set for issue_comment events
  PR_NUMBER          — set for pull_request_review_comment events
  COMMENT_BODY       — the triggering comment text
"""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import claude_code_sdk
from claude_code_sdk import ClaudeCodeOptions, AssistantMessage, TextBlock

import github_tools as gh


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run(cmd: list[str], cwd: str | None = None, check: bool = True) -> str:
    """Run a subprocess, return stdout."""
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if check and result.returncode != 0:
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{result.stderr}")
    return result.stdout.strip()


def git(*args, cwd: str) -> str:
    return run(["git"] + list(args), cwd=cwd)


def setup_git_identity(cwd: str) -> None:
    git("config", "user.email", "agent@github-actions", cwd=cwd)
    git("config", "user.name", "Coding Agent", cwd=cwd)


def read_prompt(name: str) -> str:
    prompts_dir = Path(__file__).parent / "prompts"
    return (prompts_dir / name).read_text()


def collect_text(messages: list) -> str:
    parts = []
    for msg in messages:
        if isinstance(msg, AssistantMessage):
            for block in msg.content:
                if isinstance(block, TextBlock):
                    parts.append(block.text)
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Agent runner
# ---------------------------------------------------------------------------

async def run_agent(prompt: str, cwd: str, max_turns: int = 50) -> str:
    """Run the Claude Code agent and return collected text output."""
    options = ClaudeCodeOptions(
        max_turns=max_turns,
        cwd=cwd,
    )

    messages = []
    async for message in claude_code_sdk.query(prompt=prompt, options=options):
        messages.append(message)
        # Print progress to Actions log
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock) and block.text.strip():
                    print(f"[agent] {block.text[:200]}")

    return collect_text(messages)


# ---------------------------------------------------------------------------
# Issue flow
# ---------------------------------------------------------------------------

async def handle_issue(
    repo_full_name: str,
    issue_number: int,
    comment_body: str,
    project_dir: str,
) -> None:
    """Read issue context, plan, implement, open PR."""
    print(f"[agent] Handling issue #{issue_number}")
    ctx = gh.get_issue_context(repo_full_name, issue_number)

    # Build planner prompt
    planner_template = read_prompt("planner.md")
    planner_prompt = f"""{planner_template}

---

## Issue #{ctx.number}: {ctx.title}

**Body:**
{ctx.body}

**Comments:**
{chr(10).join(f'- {c}' for c in ctx.comments)}

**Trigger comment:**
{comment_body}

**Repository file structure:**
{run(['find', '.', '-not', '-path', './.git/*', '-not', '-path', '*/node_modules/*', '-type', 'f'], cwd=project_dir)}

Write the plan to `.agent/plan.md`.
"""

    gh.post_issue_comment(
        repo_full_name, issue_number,
        "Planning implementation... I'll update this thread when done."
    )

    # Create branch
    branch = gh.make_branch_name(issue_number, ctx.title)
    setup_git_identity(project_dir)
    git("checkout", "-b", branch, cwd=project_dir)

    # Run planner
    print("[agent] Running planner...")
    await run_agent(planner_prompt, cwd=project_dir, max_turns=10)

    plan_path = Path(project_dir) / ".agent" / "plan.md"
    if not plan_path.exists():
        gh.post_issue_comment(
            repo_full_name, issue_number,
            "Planning failed — `.agent/plan.md` was not created."
        )
        return

    plan_text = plan_path.read_text()
    print(f"[agent] Plan created ({len(plan_text)} chars)")

    # Run coder
    coder_template = read_prompt("coder.md")
    coder_prompt = f"""{coder_template}

---

The plan is already in `.agent/plan.md`. Implement it now.
"""

    print("[agent] Running coder...")
    await run_agent(coder_prompt, cwd=project_dir, max_turns=50)

    # Push branch
    git("push", "-u", "origin", branch, cwd=project_dir)

    # Read summary
    summary_path = Path(project_dir) / ".agent" / "summary.md"
    pr_body = summary_path.read_text() if summary_path.exists() else plan_text

    # Open PR
    pr_url = gh.create_pull_request(
        repo_full_name=repo_full_name,
        title=f"agent: {ctx.title}",
        body=pr_body + f"\n\nCloses #{issue_number}",
        head_branch=branch,
    )

    gh.post_issue_comment(
        repo_full_name, issue_number,
        f"Implementation complete. PR opened: {pr_url}"
    )
    print(f"[agent] Done. PR: {pr_url}")


# ---------------------------------------------------------------------------
# PR flow
# ---------------------------------------------------------------------------

async def handle_pr(
    repo_full_name: str,
    pr_number: int,
    comment_body: str,
    project_dir: str,
) -> None:
    """Read PR context and push fixes/extensions to the existing branch."""
    print(f"[agent] Handling PR #{pr_number}")
    ctx = gh.get_pr_context(repo_full_name, pr_number)

    setup_git_identity(project_dir)
    git("checkout", ctx.head_branch, cwd=project_dir)
    git("pull", "origin", ctx.head_branch, cwd=project_dir)

    # Build combined prompt (plan + code in one pass for PR edits)
    planner_template = read_prompt("planner.md")
    coder_template = read_prompt("coder.md")

    prompt = f"""{planner_template}

---

## PR #{ctx.number}: {ctx.title}

**Body:**
{ctx.body}

**Diff:**
```diff
{ctx.diff[:8000]}
```

**Comments:**
{chr(10).join(f'- {c}' for c in ctx.comments)}

**Trigger comment (what to do):**
{comment_body}

First, write a brief plan to `.agent/plan.md`.

Then implement it:

{coder_template}
"""

    gh.post_issue_comment(
        repo_full_name, pr_number,
        "Working on it... I'll push to this branch when done."
    )

    print("[agent] Running agent on PR...")
    await run_agent(prompt, cwd=project_dir, max_turns=50)

    # Push
    git("push", "origin", ctx.head_branch, cwd=project_dir)

    gh.post_issue_comment(
        repo_full_name, pr_number,
        f"Done — pushed to `{ctx.head_branch}`."
    )
    print("[agent] Done.")


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

async def main() -> None:
    repo = os.environ.get("REPO", "")
    event_name = os.environ.get("EVENT_NAME", "")
    comment_body = os.environ.get("COMMENT_BODY", "")
    issue_number = os.environ.get("ISSUE_NUMBER", "")
    pr_number = os.environ.get("PR_NUMBER", "")

    if not repo:
        print("ERROR: REPO environment variable not set", file=sys.stderr)
        sys.exit(1)

    # The workspace is the checked-out repo
    project_dir = os.environ.get("GITHUB_WORKSPACE", os.getcwd())

    # Ensure .agent dir exists
    (Path(project_dir) / ".agent").mkdir(exist_ok=True)

    if event_name == "issue_comment" and issue_number:
        await handle_issue(repo, int(issue_number), comment_body, project_dir)
    elif event_name == "pull_request_review_comment" and pr_number:
        await handle_pr(repo, int(pr_number), comment_body, project_dir)
    else:
        print(
            f"ERROR: Unhandled event '{event_name}' "
            f"(issue={issue_number}, pr={pr_number})",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
