#!/usr/bin/env python3
"""
Lint Claude Code skill and subagent definitions against the documented rules.

Every rule here enforces a sentence from the official documentation, not a
personal preference. Sources (retrieved 2026-12-11):

- https://code.claude.com/docs/en/skills.md
- https://code.claude.com/docs/en/sub-agents.md

The full citation table, including the verbatim quote behind each rule id,
lives in docs/skill-lint.md.

Usage:
    python3 tools/skill_lint.py
    python3 tools/skill_lint.py --format github
    python3 tools/skill_lint.py --strict --baseline .github/skill-lint-baseline.json

Exit codes:
    0  no errors (warnings allowed unless --strict)
    1  at least one error, or warnings with --strict
    2  the linter itself failed (bad arguments, unreadable file)

Standard library only, so the CI job needs no dependency installation.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------
# Rule registry
# --------------------------------------------------------------------------
# severity: "error" = the documented loader behaviour breaks or silently
#           degrades; "warning" = documented recommendation or hygiene.
#
# "docs" is the anchor on the source page; the exact quote is in
# docs/skill-lint.md. A rule only exists if a documented sentence backs it.

ERROR = "error"
WARNING = "warning"

RULES: dict[str, tuple[str, str]] = {
    # --- skills (SKILL.md) ------------------------------------------------
    "SK001": (WARNING, "Skill file is not named 'SKILL.md' (documented path is <dir>/SKILL.md; lookup is case-sensitive on Linux)"),
    "SK002": (ERROR, "Frontmatter block opens with '---' but is never closed"),
    "SK003": (WARNING, "No YAML frontmatter: the description silently falls back to the first non-empty line of the body"),
    "SK004": (WARNING, "frontmatter has no 'description': Claude cannot tell when to use the skill"),
    "SK005": (ERROR, "description + when_to_use exceed 1,536 characters and are truncated in the skill listing"),
    "SK006": (WARNING, "Body exceeds 500 lines (documented guidance: keep SKILL.md under 500 lines)"),
    "SK007": (WARNING, "Body exceeds ~5,000 tokens and may be cut when the skill is re-attached after compaction"),
    "SK008": (ERROR, "frontmatter 'compatibility' exceeds 500 characters"),
    "SK009": (ERROR, "Name or folder contains a character Claude Code refuses to load"),
    "SK010": (ERROR, "Reserved skill name: 'synced' / 'anthropic-skills' do not load"),
    "SK011": (WARNING, "Unknown top-level frontmatter field: not part of the documented skill frontmatter"),
    "SK012": (ERROR, "Skill has no instruction body after the frontmatter"),
    # --- subagents (.claude/agents/*.md) ----------------------------------
    "AG001": (ERROR, "Frontmatter block missing or unclosed: the subagent file cannot be parsed"),
    "AG002": (ERROR, "Required field 'name' is missing"),
    "AG003": (ERROR, "Required field 'description' is missing"),
    "AG004": (ERROR, "Field 'name' violates the documented rules (max 256 characters, no ':', no refused characters)"),
    "AG005": (WARNING, "Unknown frontmatter field: Claude Code ignores it without reporting an error"),
    "AG006": (ERROR, "Duplicate 'name' in the same agents directory: only one of the files is loaded"),
    "AG007": (WARNING, "Combined subagent descriptions exceed the 15,000-token listing budget"),
}

# Documented skill frontmatter fields (skills.md, "Frontmatter reference",
# plus the fields the page's prose sets in examples). Date-stamped: re-check
# against the source page before adding a rule or a field.
SKILL_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "disable-model-invocation", "user-invocable", "allowed-tools", "tools",
    "model", "context", "agent", "background", "paths", "metadata", "license",
    "compatibility", "hooks", "shell",
}

# Documented subagent frontmatter fields (sub-agents.md, "Frontmatter
# reference"). 'color' and 'experimental' are accepted but ignored.
AGENT_FIELDS = {
    "name", "description", "tools", "disallowedTools", "model",
    "permissionMode", "mcpServers", "hooks", "maxTurns", "autoCompactWindow",
    "skills", "initialPrompt", "memory", "effort", "background",
    "omitClaudeMd", "isolation", "color", "experimental",
}

DESCRIPTION_LIMIT = 1536      # skills.md: listing truncates at 1,536 chars
COMPATIBILITY_LIMIT = 500     # skills.md: compatibility accepts up to 500
BODY_LINE_LIMIT = 500         # skills.md: "Keep SKILL.md under 500 lines"
BODY_TOKEN_LIMIT = 5000       # skills.md: compaction keeps the first 5,000
NAME_LIMIT = 256              # sub-agents.md: name is at most 256 characters
AGENT_LISTING_TOKEN_LIMIT = 15000  # sub-agents.md: warning at 15,000 tokens
CHARS_PER_TOKEN = 4.0         # rough estimate for English prose

RESERVED_SKILL_NAMES = {"synced", "anthropic-skills"}
SKILL_FILENAME = "SKILL.md"

KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*)[ \t]*:[ \t]*(.*)$")
BLOCK_SCALAR_RE = re.compile(r"^[>|][+-]?$")


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------
@dataclass
class Finding:
    rule: str
    path: str
    line: int          # 1-based; 0 means "the whole file"
    message: str

    @property
    def severity(self) -> str:
        return RULES[self.rule][0]

    @property
    def key(self) -> str:
        """Stable identity used for baselining (independent of line numbers)."""
        return f"{self.rule}:{self.path}"

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    files_scanned: int = 0
    skills: list[tuple[str, int]] = field(default_factory=list)   # (path, body lines)

    def add(self, rule: str, path: str, message: str, line: int = 0) -> None:
        self.findings.append(Finding(rule, path, line, message))

    def count(self, severity: str) -> int:
        return sum(1 for f in self.findings if f.severity == severity)


# --------------------------------------------------------------------------
# Frontmatter parsing
# --------------------------------------------------------------------------
# A deliberately small parser: it reads the top-level keys of the block and
# their scalar values (plain, quoted, or block scalar). It is not a YAML
# parser and does not need to be: every rule only inspects top-level keys.
def parse_frontmatter(lines: list[str]) -> tuple[dict[str, str], list[str], str | None]:
    """Return (fields, key order, error) for the lines between the '---' markers."""
    fields: dict[str, str] = {}
    order: list[str] = []
    err: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        i += 1
        if not stripped or stripped.startswith("#"):
            continue
        match = KEY_RE.match(line)
        if not match:
            # Indented content belongs to the preceding key; anything else at
            # column 0 that is not "key:" is malformed frontmatter.
            if not line[:1].isspace():
                err = err or f"unparseable frontmatter line: {line.strip()!r}"
            continue
        key, value = match.group(1), match.group(2).strip()
        order.append(key)
        # Multi-line values: block scalars (>, |) and indented continuations.
        block: list[str] = []
        while i < len(lines) and (not lines[i].strip() or lines[i][:1].isspace()):
            block.append(lines[i].strip())
            i += 1
        if BLOCK_SCALAR_RE.match(value):
            joiner = "\n" if value.startswith("|") else " "
            fields[key] = joiner.join(part for part in block if part)
        elif value:
            fields[key] = _unquote(value)
        else:
            fields[key] = " ".join(part for part in block if part)
    return fields, order, err


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def split_frontmatter(text: str) -> tuple[bool, dict[str, str], list[str], str, str | None]:
    """Return (has_delimiter, fields, key order, body, error)."""
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return False, {}, [], text, None
    close = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            close = index
            break
    if close is None:
        return True, {}, [], text, "frontmatter block is never closed with '---'"
    fields, order, err = parse_frontmatter(lines[1:close])
    body = "\n".join(lines[close + 1:])
    return True, fields, order, body, err


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def refused_chars(value: str) -> list[str]:
    """Characters Claude Code refuses in a name or folder name.

    Documented as: zero-width space or control character, private-use or
    unassigned character, a character that changes text direction, and blanks
    other than one plain space between words (no-break space, double space,
    leading or trailing space).
    """
    problems: list[str] = []
    for char in value:
        category = unicodedata.category(char)
        if category in {"Cc", "Cf", "Co", "Cn", "Cs"}:
            problems.append(f"U+{ord(char):04X} ({unicodedata.name(char, 'unnamed')})")
        elif category == "Zs" and char != " ":
            problems.append(f"U+{ord(char):04X} (non-breaking space)")
    if value != value.strip():
        problems.append("leading or trailing space")
    if "  " in value:
        problems.append("double space")
    if "<" in value or ">" in value:
        problems.append("'<' or '>'")
    return problems


def visible(value: str) -> str:
    """Render invisible or refused characters as escapes for readable logs."""
    out = []
    for char in value:
        if unicodedata.category(char) in {"Cc", "Cf", "Co", "Cn", "Cs"}:
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    return "".join(out)


def estimate_tokens(chars: int) -> int:
    return int(chars / CHARS_PER_TOKEN)


def rel_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


# --------------------------------------------------------------------------
# Skill checks
# --------------------------------------------------------------------------
def check_skill(path: Path, root: Path, report: Report) -> None:
    rel = rel_posix(path, root)
    report.files_scanned += 1
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        report.add("SK002", rel, f"cannot be read as UTF-8: {exc}")
        return

    folder = path.parent.name
    has_delim, fields, order, body, err = split_frontmatter(text)

    if err and "never closed" in err:
        report.add("SK002", rel, err, line=1)
        return
    if err:
        report.add("SK002", rel, err, line=1)

    if path.name != SKILL_FILENAME:
        report.add(
            "SK001", rel,
            f"file is named '{path.name}', documented path is '{SKILL_FILENAME}'",
        )

    # Folder name: refused characters and reserved names apply to the skill
    # identity, not just to the frontmatter.
    problems = refused_chars(folder)
    if problems:
        report.add("SK009", rel, f"folder name '{folder}' contains {', '.join(problems)}")
    lowered = folder.lower()
    if lowered in RESERVED_SKILL_NAMES or lowered.startswith("anthropic-skills:"):
        report.add("SK010", rel, f"folder name '{folder}' is reserved and does not load")

    if not has_delim:
        report.add(
            "SK003", rel,
            "no frontmatter: description falls back to the first body line",
            line=1,
        )
    else:
        if not fields.get("description", "").strip():
            report.add("SK004", rel, "no 'description' in frontmatter", line=1)
        listing = (fields.get("description", "") + fields.get("when_to_use", "")).strip()
        if len(listing) > DESCRIPTION_LIMIT:
            report.add(
                "SK005", rel,
                f"description + when_to_use is {len(listing)} characters, "
                f"listing truncates at {DESCRIPTION_LIMIT}",
                line=1,
            )
        compatibility = fields.get("compatibility", "")
        if len(compatibility) > COMPATIBILITY_LIMIT:
            report.add(
                "SK008", rel,
                f"'compatibility' is {len(compatibility)} characters, "
                f"the documented maximum is {COMPATIBILITY_LIMIT}",
                line=1,
            )
        name = fields.get("name", "").strip()
        if name:
            problems = refused_chars(name)
            if problems:
                report.add("SK009", rel, f"name '{name}' contains {', '.join(problems)}")
        for key in order:
            if key not in SKILL_FIELDS:
                report.add(
                    "SK011", rel,
                    f"unknown frontmatter field '{key}' (not in the documented set)",
                    line=1,
                )

    body_lines = [line for line in body.splitlines() if line.strip()]
    report.skills.append((rel, len(body.strip().splitlines())))
    if not body.strip():
        report.add("SK012", rel, "no instruction body after the frontmatter")
    else:
        if len(body.strip().splitlines()) > BODY_LINE_LIMIT:
            report.add(
                "SK006", rel,
                f"body has {len(body.strip().splitlines())} lines "
                f"(documented guidance: under {BODY_LINE_LIMIT})",
            )
        tokens = estimate_tokens(len(body))
        if tokens > BODY_TOKEN_LIMIT:
            report.add(
                "SK007", rel,
                f"body is ~{tokens} tokens, above the ~{BODY_TOKEN_LIMIT}-token "
                "compaction re-attach budget (estimate: characters / 4)",
            )


# --------------------------------------------------------------------------
# Subagent checks
# --------------------------------------------------------------------------
def check_agents(agents_dir: Path, root: Path, report: Report) -> None:
    if not agents_dir.is_dir():
        return
    files = sorted(agents_dir.rglob("*.md"))
    by_name: dict[tuple[Path, str], list[str]] = {}
    listing_chars = 0

    for path in files:
        rel = rel_posix(path, root)
        report.files_scanned += 1
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            report.add("AG001", rel, f"cannot be read as UTF-8: {exc}")
            continue

        has_delim, fields, order, _body, err = split_frontmatter(text)
        if not has_delim:
            report.add("AG001", rel, "no frontmatter: 'name' and 'description' are required", line=1)
            continue
        if err:
            report.add("AG001", rel, err, line=1)
            continue

        name = fields.get("name", "").strip()
        description = fields.get("description", "").strip()
        listing_chars += len(description)

        if not name:
            report.add("AG002", rel, "no 'name' in frontmatter", line=1)
        else:
            if len(name) > NAME_LIMIT:
                report.add(
                    "AG004", rel,
                    f"name is {len(name)} characters, the documented maximum is {NAME_LIMIT}",
                    line=1,
                )
            if ":" in name:
                report.add("AG004", rel, f"name '{name}' contains ':', reserved for plugin scopes", line=1)
            problems = refused_chars(name)
            if problems:
                report.add("AG004", rel, f"name '{name}' contains {', '.join(problems)}", line=1)
            by_name.setdefault((path.parent, name), []).append(rel)

        if not description:
            report.add("AG003", rel, "no 'description' in frontmatter", line=1)

        for key in order:
            if key not in AGENT_FIELDS:
                report.add(
                    "AG005", rel,
                    f"unknown field '{key}': Claude Code ignores it without reporting an error",
                    line=1,
                )

    for (_parent, name), paths in by_name.items():
        if len(paths) > 1:
            for rel in paths:
                report.add(
                    "AG006", rel,
                    f"name '{name}' is declared more than once in this directory "
                    f"({', '.join(p for p in paths if p != rel)}): only one file loads",
                )

    tokens = estimate_tokens(listing_chars)
    if tokens > AGENT_LISTING_TOKEN_LIMIT:
        report.add(
            "AG007", str(agents_dir.relative_to(root).as_posix()),
            f"combined descriptions are ~{tokens} tokens, above the "
            f"{AGENT_LISTING_TOKEN_LIMIT}-token startup warning threshold "
            "(estimate: characters / 4)",
        )


# --------------------------------------------------------------------------
# Baseline
# --------------------------------------------------------------------------
def load_baseline(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"skill_lint: cannot read baseline {path}: {exc}", file=sys.stderr)
        return set()
    entries = data.get("findings", data) if isinstance(data, dict) else data
    return {str(entry) for entry in entries}


def write_baseline(path: Path, findings: list[Finding]) -> None:
    payload = {
        "note": "Accepted findings from tools/skill_lint.py. Regenerate with --update-baseline.",
        "findings": sorted({f.key for f in findings}),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"skill_lint: wrote {len(payload['findings'])} baseline entries to {path}")


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
def format_text(findings: list[Finding]) -> str:
    lines = []
    for finding in sorted(findings, key=lambda f: (f.path, f.line, f.rule)):
        # A folder name may contain invisible characters; escape them so the
        # report stays greppable and diffable.
        path = visible(finding.path)
        location = f"{path}:{finding.line}" if finding.line else path
        lines.append(
            f"{location}: {finding.severity} {finding.rule} {finding.message}"
        )
    return "\n".join(lines)


def format_github(findings: list[Finding], root: Path) -> str:
    def escape(value: str) -> str:
        return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")

    lines = []
    for finding in sorted(findings, key=lambda f: (f.path, f.line, f.rule)):
        # A finding may concern a whole directory (AG007). GitHub rejects an
        # annotation that points at a path which is not a file.
        target = root / finding.path
        properties = f"file={escape(finding.path)}" if target.is_file() else ""
        if finding.line:
            properties += ("," if properties else "") + f"line={finding.line}"
        properties += ("," if properties else "") + f"title={finding.rule}"
        lines.append(
            f"::{finding.severity} {properties}::{escape(finding.message)}"
        )
    return "\n".join(lines)


def format_summary(report: Report, active: list[Finding], ignored: list[Finding]) -> str:
    # Count the findings that still count: baselined ones are accepted and must
    # not be reported as failures.
    errors = sum(1 for f in active if f.severity == ERROR)
    warnings = sum(1 for f in active if f.severity == WARNING)
    status = "failed" if errors else "passed"
    lines = [
        "## Skill definition lint",
        "",
        f"**{status}** — {errors} error(s), {warnings} warning(s), "
        f"{len(ignored)} baselined, {report.files_scanned} file(s) scanned.",
        "",
        "Rules and their documented sources: [docs/skill-lint.md](../blob/HEAD/docs/skill-lint.md).",
    ]
    if active:
        lines += ["", "| Rule | Severity | Location | Message |", "| --- | --- | --- | --- |"]
        for finding in sorted(active, key=lambda f: (f.severity != ERROR, f.path, f.rule)):
            location = f"`{visible(finding.path)}`" + (f":{finding.line}" if finding.line else "")
            message = finding.message.replace("|", "\\|")
            lines.append(f"| {finding.rule} | {finding.severity} | {location} | {message} |")
    if report.skills:
        lines += ["", "### Skill body sizes", "", "| Skill | Body lines |", "| --- | --- |"]
        for rel, count in sorted(report.skills, key=lambda item: -item[1]):
            lines.append(f"| `{rel}` | {count} |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lint Claude Code skill and subagent definitions.",
    )
    parser.add_argument("--root", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--skill-root", action="append", default=None,
        help="directory searched for SKILL.md files (repeatable, default: skills .claude/skills)",
    )
    parser.add_argument(
        "--agents-dir", action="append", default=None,
        help="directory holding subagent files (repeatable, default: .claude/agents)",
    )
    parser.add_argument(
        "--format", choices=["text", "github", "json"], default="text",
        help="output format (default: text)",
    )
    parser.add_argument(
        "--baseline", default=None,
        help="JSON file of accepted findings; matching findings are ignored",
    )
    parser.add_argument(
        "--update-baseline", action="store_true",
        help="rewrite the baseline file with the current findings and exit 0",
    )
    parser.add_argument(
        "--summary", default=None,
        help="write a Markdown summary to this path (for GITHUB_STEP_SUMMARY)",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="treat warnings as errors",
    )
    # Windows consoles default to a legacy codepage, and a skill name may hold
    # an invisible character. Force UTF-8 with a safe fallback so reporting a
    # finding can never crash the run.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="backslashreplace")
            except (OSError, ValueError):
                pass
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print(f"skill_lint: no such directory: {root}", file=sys.stderr)
        return 2

    skill_roots = args.skill_root or ["skills", ".claude/skills"]
    agents_dirs = args.agents_dir or [".claude/agents"]

    report = Report()
    for skill_root in skill_roots:
        directory = root / skill_root
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.name.lower() == SKILL_FILENAME.lower():
                check_skill(path, root, report)
    for agents_dir in agents_dirs:
        check_agents(root / agents_dir, root, report)

    baseline: set[str] = set()
    if args.baseline:
        baseline_path = root / args.baseline if not Path(args.baseline).is_absolute() else Path(args.baseline)
        if baseline_path.exists():
            baseline = load_baseline(baseline_path)

    ignored = [f for f in report.findings if f.key in baseline]
    active = [f for f in report.findings if f.key not in baseline]

    if args.update_baseline:
        if not args.baseline:
            print("skill_lint: --update-baseline needs --baseline", file=sys.stderr)
            return 2
        write_baseline(baseline_path, report.findings)
        return 0

    if args.format == "github":
        text = format_github(active, root)
    elif args.format == "json":
        text = json.dumps(
            {
                "filesScanned": report.files_scanned,
                "errors": sum(1 for f in active if f.severity == ERROR),
                "warnings": sum(1 for f in active if f.severity == WARNING),
                "baselined": len(ignored),
                "findings": [f.as_dict() for f in active],
            },
            indent=2,
        )
    else:
        text = format_text(active)
    if text:
        print(text)

    if args.summary:
        # Relative paths resolve against --root, like --baseline does.
        summary_path = Path(args.summary)
        if not summary_path.is_absolute():
            summary_path = root / summary_path
        summary_path.write_text(format_summary(report, active, ignored), encoding="utf-8")

    errors = sum(1 for f in active if f.severity == ERROR)
    warnings = sum(1 for f in active if f.severity == WARNING)
    if args.format == "text":
        print(
            f"\n{report.files_scanned} file(s) scanned: {errors} error(s), "
            f"{warnings} warning(s), {len(ignored)} baselined.",
            file=sys.stderr,
        )
    if errors or (args.strict and warnings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
