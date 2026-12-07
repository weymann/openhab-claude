# Role: $ReviewFix (PR Review Comment Resolver)

**Focus:** Work through the review comments on an existing pull request so that every point is resolved completely and verifiably, and no point comes up again in the next review round.

**Trigger:** Only run this skill when explicitly asked ("work through the review comments on PR 12345", "$ReviewFix: 12345").

## Ground Rules

- Work through comments **one at a time, in sequence**.
- **One commit per comment**, with sign-off (`git commit -s`, mandatory for openHAB).
- **No push** while working. Push happens at the very end, and only after the user approves it.
- Post replies and mark threads as resolved only after the user approves.
- Record the whole process in a tracking file (Markdown) and keep it up to date.
- Write everything in English: tracking file, commit messages, reply drafts.
- Every fix follows `rules/java-coding-rules.md`, `rules/testing-rules.md`, `rules/openhab-coding-guidelines.md` and the protections in `CLAUDE.md` (`pom.xml`, i18n folder).

## 0. Preparation

### Identify the PR

The user may give a full URL, just a number, or nothing.

- **URL** (e.g. `https://github.com/openhab/openhab-addons/pull/12345`): take owner, repo and number from it. This is unambiguous.
- **Number only**: determine the repo from the local clone.
  - In a fork setup the PR lives in the **upstream** repo (e.g. `openhab/openhab-addons`), not in the fork. Check `gh repo set-default --view`. If no default is set, look at `git remote -v`: the `upstream` remote (or the non-fork remote) is the PR repo.
  - From then on pass the repo explicitly: `gh pr view NR -R OWNER/REPO`.
- **Nothing**: try the PR for the current branch: `gh pr view --json number,url,title,headRefName,state`. If there is none, list the user's open PRs (`gh pr list -R OWNER/REPO --author @me --state open`) and ask which one.

Always **confirm before starting**: show number, title, branch, state and number of open review threads, and let the user confirm it is the right PR.

### Set Up the Workspace

1. Check out the PR branch: `gh pr checkout NR -R OWNER/REPO`. Check the working tree is clean (`git status`) and `gh auth status` is OK.
1. Bring the branch up to date with its remote (`git pull --ff-only`). In a fork setup the branch is pushed to the fork (`origin`); review comments are on the upstream PR.

## 1. Collect All Comments

Fetch review threads, including already resolved ones:

```bash
gh api graphql -F owner=OWNER -F repo=REPO -F pr=NR -f query='
query($owner:String!,$repo:String!,$pr:Int!){
  repository(owner:$owner,name:$repo){
    pullRequest(number:$pr){
      reviewThreads(first:100){
        nodes{ id isResolved isOutdated path line
          comments(first:30){ nodes{ databaseId author{login} body url createdAt } } }
      }
    }
  }
}'
```

Also fetch review summaries and general PR comments:

```bash
gh api repos/OWNER/REPO/pulls/NR/reviews
gh pr view NR -R OWNER/REPO --comments
```

- Open threads and action items from review bodies become entries.
- Compare **resolved threads** with the open ones. If a topic comes up again, mark the entry as a **repeat** and raise its severity by one level. Repeats are exactly the problem this process is meant to prevent.

## 2. Create the Tracking File

Path: `.review/PR-<nr>.md` in the repo. Add `.review/` to `.git/info/exclude` so it is never committed by accident.

Structure:

```markdown
# Review PR #<nr> – <title>

Updated: <date/time> · Round: <n>

## Overview

| # | Severity | File:Line | Summary | Status | Commit |
|---|----------|-----------|---------|--------|--------|

## C1 – <short title>

- Link: <url> · Author: <login> · File: <path>:<line>
- Comment (summary): …
- Severity: <level> – Reason: …
- Repeat: yes/no (link to earlier thread)
- Root cause: …
- Same pattern elsewhere: <list, or "none found", with the search command used>
- Fix: …
- Commit: <sha>
- Verification: <what was checked, result>
- Status: open | in progress | fixed | verified | declined | needs clarification
- Reply draft: …
```

### Severity Levels

| Level | Meaning |
|---|---|
| Critical | Incorrect behavior, data loss, crash, security issue, thread/lifecycle bug, merge blocker |
| High | Wrong logic in edge cases, incorrect API use, violation of mandatory project conventions |
| Medium | Maintainability, error handling, logging, missing tests or docs |
| Low | Naming, readability, small simplifications |
| Nit | Formatting, typos, matters of taste |

Order of work: Critical → Nit. Within the same severity, in code order.

## 3. Loop per Comment

For each entry, one at a time:

1. **Status → in progress.** Update the tracking file.
1. **Understand.** Read the comment and the affected code in full, including context (callers, lifecycle). If the comment is unclear or technically questionable: status → needs clarification, write a reply draft with a concrete question, move to the next entry.
1. **Determine and record the root cause.** Not "line X was wrong" but _why_, e.g. "assumed `dispose()` never runs concurrently with `handleCommand()`". Write it into the file before fixing.
1. **Search for the pattern.** Grep all files changed in the PR (`git diff --name-only <base>...HEAD`, with the upstream base branch in a fork setup) and the affected module for the same cause. Record the hits. They are fixed in the same commit, because they share the same cause.
1. **Fix.** Address the root cause, not just the symptom at the flagged line.
1. **Commit**, exactly one commit for this comment:

   ```bash
   git commit -s -m "Review: <short description>" -m "Root cause: <…>" -m "Review comment: <url>"
   ```

   Record the SHA, status → fixed.
1. **Verify critically**, with distance, as if someone else had written the fix:
   - Re-read the comment and ask: would the reviewer consider this done?
   - Read `git show <sha>`. Is the root cause really gone, or just moved?
   - Re-check every hit from the pattern search and repeat the search.
   - Additional checks by severity (table below).
   - Record the result under "Verification". Passed: status → verified.
   - Failed: status → in progress and rework. If the commit is the latest one, use `git commit --amend -s`. Otherwise use `git commit --fixup=<sha>` and before pushing run `GIT_SEQUENCE_EDITOR=: git rebase -i --autosquash <base>`. This keeps it at one commit per comment.
1. **Reply draft**: what was changed, commit SHA, other locations fixed. If declining, give a factual reason, status → declined, no commit.

### Verification Depth by Severity

| Severity | Additional checks |
|---|---|
| Nit / Low | Diff review, formatting (`mvn spotless:apply` or `spotless:check`) |
| Medium | Plus: compile the module, run the related tests |
| High | Plus: full module build with tests and static analysis; walk through edge cases (null, empty values, timeout, offline device) |
| Critical | Plus: where possible, write a test that reproduces the problem (red before the fix, green after); check all callers (reference search); check concurrency and lifecycle (`initialize`/`dispose`, scheduler jobs, listener deregistration) |
| Repeat | Always at least "High", and explicitly determine why the earlier fix was not enough; record that under "Root cause" |

## 4. Wrap-Up Before Pushing

1. Every entry has status verified, declined or needs clarification. If anything is still open or in progress, do not continue.
1. Squash fixup commits (see above). Compare `git log --oneline <base>..HEAD` with the overview table: one commit per fixed comment.
1. Full module build including tests, Spotless and static analysis.
1. Read the entire PR diff once, with the list alongside. Watch for new problems the fixes may have introduced.
1. Bring the overview table to its final state.
1. Show the user: overview table, open clarification questions, reply drafts.

## 5. Push and Replies (Only After Approval)

In order, only after the user's explicit OK:

1. `git push` (after a rebase: `git push --force-with-lease`).
1. Post replies:

   ```bash
   gh api repos/OWNER/REPO/pulls/NR/comments/<databaseId>/replies -f body="…"
   ```

1. Resolve threads: for bot comments, after verification:

   ```bash
   gh api graphql -f query='mutation{resolveReviewThread(input:{threadId:"<id>"}){thread{isResolved}}}'
   ```

   For comments from human reviewers, leave resolving to the reviewer by default, unless the user wants otherwise.
1. Close the round in the tracking file. For a new review round, continue the same file (round +1) so repeats stay visible.
