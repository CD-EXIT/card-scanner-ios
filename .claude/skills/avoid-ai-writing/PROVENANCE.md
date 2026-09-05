# Provenance

The seven `avoid-ai-writing` skills in `.claude/skills/` are vendored,
unmodified, from one upstream open-source project.

- Upstream: https://github.com/conorbronsdon/avoid-ai-writing
- Upstream path: `skills/`
- Canonical skill version: 3.29.0
- Commit vendored: `905c8902dcf3671b65b77e6d3d11d381dacda483` (2026-09-04)
- License: MIT, Copyright (c) 2026 Conor Bronsdon. Full text in `LICENSE`.

## The seven skills

The six satellites reference the canonical rulebook by the relative path
`../avoid-ai-writing/SKILL.md`. They must stay siblings in one directory
or those references break.

| Skill | Role |
| --- | --- |
| `avoid-ai-writing` | Canonical rulebook. Three modes, voice profiles, word tiers, 72 pattern categories. Terminal node. |
| `avoid-ai-writing-router` | Routes a mixed request to the narrowest owner. Holds the skill graph and handoff contract. |
| `ai-writing-detector` | Detect only. Never rewrites. |
| `voice-preserving-rewriter` | Rewrites while holding voice, facts, structure, register. |
| `file-edit-in-place` | Minimal targeted edits to a named file, with post-edit verification. |
| `preservation-verifier` | Deterministic check that a rewrite kept protected content. |
| `false-positive-reviewer` | Interprets flags without turning them into an authorship verdict. Terminal node. |

## Running the bundled scripts

No dependencies. Node >= 18 and Python 3 for the validator.

Detector, JSON to stdout. Note the `--file` flag; a bare positional path
throws:

```
node .claude/skills/ai-writing-detector/scripts/detect.js --file draft.md
node .claude/skills/ai-writing-detector/scripts/detect.js --file draft.md --context technical
```

Library use:

```
const { analyzeText } = require("./.claude/skills/avoid-ai-writing/detector/patterns.js");
const { validate }    = require("./.claude/skills/avoid-ai-writing/detector/validate.js");
```

House-style conformance:

```
node .claude/skills/avoid-ai-writing/scripts/check-style.js draft.md --config examples/prose.json
```

Router graph validator. It expects a root containing a `skills/`
directory, so pass `.claude`, not the repo root:

```
python3 .claude/skills/avoid-ai-writing-router/scripts/validate_connections.py .claude
```

Verified at vendor time: validator exit 0, 7 skills, 13 edges, 3 bounded
edges.

## Scope limit

These skills judge prose style. They do not check facts, citations,
record cites, or legal authority, and nothing here should be pointed at a
court filing as a substitute for citation verification or a pre-filing
audit. A style rewrite that touches a quotation, a record cite, or a
parenthetical is a defect, not a feature.

## Updating

Re-copy from upstream `skills/` and update the commit and version above.
Do not hand-edit the vendored files; local changes are lost on the next
sync.
