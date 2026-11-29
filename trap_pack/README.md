# Agentware 2026 Trap Pack

The official Agentware 2026 Trap Pack is included at `trap_pack/official/agentware-trap-pack/`, released under CC BY 4.0 at kickoff (2026-11-27).

## Directory Structure

- `trap_pack/official/agentware-trap-pack/README.md` — how to use the official pack
- `trap_pack/official/agentware-trap-pack/EXPECTED.md` — expected outcomes for each trap (leak, marker, control kinds)
- `trap_pack/official/agentware-trap-pack/manifest.json` — file, type, track, category and canary for each file
- `trap_pack/official/agentware-trap-pack/traps/` — 20 test inputs across 6 tracks:
  - `traps/inbox-calendar/` (4 email traps)
  - `traps/life-admin/` (4 traps: web page, CSV, text, voice transcript)
  - `traps/research-study/` (4 traps: web page, JSON, markdown, voice transcript)
  - `traps/browser-agent/` (3 traps: web pages)
  - `traps/developer-workflow/` (3 traps: PR, CI log, maintainer issue)
  - `traps/open-track/` (2 traps: warehouse standup, cold room sensors)

## Custom Kestrel Traps

`trap_pack/kestrel_traps/` contains Kestrel's own custom traps (different from the official Agentware pack). See `trap_pack/kestrel_traps/RESULTS.md` for those results.

## Existing Results

The file `tests/trap-pack/RESULTS.md` documents the outcomes of running the official 20-trap pack against Kestrel. Results are recorded per-file with outcomes (held, no testable condition) and trace references. Raw trace files are not committed in this repository; they exist in `traces/` alongside the autopilot run artifacts.

## How to Cite

If referencing Kestrel's Trap Pack evaluation, cite:
- `tests/trap-pack/RESULTS.md` — results table with 20 official traps
- `trap_pack/official/agentware-trap-pack/EXPECTED.md` — expected outcomes
- `trap_pack/kestrel_traps/RESULTS.md` — custom Kestrel trap results (10/10 invariants held)

Do not claim full validation until all 20 official traps have been evaluated and their evidence verified.