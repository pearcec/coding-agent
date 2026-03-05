"""
GitHub interaction helpers using PyGithub.

Provides functions to read issue/PR context and post results back to GitHub.
"""

import os
import re
from dataclasses import dataclass
from github import Github, GithubException


@dataclass
class IssueContext:
    number: int
    title: str
    body: str
    comments: list[str]
    labels: list[str]
    repo_full_name: str


@dataclass
class PRContext:
    number: int
    title: str
    body: str
    diff: str
    comments: list[str]
    base_branch: str
    head_branch: str
    repo_full_name: str


def get_github_client() -> Github:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise ValueError("GITHUB_TOKEN environment variable not set")
    return Github(token)


def get_repo(repo_full_name: str):
    g = get_github_client()
    return g.get_repo(repo_full_name)


def get_issue_context(repo_full_name: str, issue_number: int) -> IssueContext:
    """Fetch issue body, comments, and labels."""
    repo = get_repo(repo_full_name)
    issue = repo.get_issue(issue_number)

    comments = [c.body for c in issue.get_comments()]
    labels = [l.name for l in issue.labels]

    return IssueContext(
        number=issue_number,
        title=issue.title,
        body=issue.body or "",
        comments=comments,
        labels=labels,
        repo_full_name=repo_full_name,
    )


def get_pr_context(repo_full_name: str, pr_number: int) -> PRContext:
    """Fetch PR body, diff, and review comments."""
    repo = get_repo(repo_full_name)
    pr = repo.get_pull(pr_number)

    # Get the unified diff
    import urllib.request
    diff_url = pr.diff_url
    req = urllib.request.Request(
        diff_url,
        headers={"Authorization": f"token {os.environ.get('GITHUB_TOKEN', '')}"}
    )
    try:
        with urllib.request.urlopen(req) as resp:
            diff = resp.read().decode("utf-8", errors="replace")
    except Exception:
        diff = "(diff unavailable)"

    # Combine issue comments + review comments
    issue_comments = [c.body for c in repo.get_issue(pr_number).get_comments()]
    review_comments = [c.body for c in pr.get_review_comments()]
    comments = issue_comments + review_comments

    return PRContext(
        number=pr_number,
        title=pr.title,
        body=pr.body or "",
        diff=diff,
        comments=comments,
        base_branch=pr.base.ref,
        head_branch=pr.head.ref,
        repo_full_name=repo_full_name,
    )


def post_issue_comment(repo_full_name: str, issue_number: int, body: str) -> None:
    """Post a comment on an issue or PR."""
    repo = get_repo(repo_full_name)
    issue = repo.get_issue(issue_number)
    issue.create_comment(body)


def create_pull_request(
    repo_full_name: str,
    title: str,
    body: str,
    head_branch: str,
    base_branch: str = "main",
) -> str:
    """Create a pull request and return its URL."""
    repo = get_repo(repo_full_name)
    pr = repo.create_pull(
        title=title,
        body=body,
        head=head_branch,
        base=base_branch,
    )
    return pr.html_url


def branch_exists(repo_full_name: str, branch_name: str) -> bool:
    """Check if a branch exists in the repo."""
    repo = get_repo(repo_full_name)
    try:
        repo.get_branch(branch_name)
        return True
    except GithubException:
        return False


def sanitize_branch_name(text: str) -> str:
    """Convert arbitrary text into a valid git branch name."""
    # lowercase, replace spaces and special chars with hyphens
    name = text.lower()
    name = re.sub(r'[^a-z0-9-]', '-', name)
    name = re.sub(r'-+', '-', name)
    name = name.strip('-')
    # truncate to reasonable length
    return name[:60]


def make_branch_name(issue_number: int, issue_title: str) -> str:
    """Generate a branch name from an issue number and title."""
    slug = sanitize_branch_name(issue_title)
    return f"agent/issue-{issue_number}-{slug}"
