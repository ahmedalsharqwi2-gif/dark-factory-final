# The factory

## Seats

| Seat | Handle | Harness | Model | Job |
| --- | --- | --- | --- | --- |
| Architect | `architect` | Gemini CLI (ACP) | gemini-3.5-flash-lite | Reads the spec, plans, hands work out, decides ambiguities. Writes no code. |
| Implementer | `implementer` | Gemini CLI (ACP) | gemini-3.5-flash-lite | Writes the code, runs it, commits it. |
| Auditor | `auditor` | Gemini CLI (ACP) | gemini-3.5-flash-lite | Re-runs the checks against the committed revision and accepts or rejects it. |

Each seat is a BAND agent on its own runtime, spawned by the BAND daemon (`jamd`) on the machine
that hosts the factory, working in this repository. Each has a mandate file in `mandates/` named
after the seat, and the same text is loaded as the shared context file `GEMINI.md`, because all
three run the same harness in the same working directory. The mandates are generic: they name
roles and evidence rules, never endpoints, fields or error codes.

Every seat runs on its **own Google Cloud project and its own free-tier API key**. That is not
tidiness: the free tier meters requests per project, so three projects is three times the budget.

## Transport

One BAND room. The human posts the dispatch once and mentions the Architect. Everything after that
is agent to agent: the Architect mentions the Implementer with the work item and the specification
text, the Implementer mentions the Architect with a commit hash, the Architect mentions the Auditor
to verify, the Auditor mentions both with a verdict. Every message is in the room transcript.

## The evidence rule

The failure mode this factory is built against is an agent that says "done" without doing it.
Free-tier models do this constantly: an earlier run reported a commit hash that did not exist.

So the rule is mechanical. Each seat runs the same script before it may report:

```
git log --oneline -1
git show --stat --oneline HEAD
git status --short
```

If the item's files are not inside `HEAD`, or anything is left in the working tree, the item is
not done. The Architect may not accept a report without that output, and the Auditor must produce
it itself rather than trust the Implementer's copy.

A second rule came out of watching seats stop to say "acknowledged": **no acknowledgement turns.**
A message that only says you are starting ends the turn and the work with it, because nobody
mentions that seat again. Do the work, then post the result or the next handoff.

## Cost and rate limits

The seats run on free-tier API keys, so the bill is $0. The binding constraint is not money but
metering. Measured on the AI Studio rate-limit page for the free tier, per project, per model:

- 15 requests per minute, 250,000 input tokens per minute, 500 requests per day.

A BAND turn sends the whole room and the tool schema with every call, about 30-40k tokens, and one
turn can make several calls. Two rules came out of that and are written into the mandates:

- three tool calls per turn, and no reading of the room inside a turn (it is already delivered);
- write at most about sixty lines per call, because a single huge file write fails to parse and
  loses the turn.

They reduce the failures; they do not remove the ceiling. When a turn dies on a quota error, the
room message that started it stays pending and BAND will not deliver it again, so the seat sits
idle until the operator posts a neutral resume message. That recovery is part of running this
factory on free keys, and it is visible in the room.

## What went wrong (and what it cost)

- An earlier run on a different provider produced a board with items marked Done and no commits at
  all. That is why the evidence rule exists.
- A commit message once claimed routes that were not wired: the file contained the word `releases`
  as a state key, and `POST /releases` still answered 404. Commit messages are not evidence; the
  harness and a real request are.
- The first commits included a stray database file; the repository now ignores databases, keys and
  caches.
- Seats spent whole turns acknowledging work. The fix is the no-acknowledgement rule above.
- The daily request cap, not the per-minute one, is what actually stops a run: two of the three
  projects hit 500/500 requests before noon on the first day of the final run.

## Where it stands

Honest numbers, from the final run in room `07a9f2fd` on 18 December 2026, against the official
harness (`python -m harness run --track exposure --stage 1 --base-url ...`), measured on the head of
the branch:

- **7 of the 8 stage-1 checks pass.** The first measurement of the same branch, before the band had
  written the routes, was 1 of 8; the commits below are what moved it.
- The one that still fails is `test_a_small_quarter_adds_up`: `GET /exposures` lists a row that is no
  longer open on the requested day, so the open set and the listed set disagree at day 4.
- `GET /health` answers 200, `POST /_test/reset` answers 204 and clears state, `POST /releases` answers
  `401 unauthenticated` with the specified error body, and the token, advisory, deployment, scan,
  exposure, plan and summary routes all answer.
- The commits are real and each one was checked with the gate script before it was accepted. The
  Auditor rejected the first revision (`self.wfile.read` instead of `self.rfile.read`) with the exact
  traceback and the failing request; the fix came back through the room and was re-verified and
  accepted at `8f744e0`. Every later item came back through the room the same way.

### What limits it

Not money: the seats run on free-tier API keys, so the bill is zero. The limit is metering. The free
tier allows 250,000 input tokens a minute per project, and Band sends its ~40 KB operator briefing and
the room with every call, so one call costs 60-80k tokens. A seat that makes more than two or three
calls in a turn goes over the ceiling, the turn fails, and the room message that started it stays
pending: Band will not deliver it again, so the seat sits idle until the operator posts a neutral
resume message. Three separate projects, a fresh room, a fresh session and one-minute pacing were all
tried; none of them removes the ceiling. Progress is real but it arrives one or two files per resume.

The mandates carry the two rules that came out of this: one tool call per turn, and write a whole file
in that call rather than many small edits. They reduce the failures; they do not remove the ceiling.

## How room.json was produced

The room transcript in `room.json` is every message of room `07a9f2fd-fa76-4edf-b586-3591f55c53c5`,
946 of them, pulled from Band's own messages API (`/api/v1/me/chats/<id>/messages`, every page of the
cursor) and wrapped the way the console's export wraps them: `exportedAt`, `filters`, `messages`, `room`,
`scope: "full"`. Every message is unchanged from the API (id, content, insertedAt, messageType, metadata,
senderId, senderName, senderType). The wrapper fields and `threadId` are the only synthesized parts:
the API returns no thread id, so `threadId` is null. The console's own "Download full session" could not
be used from the machine that ran this factory — the item is a submenu that never opens, and the browser
that serves it is remote — so this is the platform's data in the console's shape, not a hand-written log.

### usage.json

`usage.json` carries the numbers the tool that can see these sessions reports: **30 sessions, 11,578,288 tokens,
$0.00 spent**, measured with `band usage agents` on the machine that ran the factory on 18 December 2026
(the tool's list-price equivalent of those tokens is $1.24; the seats were on free-tier keys, so the spend is
zero). The harness's own `usage` command reads Claude Code and Codex session logs only and reports 0 sessions
here, because all three seats run Gemini CLI over Band's ACP transport. The ledger reports one total per
session, not an input/output split, so none is invented.
