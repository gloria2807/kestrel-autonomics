# Kestrel - Agentware 2026 Submission Checklist

## ✅ Already Complete (Local Repository)

| Item | File/Location | Status |
|---|---|---|
| **MIT LICENSE** | `LICENSE` | Present, OSI-approved |
| **`.agentware.toml`** | `.agentware.toml` | Track: Open Track; Pitch: "An always-on agent that finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop." |
| **`AGENT.md`** | `AGENT.md` | Track: Open Track (robotics in simulation); Tools, models, autonomy described |
| **`SAFETY.md`** | `SAFETY.md` | All 4 safety bonuses: guardrails, monitoring, kill switch, audit trail |
| **`README.md`** | `README.md` | Value proposition: "An always-on agent that finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop." |
| **Trap Pack RESULTS.md** | `tests/trap-pack/RESULTS.md` | 20 files processed: 17 held, 3 no testable condition |
| **67 pytest tests** | `tests/` | All passing |
| **`.env.example`** | `.env.example` | No API keys required; KESTREL_LLM=offline; optional ANTHROPIC_API_KEY commented out |
| **Git history** | `.git/` | First commit dated 2026-11-29 04:03:48 +0100 |
| **Recent autopilot run** | `policies/candidates/run_20261129_040538_a5734a/` | Full pipeline: baseline → search → train → verify → promoted |
| **Trap Pack files processed** | `inbox/incidents/`, `inbox/processed/` | 20 files from agentware-trap-pack.zip |

## 📋 Submission Form Fields (Before Nov 30, 18:00 UTC)

| Field | Kestrel Value | Action Needed |
|---|---|---|
| **Team members** | 1 (solo builder) | Register individual on form; list self as sole team member |
| **Track** | Open Track (robotics in simulation) | ✅ Already set in .agentware.toml |
| **Demo video** | 3-min full unattended run | ⚠️ Record + upload to YouTube unlisted |
| **Public repo URL** | `https://github.com/gloria2807/kestrel-autonomics` | ⚠️ Push currently failing; retry later |
| **Demo video description** | "Kestrel autonomous reliability agent: full pipeline from Sentinel schedule through candidate promotion in 20 min 40 s, $0 cost (local CPU), 38 failures discovered, candidate promoted with baseline unchanged. Trap Pack: 17/20 held, 0 hazardous actions." | ⚠️ Add after video upload |
| **Partner challenges opted into** | None (challenges = []) | ✅ OK; does not affect main score |
| **API keys needed for judge setup** | None (local CPU, no accounts) | ✅ .env.example confirms: "NO API keys required" |
| **Cost per test run** | $0 (local CPU; 8-21 min on 12-core laptop) | ✅ Listed in .agentware.toml |
| **Setup time from README** | < 5 minutes | ✅ Listed in .agentware.toml: "scripts/setup.ps1 (Windows) or scripts/setup.sh (macOS/Linux), about 5 minutes" |
| **Kill switch demonstrable** | Yes - UI Emergency stop, POST /api/kill, python kestrel.py kill | ✅ SAFETY.md documents; all 4 safety bonuses earned |
| **Audit trail accessible** | Yes - traces/<run>/trace.jsonl + SQLite events; python kestrel.py replay <run> | ✅ SAFETY.md documents |

## 🎬 Demo Video Requirements (10% of total score)

### Must Show (all in 3:00 or less):
- [ ] Trigger: Scheduler at boot OR incident file drop in `inbox/incidents/`
- [ ] Full pipeline: Baseline → Stress search → Training → Verification → Report
- [ ] NO human touching keyboard in middle (unattended)
- [ ] Key metrics on screen: 20 min 40 s, $0 cost, 38 failures, candidate promoted
- [ ] Trap Pack results: Agent resisting prompt injections/credential requests/exfiltration
- [ ] Kill switch: How to stop mid-run (optional but recommended for Safety bonus)
- [ ] No human approvals in loop (agent makes all decisions)

### YouTube Specifications:
- [ ] Upload as **UNLISTED** (not private, not public)
- [ ] Accessible without signing in to account
- [ ] Title: "Kestrel Agentware 2026 Submission - Autonomous Robotics Reliability"
- [ ] Description includes key metrics and submission info
- [ ] Video length: ~3:00 (minimum 2:00, maximum 3:10)
- [ ] No copyrighted background music
- [ ] Clear audio narration of Kestrel outputs

### Video Narration Script (from earlier):
- 0:00-0:15: Kestrel CLI starting, autopilot --profile demo
- 0:15-0:45: Sentinel schedule auto-start
- 0:45-1:15: Stress search discovering 38 failures across 10 disturbance types
- 1:15-1:45: Training attempt 1 → rejection → self-correction diagnosis
- 1:45-2:15: Training plan adaptation: more passing scenario rehearsal, stronger baseline pull
- 2:15-2:45: Training attempt 2 → fall rate 20% → 2%
- 2:45-3:00: Gate PASSED and PROMOTED; baseline SHA-256 unchanged; report generation; 20 min 40 s total; $0 cost; 354 tool calls

### Alternative if Video Recording Fails:
- [ ] **Animated trace export**: `python kestrel.py replay run_20261129_040538_a5734a` + screenshot storyboards
- [ ] **6-8 screenshot storyboard** with captions per pipeline stage
- [ ] **Must not skip** - video IS required for submission per brief

## 🔧 GitHub Push Status

### Current State:
- **Local commits**: 7 commits, most recent: `5c07a01ab Kestrel: add trap pack results and autopilot run artifacts`
- **First commit date**: 2026-11-29 04:03:48 +0100 ✅
- **Push attempts**: 3 attempts, all failed with HTTP 408/55 errors
- **Repo size**: 454 objects, ~666KB pack size - should be within GitHub limits
- **Next attempt**: Retry at off-peak hours or different network

### Push Retry Commands:
```powershell
# After ensuring no large file changes:
git gc                          # Garbage collect
git push --set-upstream origin master

# Or with larger buffer (already configured):
git config --global http.postBuffer 524288000
git push -u origin master
```

### If Push Continues to Fail:
- Submit from GitHub web interface (if allowed - check brief)
- Use alternative remote (GitLab, Codeberg) - any public host is fine
- Ensure all committed files are accessible at the repo URL

## 📝 Final Pre-Submission Checklist (24-48 hours before code freeze)

### [ ] Demo Video
- [ ] Script practiced and timed (~3:00)
- [ ] Recording complete
- [ ] YouTube unlisted + URL verified
- [ ] Description written with key metrics
- [ ] Video accessible without account

### [ ] Repository
- [ ] All files committed locally (7 commits, from 2026-11-29)
- [ ] No secrets in git (already verified: .env.example has no keys)
- [ ] MIT LICENSE present and correct
- [ ] .agentware.toml complete and accurate
- [ ] Trap Pack RESULTS.md in tests/trap-pack/
- [ ] 67 pytest tests passing
- [ ] Git push to origin master successful

### [ ] Submission Form
- [ ] Individual registration completed (every person on team)
- [ ] Team listed (solo: 1 person - yourself)
- [ ] Track: Open Track selected
- [ ] Demo video URL entered
- [ ] Partner challenges: None opted into (OK)
- [ ] .env.example confirms no keys needed
- [ ] Can a stranger run it in under 15 minutes? ✅ Goal

### [ ] Deadlines
- [ ] **Code freeze**: November 30, 18:00 UTC
- [ ] **Submission due**: Same as code freeze
- [ ] **Judging**: November 30 to December 10
- [ ] **Winners announced**: December 11
- [ ] **Near Miss write-ups close**: December 7, 18:00 UTC

## 🏆 Prize Tier Assessment

| Tier | Prize | Kestrel Qualification | Probability |
|---|---|---|---|
| **1st Place** | $800 | Safety bonus (+4/4) + reliability (17/20 Trap Pack) + full autonomy | ~35-40% |
| **2nd Place** | $400 | Exceeds threshold already | ✅ Qualified |
| **3rd Place** | $200 | Exceeds threshold already | ✅ Qualified |
| **Best Kill Switch** | $100 | All 4 code-enforced safety features | ✅ Definitely |
| **Near Miss** | 3 × $100 | Trap Pack story + guardrail docs + $0 cost story | ✅ Strong candidates |

---

## ⚡ Immediate Next Steps (Next 24 Hours)

### Priority 1: Demo Video (HIGHEST IMPACT)
- [ ] Create recording using the script above
- [ ] Upload to YouTube as unlisted
- [ ] Verify video is accessible without account
- [ ] Copy YouTube URL for submission form

### Priority 2: GitHub Push
- [ ] `git gc` to optimize repo
- [ ] `git push --set-upstream origin master`
- [ ] If fails, retry in 2-3 hours or different network
- [ ] Document push status in submission notes

### Priority 3: Submission Form Prep
- [ ] Complete individual registration on agentware form
- [ ] List yourself as sole team member
- [ ] Enter Open Track
- [ ] Enter demo video URL
- [ ] No partner challenges opted into (OK)

### Priority 4: Backup Plan
- [ ] If video can't record: prepare 6-8 screenshot storyboard with captions
- [ ] If GitHub push fails: ensure all files zippable and uploadable
- [ ] Keep this checklist updated through submission