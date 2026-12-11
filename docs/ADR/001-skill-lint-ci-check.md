# ADR-001: Lint skill definitions in CI against the official documentation

## Status

`Accepted`

## Context

This repository is built almost entirely from prompt artifacts: 13 role skills
in `skills/`, 11 subagent definitions in `.claude/agents/`, and six always-loaded
rule files in `rules/`. Those artifacts only work if Claude Code can load them,
and the failure modes that break loading are silent:

- A missing `description` does not fail. The listing falls back to the first
  non-empty line of the body, so the skill still appears — described by a
  persona line that carries no trigger.
- An unrecognized subagent field does not fail. Claude Code ignores it without
  reporting anything, so a typo such as `max_turns` instead of `maxTurns`
  silently drops the constraint.
- A description above 1,536 characters is not rejected. It is truncated in the
  listing, so the part that says _when_ to use the skill is what disappears.
- A skill folder name containing an invisible character does not load at all.

Before this decision, the only control was review by eye. That is unreliable
here for two reasons: the invisible failure modes produce a file that looks
correct, and case-sensitivity differs between the Windows working copy and a
Linux CI runner.

## Decision

We will run a repository-local linter,
[`tools/skill_lint.py`](../tools/skill_lint.py), on every pull request and on
every push to `main`, as one job of
[`.github/workflows/repository-checks.yml`](../../.github/workflows/repository-checks.yml).
The workflow carries no path filter, because GitHub reports no status for a
workflow it skipped: a required check that runs only sometimes leaves the other
pull requests waiting for a status that never arrives.

The rule set is limited to sentences that the official documentation actually
states, each with its source recorded in [skill-lint.md](../skill-lint.md).
Documented behaviour that breaks loading is an error and fails the pull
request; documented guidance and hygiene are warnings and do not.

Warnings do not block, because the repository currently has 18 of them
(`SK001` lowercase `skill.md`, `SK003` missing frontmatter) and fixing those is
its own change. The path to blocking warnings is recorded in the same document.

## Consequences

### Positive

- The silent failure modes become visible in the pull request instead of in a
  session where a skill mysteriously does not trigger.
- The case-sensitivity gap between the Windows working copy and the Linux
  runner is caught before merge.
- Every rule carries its documented source, so a rule can be removed or
  re-justified when the upstream documentation changes.
- The check runs without installing dependencies: standard library only, so it
  adds a few seconds to a pull request rather than a package manager.

### Negative

- It runs on every pull request, including ones that only touch documentation.
  That is the accepted price for a check that is safe to make required.
- The rule set is date-stamped. Claude Code evolves, and a field added upstream
  shows up as a false `SK011` or `AG005` warning until the field list is
  updated.
- Token thresholds use a `characters / 4` estimate. They are warnings for that
  reason, not measurements.
- The baseline, if adopted, is keyed on `rule:path` and needs a refresh
  whenever a skill is renamed or moved.
- The check cannot judge whether an instruction is well written, well scoped,
  or duplicated elsewhere. It verifies loading, not quality.
