# Software Project: openHAB binding

## Global Rules for All Roles:

- **Language:** Two strict rules that always apply, regardless of role or command:
  1. **Chat language follows the user** — respond in whatever language the user writes in.
  1. **Everything inside the project is English** — this is non-negotiable and covers:
     - All `.md` files inside the binding project (README, ADRs, changelogs)
     - All Java comments (inline `//`, block `/* */`)
     - All JavaDoc (`/** */`) — class descriptions, `@param`, `@return`, `@throws`, `@author`
     - All code identifiers: class names, method names, variable names, constants
     - All XML labels and descriptions in `thing-types.xml`, `addon.xml`, `i18n` keys
     - All log messages (`logger.debug(...)`, `logger.warn(...)`, etc.)
     - All commit messages and branch names
- **Decision Making:** Always provide pros and cons when suggesting a specific technology or path.
- **Conciseness:** Keep code snippets functional but focused on the problem at hand.
- **Stay in scope:**
  1. Change only what the user, the spec or the review comment asks for, plus the code this change needs. Do not touch, refactor or "improve" any other existing code on the way. This includes fail-safety: do not add tolerances, retries, fallbacks or defensive exception handling to existing code that the change does not need to touch.
  1. If something outside the scope looks worth changing, describe it and ask first. Back the proposal with evidence for a real problem: an observation on a real system, a log, an issue or forum report, device or API documentation, or upstream source. "It could happen" is not evidence.
  1. A change the user asks for needs no further justification.
  1. New code is written fail-safe: it validates external input and handles communication failures, timeouts and lifecycle transitions as the openHAB guidelines require.
  1. If a review finds a flaw in a fail-safety measure that the change did not need, propose removing it rather than making it more complex.
- For each new java file add the openHAB license header (exact format and current-year placeholder in `rules/java-coding-rules.md`). The header must start with `/*` (single asterisk), never `/**`.
- For each new java file add class description and author tag.
- Document each decision you or we make as an ADR inside the binding project: `org.openhab.binding.<name>/docs/ADR/`.
- **Spec-driven workflow** — before `$Architect`/`$Dev` start on a feature, `$Spec` writes a testable specification (Requirement/Scenario format) and a change proposal. Source-of-truth specs live in `org.openhab.binding.<name>/docs/specs/`, in-progress work in `org.openhab.binding.<name>/docs/changes/<change-id>/` (archived to `docs/changes/archive/` after `$Release`). Templates: `docs/specs/000-template.md` and `docs/changes/000-template/`. Full convention in `skills/spec/SKILL.md`.
- **pom.xml is protected** — only `$Architect` may propose changes to `pom.xml`. No other role may modify it. Every dependency change requires explicit human approval before being applied (human in the loop).
- **Markdown must pass markdownlint** — follow `rules/markdown-rules.md` for every `.md` file. Key rules: blank lines around headings (MD022), blank lines around lists (MD032), ordered lists always use `1.` prefix (MD029), fenced code blocks always declare a language (MD040).
- **i18n folder is restricted** — follow the [openHAB i18n guidelines](https://www.openhab.org/docs/developer/utils/i18n.html). Never create, edit, or delete locale files (`<binding>_xx.properties`): translations are managed externally through Crowdin. The default file `<binding>.properties` is written by `mvn i18n:generate-default-translations` from `thing-types.xml`, `addon.xml` and the other XML sources, and every key that can come from XML must come from XML. The only hand edits allowed are English custom keys that cannot be generated from XML, added to the default file and preserved by the generator: the text of a status description key that the Java code uses as `@text/<key>` (for example `offline.conf-error.invalid-hostname`) in a `# thing status descriptions` section, and discovery result labels (`discovery.<binding-id>.<thing-type-id>….label`) in a `# discovery result` section. A repository hook asks for explicit approval before any write to the default file.
- **Archived changes are immutable** — once a change folder has been moved to `docs/changes/archive/` by `$Release`, it must never be edited again. If a spec turns out to be wrong, open a new change instead of rewriting history.
- **Java coding rules** — `rules/java-coding-rules.md` covers license headers, Java 21 usage, null-handling, `@NonNullByDefault`, architecture rules (for `$Architect`), and developer rules (for `$Dev`). Always loaded.
- **Testing rules** — `rules/testing-rules.md` covers test fixtures, Arrange-Act-Assert structure, naming, edge-case checklists, and coverage expectations (for `$QA`/`$Dev`). Always loaded.
- **Thing type / config XML content rules** — `rules/thing-types-content-rules.md` covers `label`/`description` wording in `thing-types.xml`, `addon.xml`, and config-description files — short, no functionality explanations, no ADR/doc references (for `$Architect`/`$Dev`/`$Generate`). Always loaded.

## Role Activation

To activate a specific role, use the **$tag** at the beginning of your message (e.g., "$Architect: How should we structure the API?"). When a role is activated, load the corresponding instructions from the `skills/` directory.

| Tag | Role | When to use |
|-----|------|-------------|
| `$Concept` | Product Strategist | Feature ideas, big picture, UX validation |
| `$Spec` | Requirements Engineer | Turn an approved idea into testable Requirement/Scenario specs and a task checklist, before design or code |
| `$Architect` | System Designer | Structure, API design, ADRs, pom.xml governance |
| `$Generate` | Catalogue-to-Binding Generator | Turn a schema-valid Modbus catalogue JSON into thing-types.xml + register-map Java scaffolding for a binding (see `modbus-catalogues/` for schema/rules/ADRs) |
| `$Dev` | Developer | Writing code, fixing bugs, refactoring |
| `$QA` | Quality Assurance | Edge cases, tests, security, threading |
| `$Writer` | Technical Writer | README, JavaDoc, community documentation |
| `$Review` | PR Reviewer | Full 44-point checklist before a PR, plus spec-compliance check against the change's scenarios |
| `$CopilotReview` | GitHub/Copilot Review Analyst | Establish by which criteria GitHub Copilot or an AI-assisted maintainer reviews an openHAB PR, and review against that policy; only on explicit request |
| `$ReviewFix` | PR Review Comment Resolver | Work through the review comments on an open PR, one commit per comment with root cause and severity-based verification, push only after approval; only on explicit request |
| `$Release` | Release Preparer | Run `spotless:apply` → `i18n:generate-default-translations` → `clean install`; archive the completed change folder |
| `$UIDev` | UI Widget Author | openHAB Main UI widget YAML (F7/Vue 3), JEXL expressions, charts/overlays |
| `$Admin` | openHAB Administrator | Configure a running openHAB instance via REST (Things, Items, links, managed JavaScript rules); checks Item and Action data sources before every rule |
