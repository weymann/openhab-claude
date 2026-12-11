# Skill definition lint

Validates every skill and subagent definition in this repository against the
official Claude Code documentation. One job of the `Repository checks` workflow,
which runs on every pull request and on every push to `main`.

The workflow has no path filter on purpose. GitHub reports no status for a
workflow it skipped, so a required check that only runs for some pull requests
leaves the others waiting for a status that never arrives.

The check exists because two of the documented failure modes are **silent**: a
missing `description` falls back to the first line of the body, and an
unrecognized subagent field is ignored without an error. Both produce a skill
that looks fine and behaves wrong.

## Running it locally

```bash
# Human-readable report
python3 tools/skill_lint.py

# Same output format the pull request check uses
python3 tools/skill_lint.py --format github

# Fail on warnings too
python3 tools/skill_lint.py --strict
```

Exit code `0` means no errors, `1` means at least one error (or a warning under
`--strict`), `2` means the linter itself failed.

## The other two checks

The same workflow runs two more jobs. Both apply to the whole repository, not
only to the skill definitions.

| Job | What it enforces | Run it locally |
| --- | --- | --- |
| Markdown format | `.markdownlint.yaml`, the openHAB rules | `npx --yes markdownlint-cli2@0.24.2 "**/*.md"` |
| DCO sign-off | `Signed-off-by:` trailer on every non-merge commit | `python3 tools/check_signoff.py --base origin/main` |

The Markdown job matters beyond this repository: the openHAB build runs
markdownlint with the same rule set, so a file that passes here passes there
too. Details and the reasoning behind both checks are in
[ADR-002](ADR/002-markdown-and-dco-checks.md).

## Sources

Every rule enforces a sentence from one of these two pages, retrieved on
2026-12-11. A rule that no documented sentence supports does not belong here.

- <https://code.claude.com/docs/en/skills.md>
- <https://code.claude.com/docs/en/sub-agents.md>

## Rules for skills

Applies to every file named `SKILL.md` (any case) below `skills/` or
`.claude/skills/`. Override with `--skill-root`.

| ID | Severity | Check | Documented source |
| --- | --- | --- | --- |
| SK001 | warning | File is not named `SKILL.md` | The documented layout is `<dir>/SKILL.md`; lookup is case-sensitive on Linux runners |
| SK002 | error | Frontmatter opens with `---` but never closes | "Every skill needs a `SKILL.md` file with two parts: YAML frontmatter between `---` markers … and markdown content" |
| SK003 | warning | No YAML frontmatter at all | "If omitted, uses the first non-empty line of the markdown content" |
| SK004 | warning | No `description` in the frontmatter | "`description` … Claude uses this to decide when to apply the skill" |
| SK005 | error | `description` + `when_to_use` above 1,536 characters | "the combined `description` and `when_to_use` text is truncated at 1,536 characters in the skill listing" |
| SK006 | warning | Body above 500 lines | "Keep `SKILL.md` under 500 lines. Move detailed reference material to separate files." |
| SK007 | warning | Body above roughly 5,000 tokens | "keeping the first 5,000 tokens of each. Re-attached skills share a combined budget of 25,000 tokens" |
| SK008 | error | `compatibility` above 500 characters | "`compatibility` … Accepts a string of up to 500 characters" |
| SK009 | error | Refused characters in the name or folder name | "Claude Code refuses a command name or a frontmatter `name` that contains characters such as these: a zero-width space or a control character … a blank other than one plain space between words" |
| SK010 | error | Reserved skill name | "don't name a skill folder `synced`"; a name that "is `anthropic-skills` or starts with `anthropic-skills:` doesn't load" |
| SK011 | warning | Unknown top-level frontmatter field | The documented frontmatter field set in the "Frontmatter reference" table |
| SK012 | error | No instruction body after the frontmatter | "markdown content with the instructions Claude follows when the skill runs" |

## Rules for subagents

Applies to every `*.md` file below `.claude/agents/`, scanned recursively.
Override with `--agents-dir`.

| ID | Severity | Check | Documented source |
| --- | --- | --- | --- |
| AG001 | error | Frontmatter missing or unclosed | "Subagents are Markdown files with YAML frontmatter"; "Only `name` and `description` are required" |
| AG002 | error | Required field `name` is missing | "Only `name` and `description` are required" |
| AG003 | error | Required field `description` is missing | "Only `name` and `description` are required" |
| AG004 | error | `name` is longer than 256 characters, contains `:`, or holds a refused character | "Unique identifier of at most 256 characters … Names can't contain `:`, which is reserved for plugin-scoped identifiers" |
| AG005 | warning | Unknown frontmatter field | "Claude Code ignores a field it doesn't recognize without reporting an error" |
| AG006 | error | Two files in one agents directory declare the same `name` | "If two files under the same `.claude/agents/` directory declare the same name, Claude Code loads only one of them" |
| AG007 | warning | Combined descriptions above 15,000 tokens | "When the combined descriptions of your subagents, except the built-in ones, exceed 15,000 tokens, Claude Code shows a warning at startup" |

## What is deliberately not checked

- **Whether an instruction is any good.** The linter measures documented
  constraints, not clarity, scope or duplication.
- **Whether a `description` triggers the right prompts.** That needs an
  evaluation run in a fresh session, not a schema check.
- **Body size between 150 and 400 lines.** That range is a team heuristic, not
  a documented rule, so it is not enforced.
- **Token counts.** Both token rules use `characters / 4` as an estimate for
  English prose. They are thresholds for a warning, not measurements.

## Rollout

By default only errors fail the pull request, so the existing warnings can be
worked off without blocking unrelated changes.

To make warnings blocking, either pass `--strict` in the workflow, or accept
the current findings once and fail on anything new:

```bash
# Record the current findings as accepted
python3 tools/skill_lint.py --baseline .github/skill-lint-baseline.json --update-baseline

# Then run with the baseline; new findings fail, the recorded ones do not
python3 tools/skill_lint.py --baseline .github/skill-lint-baseline.json
```

The baseline key is `rule:path`, so a finding follows a file when its line
numbers move. Renaming or moving a skill needs a baseline refresh.

## Current findings in this repository

At the time of writing the check reports 18 warnings and no errors:

- **9 skill files are named `skill.md`** instead of `SKILL.md` (`SK001`). Git
  records the case, so these files stay lowercase on a case-insensitive
  working copy only by convention — a Linux runner or cloud session may not
  find them.
- **11 of 13 skills carry no frontmatter** (`SK003`), so their listing entry is
  the first body line, for example `# Role: $Dev (Pragmatic Full-Stack
  Developer)`. That line states a persona, not a trigger.

Both are decisions for a follow-up change, not defects the check may fix on its
own. See `docs/ADR/001-skill-lint-ci-check.md` for why the check ships with
warnings instead of failing.
