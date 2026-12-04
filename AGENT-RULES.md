# BRAT — Standing rules for the build agent
 
These rules apply to **every** spec and milestone (SPEC-00, SPEC-00.1, SPEC-01, ...). A spec may add rules but never removes these.
 
## 1. Workflow
- Planning happens elsewhere. Specs are the contract. Build only what the current spec and milestone ask for.
- Work in milestones. Stop after each one and wait for the go-ahead. Never chain milestones on your own.
- Never leave the tree red. If a milestone can't pass its gate, stop and report why.
- Push only to the `private` remote (`brat-dev`). Never to `origin`.
 
## 2. Honesty
- Paste real command output. "Passes" without output counts as not done.
- Never make a check pass by turning it off. No `ignore_errors`, broad `# type: ignore`, `# noqa`, skipped tests, or disabled contracts for **new** code. If you must exempt something, name it exactly, give the reason, and list it under DEVIATIONS.
- Say "untested" or "guess" when that's the truth.
 
## 3. Standard gate
```
uv run pytest -q
uv run ruff check
uv run ruff format --check
uv run mypy
uv run lint-imports
```
 
## 4. Explain what you built (required every milestone)
 
The project owner is building this to learn as well as to ship. After every milestone, write `docs/build-log/<SPEC>-M<n>.md` **and** include it in your reply. Plain language, no jargon without explaining it. Sections:
 
1. **In one paragraph:** what this milestone added and why it matters for BRAT.
2. **How the pieces connect:** a short flow, for example `CLI → registry → Command.run() → backend → Envelope → renderer`, naming the real files.
3. **Key code to read:** 3–6 entries, each `path:line`, plus one sentence on what to look at there and why it's designed that way.
4. **Try it yourself:** 3–5 copy-paste commands that work with no hardware (use `--backend virtual` or `--backend replay` when relevant), with what the output should look like.
5. **New concepts:** any library, pattern, or Bluetooth term introduced in this milestone, each explained in 1–2 sentences (e.g. "Protocol (typing)", "pydantic model", "JSONL", "LocalLink").
6. **Decisions you made:** anything the spec left open, what you chose, and the trade-off.
7. **What's fragile:** what's most likely to break later, and why.
 
## 5. Milestone reply format
```
MILESTONE: <SPEC> M<n>
COMMITS: <hash> <message> (one per line)
GATE:
  pytest: <summary line>
  ruff check: <result>
  ruff format: <result>
  mypy: <result>
  lint-imports: <contracts kept/broken>
  <milestone-specific outputs>
EXEMPTIONS: <every ignore/noqa/contract exemption added this milestone, with reason, or "none">
DEVIATIONS: <none | list with reason>
EXPLAIN: <the full build-log entry from §4>
NEXT: waiting for go-ahead on M<n+1>
```
