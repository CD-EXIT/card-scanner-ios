# Provenance

This skill is vendored, unmodified, from an upstream open-source project.

- Upstream: https://github.com/conorbronsdon/avoid-ai-writing
- Upstream path: `skills/avoid-ai-writing/`
- Skill version: 3.29.0
- Commit vendored: `905c8902dcf3671b65b77e6d3d11d381dacda483` (2026-09-04)
- License: MIT, Copyright (c) 2026 Conor Bronsdon. Full text in `LICENSE`.

## What is here

- `SKILL.md` - the rulebook. Three modes (rewrite, detect, edit), voice
  profiles, the word replacement table, and 72 pattern categories.
- `detector/patterns.js` - `analyzeText(text)` returns a score plus an
  `issues` array of typed findings with suggested replacements.
- `detector/validate.js` - `validate(original, rewritten)` checks that a
  rewrite did not alter quoted material, code blocks, tables, links, or
  headings it had no business touching.
- `detector/CATEGORIES.md` - the pattern category reference.
- `scripts/check-style.js` - CLI conformance check against a house-style
  config: `node scripts/check-style.js <file.md> --config <config.json>`.
- `examples/` - sample style configs (`prose.json`, `technical.json`).
- `agents/openai.yaml` - upstream metadata for non-Claude agent runtimes.
  Unused by Claude Code, kept so the vendored copy stays byte-identical
  to upstream.

No external dependencies. Requires Node >= 18 to run the detector scripts.

## Updating

Re-copy `skills/avoid-ai-writing/` from upstream and update the commit and
version above. Do not hand-edit the vendored files; local changes will be
lost on the next sync.
