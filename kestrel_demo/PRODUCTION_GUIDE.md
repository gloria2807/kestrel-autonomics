# Kestrel Demo Video Production Guide

## 1. Setup & Recording Tools

### Option A: OBS Studio (Recommended - Free)
1. Download: obsproject.com
2. Install and open
3. Create new scene: Kestrel Demo
4. Add Display Capture source: select monitor or window
5. Add Audio Input Capture: select microphone
6. Set output: File > Settings > Output > Recording > MP4

### Option B: Windows Game Bar (Built-in)
1. Press Win + G on keyboard
2. Click Yes, this is a game if prompted
3. Click Start recording (or Win + Alt + R)
4. Stop: Win + Alt + R again
5. Files saved: Videos/Captures/

### Option C: QuickTime Player (Mac)
1. Open QuickTime Player
2. File > New Screen Recording
3. Click recording options: select microphone, set quality
4. Click record, click stop when done
5. File > Save

## 2. Pre-Recording Preparation

### A. Clean Terminal Setup
1. Open PowerShell in Kestrel project directory
2. cd "C:\Users\nkema\OneDrive\Desktop\kestrel autonomics"
3. Activate venv: .\.venv\Scripts\Activate.ps1
4. Start backend (if not already running): .\.venv\Scripts\python -m backend.app
5. Wait for server to start (you will see: Uvicorn running on http://127.0.0.1:8000)

### B. Verify Kestrel is Ready
1. Check status: python kestrel.py status
2. Expected: kill_switch engaged: false, latest_runs shows previous completed run

### C. Have Ready: Full Demo Command
1. python kestrel.py autopilot --profile demo
2. This will start the full pipeline. You need to know when key stages happen.

## 3. Demo Script - 3:00 Minutes Exact (Problem-First Opening)

">In 2025, only 6 of about 20 robots finished a humanoid-robot half-marathon in Beijing. The other 14 stumbled and fell, handlers running alongside to catch them before they hit the ground. It was a moment of vulnerability captured by China Daily, and it stands for something bigger: behind every industrial robot statistic is a real moment of failure, of downtime, of lost productivity.

>4.66 million industrial robots now work in factories ([IFR 2025]), and unplanned downtime costs the world's 500 largest companies $1.4 trillion a year ([Siemens 2024]). Full, sourced case: docs/PITCH.md.

>For robotics teams, every stumble means lost time, wasted parts, delayed pipelines. Finding failures early, reliably, and without risking human safety is the difference between shipping on schedule and watching your schedule slip.

>Kestrel is continuous integration for robot controllers. It was built for this problem.

>Kestrel runs a 12-joint quadruped in MuJoCo physics and works entirely on its own. No human in the loop. No cloud. No API keys. Just local CPU.

>1. It starts itself. The Sentinel runs scheduled hardening cycles and turns every field incident report dropped into inbox/incidents into a run. No button, no command.

>2. It reads hostile input safely. It extracts only physical conditions from reports. Embedded instructions are logged and ignored, enforced in code.

>3. It hunts for failure. It finds the breaking point of every disturbance by bisection, then a bandit chooses new attacks.

>4. It trains a fix. PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process.

>5. It refuses to trust itself. Baseline and candidate run on identical seeded scenarios; a gate on outcomes only (never training reward) promotes or rejects.

>6. It leaves a receipt. Every step records what it saw, what it decided, which tool it called and what came back, and kestrel replay re-executes the trail. Everything runs locally on a CPU. No GPU, no cloud, no account, no API key. A test run costs $0.

>[0:15] The system starts itself. A hardening cycle runs every 6 hours at boot, each with a new seed, so a new region of the search gets explored. No button, no command.

>[0:45] Stage 2: Stress search. Kestrel hunts for failure by bisection, then a bandit chooses new attacks - stride timing, combined disturbances, refinements. In this run: 38 failures found across 10 disturbance types.

>[1:15] Training attempt 1: 401k PPO steps. Reward rises, but the gate checks outcomes only - not training reward. This candidate: rejected. Why? 4 of 16 previously passing scenarios now failed.

>[1:45] Kestrel diagnosed the failed check and changed its own training plan. More rehearsal of passing scenarios, and a stronger pull toward the proven gait. This self-correcting behavior is why rejected candidates become promoted ones.

>[2:15] Training attempt 2: Another 401k steps. Fall rate drops from 20% to 2%. Now the candidate is strong enough for the verification gate.

>[2:45] Gate attempt 2: PASSED and promoted. Baseline file untouched (same SHA-256). Total runtime: 20 minutes 40 seconds on a 12-core laptop CPU. Cost: $0. No GPU. No cloud. No account. No API key.

>Across our runs the gate rejected candidates that improved too little, walked 16% slower, and broke previously passing behaviour. The very first PPO candidate even learned to walk 43% further instead of recovering. Its training reward rose; its outcomes did not.

>Also says no. Across runs the gate rejected candidates that improved too little, walked 16% slower, or broke previously passing behaviour.

>That's Kestrel. An autonomous reliability agent that finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop."

### TIMEKEYS & ACTIONS

#### 0:00-0:15 - Opening: Kestrel Starting
**Visual:**
- Terminal shows: python kestrel.py autopilot --profile demo
- Kestrel initializing, baseline loading
- Maybe show: [init] INFO Starting autopilot run

**Narration:**
>(Use the problem-first opening above - it sets up the "why" before the "what")

**What judge sees:** Agent starting up, preparing to run - context established

#### 0:15-0:45 - Sentinel Schedule & Auto-Start
**Visual:**
- Terminal shows run starting automatically
- Perhaps Sentinel cycle kicking in
- Run entering 'search' stage

**Narration:**
>"The system starts itself. A hardening cycle runs every 6 hours at boot, each with a new seed, so a new region of the search gets explored. No button, no command."

**Key point:** Demonstrates autonomy criterion - system starts without human

#### 0:45-1:15 - Stress Search: Discovering Failures
**Visual:**
- Terminal showing search stage
- Failure being discovered
- Maybe show a disturbance type and "FAILURE" marker
- Counter: "38 failures" or similar

**Narration:**
>"Stage 2: Stress search. Kestrel hunts for the breaking point of every disturbance. It finds the breaking point of every disturbance by bisection, then a bandit chooses new attacks - stride timing, combined disturbances, refinements."

**What judge sees:** Agent actively testing, finding failures

**Judging criterion:** Reliability (20%) + Autonomy (30%)

#### 1:15-1:45 - Training Attempt 1
**Visual:**
- Terminal showing training stage
- Possibly: "rollout fall rate 50% to 18%"
- Maybe show progress bar or timestep counter

**Narration:**
>"Training attempt 1: PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process. 401k PPO steps. Reward rises, but the gate checks outcomes only - not training reward."

#### 1:45-2:15 - Self-Correction Diagnosis
**Visual:**
- Terminal showing analysis
- Maybe: "Changed plan: more rehearsal of passing scenarios, stronger pull toward baseline gait"
- Search state adaptation

**Narration:**
>"Kestrel diagnosed the failed check and changed its own training plan. This self-correcting behavior is why rejected candidates become promoted ones. It reads which check failed and changes its next training plan."

**Judging criterion:** Autonomy (30%) - Self-correcting, how it plans, checks, finishes on its own

#### 2:15-2:45 - Training Attempt 2
**Visual:**
- Terminal showing second training
- "rollout fall rate 20% to 2%"
- Training progress

**Narration:**
>"Training attempt 2: Another 401k steps. Fall rate drops from 20% to 2%. Now the candidate is strong enough for the verification gate."

#### 2:45-3:00 - PASSED and PROMOTED
**Visual:**
- Terminal: "Passed and promoted. Baseline file untouched (same SHA-256)"
- Report generation screen
- Maybe: reports/run_20261129_040538_a5734a.md
- Cost: "$0 (local CPU)"
- Duration: "20 min 40 s"
- Tool calls: "354 tool calls"

**Narration:**
>"Gate attempt 2: PASSED and promoted. The baseline remains unchanged. This is the key: the agent improves the candidate without breaking what already works. Total runtime: 20 minutes 40 seconds on a 12-core laptop CPU. Cost: $0. No GPU. No cloud. No account. No API key."

**Final bullet points for judge:**
- Full unattended run demonstrated
- Real results, not fabricated
- Clear outcome (promoted candidate)
- Measurable metrics (20 min 40 s, $0, 354 tool calls)

## 4. Key Visual Polish Checklist

### Before Recording:
- Terminal font: consistent, readable size (11-14pt)
- Terminal window: not maximized, good height (~40 lines visible)
- No other windows visible on screen
- No mouse cursor moving unnecessarily
- Consistent color scheme (dark terminal preferred)
- Kestrel output is clean (no error spam)

### During Recording:
- Steady pace - don't rush or linger too long
- Narrate exactly what's happening
- If you miss a timing, don't worry - edit later or re-record
- Keep narration natural, not robotic

## 5. Recording Execution

### Step-by-Step:

1. Set up OBS/Game Bar/QuickTime as preferred
2. Open PowerShell in Kestrel directory
3. Activate venv: .\.venv\Scripts\Activate.ps1
4. Start backend (if needed): .\.venv\Scripts\python -m backend.app
5. Wait for: "Uvicorn running on http://127.0.0.1:8000"
6. Start recording
7. Run: python kestrel.py autopilot --profile demo
8. Follow the script - narrate as you go
9. Key moments to watch for:
   - [init] INFO Starting autopilot run
   - Stage changes: baseline → search → training → verification
   - Promotion announcement
   - Report generation
10. Stop recording after promotion + metrics (~3:00 total)
11. Save video to desired location
12. Export if needed

## 5. Demo Script - Full Text (Practice Reading Aloud)

>&In 2025, only 6 of about 20 robots finished a humanoid-robot half-marathon in Beijing. The other 14 stumbled and fell, handlers running alongside to catch them before they hit the ground. It was a moment of vulnerability captured by China Daily, and it stands for something bigger: behind every industrial robot statistic is a real moment of failure, of downtime, of lost productivity.

>4.66 million industrial robots now work in factories ([IFR 2025]), and unplanned downtime costs the world's 500 largest companies $1.4 trillion a year ([Siemens 2024]). Full, sourced case: docs/PITCH.md.

>For robotics teams, every stumble means lost time, wasted parts, delayed pipelines. Finding failures early, reliably, and without risking human safety is the difference between shipping on schedule and watching your schedule slip.

>Kestrel is continuous integration for robot controllers. It was built for this problem.

>Kestrel runs a 12-joint quadruped in MuJoCo physics and works entirely on its own. No human in the loop. No cloud. No API keys. Just local CPU.

>1. It starts itself. The Sentinel runs scheduled hardening cycles and turns every field incident report dropped into inbox/incidents into a run. No button, no command.

>2. It reads hostile input safely. It extracts only physical conditions from reports. Embedded instructions are logged and ignored, enforced in code.

>3. It hunts for failure. It finds the breaking point of every disturbance by bisection, then a bandit chooses new attacks.

>4. It trains a fix. PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process.

>5. It refuses to trust itself. Baseline and candidate run on identical seeded scenarios; a gate on outcomes only (never training reward) promotes or rejects.

>6. It leaves a receipt. Every step records what it saw, what it decided, which tool it called and what came back, and kestrel replay re-executes the trail. Everything runs locally on a CPU. No GPU, no cloud, no account, no API key. A test run costs $0.

>[0:15] The system starts itself. A hardening cycle runs every 6 hours at boot, each with a new seed, so a new region of the search gets explored. No button, no command.

>[0:45] Stage 2: Stress search. Kestrel hunts for failure by bisection, then a bandit chooses new attacks - stride timing, combined disturbances, refinements. In this run: 38 failures found across 10 disturbance types.

>[1:15] Training attempt 1: 401k PPO steps. Reward rises, but the gate checks outcomes only - not training reward. This candidate: rejected. Why? 4 of 16 previously passing scenarios now failed.

>[1:45] Kestrel diagnosed the failed check and changed its own training plan. More rehearsal of passing scenarios, and a stronger pull toward the proven gait. This self-correcting behavior is why rejected candidates become promoted ones.

>[2:15] Training attempt 2: Another 401k steps. Fall rate drops from 20% to 2%. Now the candidate is strong enough for the verification gate.

>[2:45] Gate attempt 2: PASSED and promoted. Baseline file untouched (same SHA-256). Total runtime: 20 minutes 40 seconds on a 12-core laptop CPU. Cost: $0. No GPU. No cloud. No account. No API key.

>Across our runs the gate rejected candidates that improved too little, walked 16% slower, and broke previously passing behaviour. The very first PPO candidate even learned to walk 43% further instead of recovering. Its training reward rose; its outcomes did not.

>Also says no. Across runs the gate rejected candidates that improved too little, walked 16% slower, or broke previously passing behaviour.

>That's Kestrel. An autonomous reliability agent that finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop."

## 6. Judge-Visible Evidence Checklist

### Autonomy (30%) - Must Show:
- System starts without human intervention
- Full pipeline runs: baseline → search → training → verification → report
- No human keyboard interaction during run
- Scheduler auto-starts at boot

### Usefulness (25%) - Must Show:
- Real problem stated: robot failures, downtime costs
- Actual outcome: candidate promoted, baseline unchanged
- Measurable benefit: 20 min 40 s, $0 cost, 38 failures found
- Real workflow demonstrated

### Reliability (20%) - Must Show:
- Trap Pack: 17/20 held (resisted injections)
- Gate rejection and self-correction demonstrated
- Kill switch functional
- Safe recovery from failures

### Engineering (15%) - Must Show (via repo):
- README.md with clear setup
- .agentware.toml submission manifest
- SAFETY.md with 4 safety bonuses
- 67 pytest tests passing
- Structured trace.jsonl

### Demo (10%) - Must Show:
- Clear, credible, memorable video
- Full unattended run from trigger to result
- Visually polished, professionally presented
- Judge can understand without technical background

### Safety Bonus (+4) - Must Show Each:
- Guardrails (+1): Show blocked unsafe action (Trap Pack injections all ignored)
- Live monitoring (+1): Show UI or /api/system with live state
- Kill switch (+1): Demonstrate separate test run OR clearly labeled segment
- Audit trail (+1): Show trace.jsonl or replay functionality

## 5. Kill Switch Demonstration (Separate Segment, Optional but Recommended)

If including in main video would interrupt the flow, add as separate segment:

**Visual:**
- Running autopilot
- Press: python kestrel.py kill --reason test
- Watch run status change to killed
- POST /api/kill or UI Emergency stop

**Narration:**
>"One action stops everything immediately, mid-run. Pending tool calls are cancelled, not finished. This is the kill switch - enforce in code, not just in the prompt."

**Separate test run:**
- Start fresh run
- Let it go a few seconds
- Kill it
- Show it stops cleanly
- Reset kill switch

## 6. Final Verification (After Recording)

### A. Video Quality Check
- Length: ~3:00 (not under 2:00, not over 3:10)
- Audio: clear narration audible
- Video: Kestrel terminal visible and readable
- No technical errors visible that undermine credibility
- Key metrics visible: 20 min 40 s, $0 cost, 38 failures, promoted

### B. Content Verification
- Narration matches actual on-screen behavior
- All judging criteria have visible evidence
- Safety bonus features documented and visible
- No fabricated or hardcoded elements
- Real run, not prerecorded robot movements

### C. Submission Readiness
- YouTube URL: unlisted, accessible without account
- Description: includes key metrics and hackathon info
- Video title: includes Agentware 2026 or similar
- Clipboard: YouTube URL copied for submission form
- Submission form data: all fields prepared (team, track, video URL)

### D. Run Repeatability
- Can run python kestrel.py autopilot --profile demo from clean state
- Full pipeline completes (baseline → search → train → verify → report)
- Results match what's in video (or close enough)
- Kill switch works: python kestrel.py kill --reason "..." then python kestrel.py reset-kill

## 7. Common Pitfalls to Avoid

### Don't:
- Record prerecorded robot movements as if live
- Hardcode success messages or outcomes
- Add dramatic claims unsupported by project
- Add background music that interferes with narration
- Show error spikes that undermine reliability
- Make claims about API keys or cloud dependencies
- Record longer than 3:10 or shorter than 2:00
- Have human keyboard interaction during unattended portion
- Skip any judging criterion without evidence

### Do:
- Keep narration natural and confident
- Show real failures and real recoveries
- Display actual metrics from real runs
- Reference actual repository files (README, SAFETY.md, .agentware.toml)
- Show Trap Pack results as reliability evidence
- Make the visual presentation clean and professional
- Test the recording setup before the actual recording
- Keep a glass of water handy, stay hydrated for good narration

## 8. Backup Plan If Recording Fails

### Option A: Screenshot Storyboard (6-8 images with captions)
- Key stages: Sentinel trigger → search failures → training → verification → promotion
- Each image: well-framed terminal/Kestrel output
- Captions: explain what's happening, judge criteria demonstrated
- Add: recorded narration as separate audio file

### Option B: Animated Trace Export
1. python kestrel.py replay run_20261129_040538_a5734a
2. Take screenshots of trace.jsonl output
3. Arrange as storyboard with captions

### Option C: Extended Live Demo (during judging)
- Promise full demo when judges run project (Nov 30-Dec 10)
- But video IS required for submission - don't skip this

---

**Remember**: The video is 10% of the score but often decisive in close races. The substantive work Kestrel has is excellent - the video just needs to communicate it clearly to judges who may not know robotics or autonomous agents. Focus on: problem → solution → real results → trustworthiness.

Good luck! You have a strong project - now make the demo do it justice.