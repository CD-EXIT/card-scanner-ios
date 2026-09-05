#!/usr/bin/env python3
"""Stop hook. Flags banned AI tells in the response that just went out.

WHAT THIS CAN AND CANNOT DO. Read this before relying on it.

It CANNOT suppress a bad response. Claude Code's Stop hook fires after the
text is already in the transcript. Blocking does not retract or re-roll it;
it prevents the turn from ending and feeds `reason` back as the next
instruction, so the correction arrives as an ADDITIONAL turn. The bad text
stays on screen. Anthropic documents no hook that validates assistant text
before it is committed.
  https://code.claude.com/docs/en/hooks

So this is a catch-and-correct, not a filter. For voice rules that must
apply from the first word, the documented lever is always-on context
(.claude/CLAUDE.md, .claude/rules/) or an output style, which modifies the
system prompt itself. A hook is the backstop, not the primary control.

Reads `last_assistant_message` from stdin, which the docs direct hooks to
use instead of parsing transcript_path, because the transcript is not
guaranteed to contain the final message at Stop time.

Blocking caps at 8 consecutive blocks by default
(CLAUDE_CODE_STOP_HOOK_BLOCK_CAP). This script stops at MAX_BLOCKS below,
well under that, so it can never trap a session.

Install in the REPO settings so it also runs in Claude Code on the web:
cloud sessions do not read ~/.claude/settings.json.

  .claude/settings.json
  {"hooks": {"Stop": [{"matcher": "", "hooks": [
    {"type": "command", "command": "python3 .claude/hooks/voice-gate.py"}]}]}}

Skipped before scanning: fenced code, inline code, blockquotes, link
targets, URLs and paths. Quoting an opinion that says "well settled" or
naming a CI matrix is not a tell.
"""

import json
import os
import re
import sys
import tempfile

MAX_BLOCKS = 3
REASON_CAP = 9000          # docs cap hook output strings at 10,000 chars

HARD = [
    ("non-ASCII typography (UP format: ASCII only)",
     r"[—–…‘’“”−​ ]",
     "Standard hyphen, straight quotes, three periods, plain space."),
    ("banned word (UP halt_and_rewrite)",
     r"\b(meaningfully|materially|substantively|effectively|fundamentally|notably|robust|seamless|comprehensive|delve|delves|delving|leverage|leverages|leveraging|straightforward|genuinely|honestly)\b",
     "Cut it, or say the specific thing it stands in for."),
    ("report header on a reply (UP halt_and_rewrite)",
     r"(?mi)^\s*#{0,6}\s*\**\s*(bottom line|key takeaways?|executive summary|tl;?dr|findings|tier \d|phase \d|layer \d|priority \d)\b",
     "Answer the question. A reply is not a report."),
    ("performed memory (UP; voice-non-legal #memory-discipline)",
     r"(?i)\b(since you(?:'ve| have)?\b|as we discussed|i remember|based on what i know|you mentioned)",
     "Apply the context silently. Never declare it."),
    ("compliment opener (voice-non-legal hardlock)",
     r"(?i)\b(great question|good question|excellent question|you nailed it|great point|fair point)\b",
     "Delete. Start with the answer."),
    ("therapy voice (voice-non-legal hardlock)",
     r"(?i)\b(i hear you|that sounds (frustrating|hard|difficult)|i understand how|i can only imagine)\b",
     "Delete."),
    ("process narration (voice-non-legal hardlock)",
     r"(?i)(\blet me (think|start by|begin by|walk you)|i'?ll (consider|start by|begin by)|\bfirst,? (let me|i'?ll)|here'?s what i'?ll do)",
     "Do the thing. Do not announce the thing."),
    ("throat-clearing opener (drafting-voice #anti-ai-tells)",
     r"(?mi)^\s*(importantly|notably|significantly|critically|crucially|indeed|interestingly)\s*,",
     "Delete the opener. Lead with the point."),
    ("noting-filler (drafting-voice #anti-ai-tells)",
     r"(?i)(it'?s worth (noting|naming|saying|stating)|it is worth (noting|naming|saying|stating)|i should note|it should be noted|it bears (mention|emphasis)|worth considering)",
     "State the point. This family regenerates by synonym; treat any "
     "'worth X-ing' construction as a hit."),
    ("generic closer (drafting-voice #anti-ai-tells)",
     r"(?i)\b(in conclusion|at the end of the day|at bottom|in essence|at its core|taken together|all told)\b",
     "Delete. End on the substance."),
    ("metaphor-noun filler (drafting-voice; voice-non-legal cascade ban)",
     r"(?i)\b(cascade|cascades|cascading|tapestry|constellation|landscape|ecosystem|fabric of|the arc of)\b",
     "Name the literal subject."),
    ("AI evidentiary verb (drafting-voice #anti-ai-tells)",
     r"(?i)\b(evinces|underscores|speaks to the|goes to the heart)\b",
     "Use shows, establishes, proves, or quote the record."),
    ("faux-judicial with no cite (drafting-voice #anti-ai-tells)",
     r"(?i)\b(well settled that|beyond peradventure|black letter law|time-?honored|bedrock principle)\b",
     "Cite the authority or delete."),
    ("faux quantification (drafting-voice #anti-ai-tells)",
     r"(?i)\b(many courts have held|numerous decisions|an overwhelming majority|countless cases|myriad)\b",
     "Cite the cases or drop the volume claim."),
    ("hedging (UP never_guess; drafting-voice)",
     r"(?i)\b(arguably|may well|to a certain extent|in some sense|it'?s possible that|one could argue)\b",
     "State the claim, or search until you can."),
    ("permission-asking on ungated work (voice-non-legal anti-pattern)",
     r"(?i)(would you like me to|do you want me to|shall i|should i go ahead|let me know if you'?d like)",
     "Just do it. He gates what he wants gated."),
]

# Structural tells. A wordlist cannot reach these; these are the shapes.
STRUCT = [
    ("contrast pivot, overused",
     r"(?i)(is not the (problem|issue|point|fix)\.\s+[A-Z]|that is not [a-z ]+\.\s+That is)",
     "\"X is not the problem. Y is.\" Say the point once, directly."),
    ("closing directive",
     r"(?i)(?:\n|\A)[^\n]{0,120}\b(send me|give me|tell me) (the|your|it)\b[^\n]{0,80}\.\s*\Z",
     "Do not end every reply by assigning homework."),
]

FENCE = re.compile(r"```.*?```", re.S)
INLINE = re.compile(r"`[^`\n]*`")
QUOTE = re.compile(r"(?m)^\s*>.*$")
LINKS = re.compile(r"\]\([^)]*\)")
URL = re.compile(r"https?://\S+")
PATH = re.compile(r"(?:/[\w.\-]+){2,}")


def scrub(text):
    out = text
    for pat in (FENCE, INLINE, QUOTE, LINKS, URL, PATH):
        out = pat.sub(lambda m: " " * len(m.group(0)), out)
    return out


def state_file(sid):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", sid or "nosession")
    return os.path.join(tempfile.gettempdir(), "voice-gate-%s.json" % safe)


def bump(sid):
    p = state_file(sid)
    n = 0
    try:
        with open(p) as fh:
            n = int(json.load(fh).get("blocks", 0))
    except (OSError, ValueError, AttributeError, TypeError):
        n = 0
    n += 1
    try:
        with open(p, "w") as fh:
            json.dump({"blocks": n}, fh)
    except OSError:
        pass
    return n


def main():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        sys.exit(0)

    # Documented guard: already continuing because of a stop hook.
    if payload.get("stop_hook_active"):
        sys.exit(0)

    text = payload.get("last_assistant_message") or ""
    if not text.strip():
        sys.exit(0)

    scanned = scrub(text)
    hits = []
    for label, pattern, guidance in HARD + STRUCT:
        found = re.findall(pattern, scanned)
        if not found:
            continue
        shown = []
        for f in found[:4]:
            s = f if isinstance(f, str) else next((x for x in f if x), "")
            s = s.strip()
            if s and s not in shown:
                shown.append(s)
        quoted = ", ".join('"%s"' % s for s in shown) if shown else "(match)"
        hits.append("- %s: %s\n  Fix: %s" % (label, quoted, guidance))

    if not hits:
        sys.exit(0)

    if bump(payload.get("session_id", "")) > MAX_BLOCKS:
        sys.stderr.write("voice-gate: cap reached, allowing\n")
        sys.exit(0)

    reason = (
        "The response you just sent violates Aaron's voice rules. It is "
        "already on his screen; this cannot retract it. Post one corrected "
        "version, say nothing about the hook, and do not apologize.\n\n"
        + "\n".join(hits)
        + "\n\nRegister: a smart lawyer talking to another smart person "
          "across a table. Short sentences. Everyday words. One idea per "
          "sentence. No preamble, no headers on a conversational reply, no "
          "narration, no closing directive."
    )[:REASON_CAP]

    json.dump({"decision": "block", "reason": reason}, sys.stdout)
    sys.exit(0)


if __name__ == "__main__":
    main()
