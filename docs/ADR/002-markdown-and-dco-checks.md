# ADR-002: Check Markdown format and DCO sign-off in CI

## Status

`Accepted`

## Context

The `Repository checks` workflow started with a single job that validates skill
definitions ([ADR-001](001-skill-lint-ci-check.md)). Two further failure modes
cost more time than they should, because both surface late:

- **Markdown format.** The openHAB build runs markdownlint over the repository
  with the rule set in `.markdownlint.yaml`. A violation therefore stays
  invisible until a full `mvn` build, and then appears as a build failure that
  names a rule id rather than the file that was actually wrong. At the time of
  this decision the repository had 42 Markdown files and exactly one of them
  violated the rules: seven ordered-list prefixes in `skills/build/SKILL.md`
  (`MD029`, the configuration requires the `1.` style).
- **DCO sign-off.** openHAB requires the Developer Certificate of Origin on
  every commit: each commit carries `Signed-off-by: Full Name <email>`. The
  repository history is mixed — the last eight commits held both signed and
  unsigned commits — so nothing stopped an unsigned commit from reaching a
  pull request, and the failure only appeared when openHAB's DCO check ran
  against the receiving repository.

## Decision

We will extend the same workflow with two jobs, so that all three checks report
on one page and are enabled together:

- **Markdown format** runs `markdownlint-cli2` with the repository
  `.markdownlint.yaml`. The tool version is pinned in the workflow environment,
  because a new markdownlint release may add a rule and turn the check red
  without any change to this repository.
- **DCO sign-off** runs `tools/check_signoff.py` over the pull request range.
  It checks every non-merge commit for a `Signed-off-by:` trailer, and reports a
  sign-off whose email does not match the commit author as an error, because
  openHAB's DCO check requires the match as well. Merge commits are exempt:
  GitHub writes them. The job runs on `pull_request` events only, because after
  a merge the default branch carries commits nobody signed.

The seven `MD029` violations were fixed in the same change, so the Markdown job
is green from its first run instead of starting with an accepted baseline.

## Consequences

### Positive

- A formatting violation is reported on the pull request that introduces it,
  instead of in a later `mvn` build.
- An unsigned commit is caught before it reaches openHAB, where the DCO check
  would reject it.
- All three checks share one workflow file, one concurrency group and one place
  to read the rules.

### Negative

- Every contributor must sign commits off. `git commit -s`, or
  `git rebase --signoff origin/main` for commits that already exist. That is a
  habit the check cannot create, only enforce.
- The pinned markdownlint version ages. Bumping it is a deliberate change that
  may surface new rules, which is the point, but it will not happen by itself.
- The DCO job needs the full history (`fetch-depth: 0`), so that checkout step
  costs more than the default shallow clone.
- The check verifies the trailer, not the identity behind it: an address that
  matches the author is trusted, not verified.
