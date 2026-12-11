#!/usr/bin/env python3
"""
Verify that every non-merge commit in a range carries a DCO sign-off.

openHAB requires the Developer Certificate of Origin on every contribution:
each commit carries a trailer naming the person who has the right to submit it.

    Signed-off-by: Full Name <email@example.com>

The check runs on the pull request range, not on history, so an old commit
without a sign-off does not block an unrelated pull request. Merge commits are
exempt: GitHub writes them, and the DCO applies to the commits a contributor
authors.

Usage:
    python3 tools/check_signoff.py --base origin/main
    python3 tools/check_signoff.py --base origin/main --format github
    python3 tools/check_signoff.py --base origin/main --summary "$RUNNER_TEMP/dco.md"

Exit codes:
    0  every commit is signed off
    1  at least one commit is missing a sign-off, or the author email differs
    2  the check itself failed (bad arguments, git error)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ERROR = "error"
WARNING = "warning"

# Record separator between commits, unit separator between fields.
RECORD_SEP = "\x1e"
FIELD_SEP = "\x1f"
LOG_FORMAT = (
    f"%x1e%H{FIELD_SEP}%an{FIELD_SEP}%ae{FIELD_SEP}%s{FIELD_SEP}"
    "%(trailers:key=Signed-off-by,valueonly)"
)

SIGNOFF_EMAIL_RE = re.compile(r"<([^>]+)>")


@dataclass
class Commit:
    sha: str
    author_name: str
    author_email: str
    subject: str
    signoffs: list[str]

    @property
    def short(self) -> str:
        return self.sha[:9]

    def signoff_emails(self) -> list[str]:
        emails = []
        for signoff in self.signoffs:
            match = SIGNOFF_EMAIL_RE.search(signoff)
            if match:
                emails.append(match.group(1).strip().lower())
        return emails


@dataclass
class Finding:
    severity: str
    message: str
    sha: str = ""
    subject: str = ""

    def as_dict(self) -> dict:
        return {
            "severity": self.severity,
            "message": self.message,
            "sha": self.sha,
            "subject": self.subject,
        }


def git(root: Path, *args: str) -> str:
    """Run a git command and return its stdout, raising on failure."""
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} failed ({result.returncode}): "
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return result.stdout


def read_commits(root: Path, base: str, head: str) -> list[Commit]:
    """Every non-merge commit in base..head, newest first."""
    raw = git(root, "log", "--no-merges", f"--format={LOG_FORMAT}", f"{base}..{head}")
    commits = []
    for record in raw.split(RECORD_SEP):
        record = record.strip("\n")
        if not record:
            continue
        fields = record.split(FIELD_SEP)
        if len(fields) < 5:
            continue
        sha, author_name, author_email, subject, trailer_block = fields[:5]
        # `valueonly` already strips the "Signed-off-by:" key, so every
        # non-empty line of the block is one signature.
        signoffs = [line.strip() for line in trailer_block.splitlines() if line.strip()]
        commits.append(
            Commit(
                sha=sha.strip(),
                author_name=author_name.strip(),
                author_email=author_email.strip(),
                subject=subject.strip(),
                signoffs=signoffs,
            )
        )
    return commits


def check(commits: list[Commit]) -> list[Finding]:
    findings: list[Finding] = []
    for commit in commits:
        if not commit.signoffs:
            findings.append(
                Finding(
                    ERROR,
                    "missing 'Signed-off-by:' trailer "
                    "(fix: git commit --amend -s, or git rebase --signoff)",
                    commit.sha,
                    commit.subject,
                )
            )
            continue
        emails = commit.signoff_emails()
        author = commit.author_email.strip().lower()
        if emails and author not in emails:
            # openHAB's DCO check requires the sign-off to match the commit
            # author, so a mismatch fails there too.
            findings.append(
                Finding(
                    ERROR,
                    f"sign-off email {', '.join(emails)} does not match the "
                    f"commit author {commit.author_email}",
                    commit.sha,
                    commit.subject,
                )
            )
    return findings


def format_text(findings: list[Finding], commits: list[Commit]) -> str:
    lines = []
    for finding in findings:
        lines.append(f"{finding.sha[:9]} {finding.severity} {finding.message}: {finding.subject}")
    signed = len(commits) - len({f.sha for f in findings if f.severity == ERROR})
    lines.append(f"{len(commits)} commit(s) checked, {signed} signed off.")
    return "\n".join(lines)


def format_github(findings: list[Finding]) -> str:
    def escape(value: str) -> str:
        return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    lines = []
    for finding in findings:
        message = f"{finding.sha[:9]} {finding.message}: {finding.subject}"
        lines.append(
            f"::{finding.severity} title=DCO sign-off::{escape(message)}"
        )
    return "\n".join(lines)


def format_summary(findings: list[Finding], commits: list[Commit]) -> str:
    errors = sum(1 for f in findings if f.severity == ERROR)
    warnings = sum(1 for f in findings if f.severity == WARNING)
    status = "failed" if errors else "passed"
    lines = [
        "## DCO sign-off",
        "",
        f"**{status}** — {len(commits)} commit(s) checked, {errors} unsigned, "
        f"{warnings} with a sign-off that does not match the author.",
        "",
        "openHAB requires `Signed-off-by: Full Name <email>` on every commit.",
        "Fix with `git rebase --signoff origin/main`.",
    ]
    if findings:
        lines += ["", "| Commit | Severity | Message | Subject |", "| --- | --- | --- | --- |"]
        for finding in findings:
            subject = finding.subject.replace("|", "\\|")
            message = finding.message.replace("|", "\\|")
            lines.append(
                f"| `{finding.sha[:9]}` | {finding.severity} | {message} | {subject} |"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                pass

    parser = argparse.ArgumentParser(
        description="Verify DCO sign-off on every non-merge commit in a range.",
    )
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--base", default=None,
        help="base ref to compare against; defaults to $GITHUB_BASE_REF, then origin/main",
    )
    parser.add_argument("--head", default="HEAD", help="head ref (default: HEAD)")
    parser.add_argument(
        "--format", choices=["text", "github", "json"], default="text",
        help="output format (default: text)",
    )
    parser.add_argument(
        "--summary", default=None,
        help="write a Markdown summary to this path (for GITHUB_STEP_SUMMARY)",
    )
    args = parser.parse_args(argv)

    root = Path(args.root)
    base = args.base
    if not base:
        env_ref = os.environ.get("GITHUB_BASE_REF", "").strip()
        base = f"origin/{env_ref}" if env_ref else "origin/main"

    try:
        commits = read_commits(root, base, args.head)
    except RuntimeError as exc:
        print(f"check_signoff: {exc}", file=sys.stderr)
        return 2

    findings = check(commits)

    if args.format == "github":
        text = format_github(findings)
    elif args.format == "json":
        text = json.dumps(
            {
                "base": base,
                "head": args.head,
                "commits": len(commits),
                "unsigned": sum(1 for f in findings if f.severity == ERROR),
                "findings": [f.as_dict() for f in findings],
            },
            indent=2,
        )
    else:
        text = format_text(findings, commits)
    if text:
        print(text)

    if args.summary:
        summary_path = Path(args.summary)
        if not summary_path.is_absolute():
            summary_path = root / summary_path
        summary_path.write_text(format_summary(findings, commits), encoding="utf-8")

    return 1 if any(f.severity == ERROR for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
