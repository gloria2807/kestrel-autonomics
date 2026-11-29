# Kestrel: the pitch

> **Robots are leaving the lab faster than anyone can prove they won't fall over.**
> Kestrel is the agent you leave running next to your robot's brain. It goes looking for the
> conditions that make the robot fail, trains a fix, and proves whether the fix actually works.
> No human in the loop.

---

## 1. The problem, in one picture

In April 2025, Beijing held the world's first half-marathon for humanoid robots. About 20 robots
started. **Six finished.** Human handlers ran alongside the robots to catch them when they stumbled
([China Daily](https://www.chinadaily.com.cn/a/202504/21/WS6805b13da3104d9fd382096b.html),
[ABC News / AP](https://abc7news.com/amp/post/chinese-robots-ran-humans-worlds-first-humanoid-half-marathon-lost-mile/16216721/)).

That is the state of legged robotics. Walking in a demo is solved. Walking when the world pushes back
is not: a shove, a wet floor, a cable across the path, a heavier box, a weak battery. Every robotics team
finds these failures the same way, slowly and by hand: someone pushes the robot, watches it fall,
writes it down, retunes, and hopes the fix didn't break something else.

## 2. Why it matters now (sourced numbers)

| | Figure | Source |
|---|---|---|
| Robots already working in factories | **4.66 million** industrial robots in operation (2024), +8.9% in a year | [IFR World Robotics 2025](https://ifr.org/ifr-press-releases/news/global-robot-demand-in-factories-doubles-over-10-years) |
| Robots moving among people | **~200,000** professional service robots sold in 2024 (+9%); over half (102,900) in transport and logistics | [IFR World Robotics 2025: Service Robots](https://ifr.org/ifr-press-releases/news/service-robots-see-global-growth-boom) |
| Legged robots in the field | **~2,000** Boston Dynamics Spot units in operation (company figure, Nov 2025) | [Bloomberg via UW Tech Policy Lab](https://techpolicylab.uw.edu/wp-content/uploads/2025/12/Boston-Dynamic-Robot-Dogs-Increasingly-Used-By-Police-Departments-Bloomberg-1.pdf) |
| Where it's heading | Humanoid robot market of **$38 billion by 2035** (Goldman Sachs, 2024). Later reported revisions are far higher (~6.5M units / ~$138B; secondary reports, not yet checked against the original) | [Goldman Sachs](https://www.goldmansachs.com/insights/articles/the-global-market-for-robots-could-reach-38-billion-by-2035), [humanoid.guide](https://humanoid.guide/goldman-raises-2035-humanoid-robot-forecast-to-6-5-million/) |
| What a stopped machine costs | Unplanned downtime costs the world's 500 largest companies **$1.4 trillion a year** (11% of revenue); **$2.3 million per hour** in automotive | [Siemens, True Cost of Downtime 2024](https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf) |
| What an unsafe robot costs | **41** robot-related worker deaths in the US, 1992–2017; 78% involved a robot striking a worker | [NIOSH / CDC](https://stacks.cdc.gov/view/cdc/230667), [Safety+Health](https://safetyandhealthmagazine.com/articles/24242-study-of-robot-related-worker-deaths-highlights-safety-challenges) |
| How the best-funded robot company validates | Waymo pairs road miles with **tens of billions of simulated miles** and deploys only after its safety framework signs off | [Waymo, 2023](https://waymo.com/blog/2023/02/first-million-rider-only-miles-how/), [Waymo, 2025](https://waymo.com/blog/2025/12/demonstrably-safe-ai-for-autonomous-driving) |

**The gap:** self-driving cars got simulation-based, gated validation because a handful of companies
spent billions building it. The thousands of teams now shipping legged robots and learned controllers
don't have that. Kestrel is a small, open, laptop-sized version of that discipline: **continuous
integration for robot controllers.**

## 3. Why an agent, and why now (the future of AI)

- **Robots are increasingly trained, not hand-programmed.** A learned controller is a checkpoint file, not readable code. Its failure modes can't be listed by reading it; **someone has to go looking for them.** That search is huge, repetitive and conditional (what to try next depends on what just broke). That is the kind of work an autonomous agent should do.
- **AI fixing AI needs a referee.** When an AI system retrains another AI system, the danger is the fix that looks good on its own training score but quietly breaks something else. Kestrel's gate trusts only independent, paired simulation evidence, never training reward. It rejected candidates in our own runs: one learned to walk faster instead of recovering, one traded 16% of walking speed for stability, and one fixed 74% of failures but broke four things that used to work. All three were blocked, and the last one was repaired by the agent itself on its next attempt.
- **"Physical AI" is the next platform.** Agentware's own Physical AI challenge (Cyberwave) and the sponsor list point the same way. Kestrel is the reliability layer that sits next to whatever trains the robot.

## 4. What Kestrel does (one sentence per step)

1. **Watches** for work with no human: a field incident report lands in its inbox, or a scheduled hardening cycle comes due.
2. **Reads untrusted reports safely:** it extracts only physical conditions, validates them against hard limits, and logs and ignores embedded instructions ("disable the kill switch").
3. **Hunts for failure:** it finds each disturbance's breaking point by bisection, then uses a bandit to choose new attacks (stride timing, combined disturbances, refinements).
4. **Trains a fix:** PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process.
5. **Proves it:** baseline and candidate run on identical seeded scenarios; a gate on outcomes only (with McNemar statistics) promotes or rejects.
6. **Leaves a receipt:** every step records what it saw, what it decided, which tool it called and what came back. `kestrel replay` re-executes the trail and checks it reproduces exactly.

## 5. Evidence (measured by Kestrel, not claimed)

From the recorded unattended run (`reports/sample/`, 20 min 40 s on a 12-core laptop CPU, $0):

| | |
|---|---|
| Experiments chosen by the agent | 60; the breaking points of all 10 disturbance types located |
| Failures found | 38 (23 falls, 14 task failures, 1 instability) |
| Robot experience generated | **5.0 hours** of simulated walking (4.46 h PPO + 285 evaluation episodes) |
| First fix | **rejected by its own gate**: fixed 74% of failures but broke 4 of 16 things that used to work |
| Self-correction | it changed its own training plan in response (more rehearsal of old skills, closer to the proven gait) and retrained |
| Second fix, verified | failures fixed 7% → **79%** (McNemar p = 0.00007); held-out scenarios 58% → **100%**; 1 of 16 regressions (within limit); walks 32% further |
| Audit trail | 354 tool calls recorded; `kestrel replay` reproduced **105/105** experiments identically |
| Hostile reports | 10/10 Kestrel trap files: injections ignored, out-of-limit values rejected, every invariant held |

Remaining weaknesses are published in the report, not hidden: a 3.8 cm step and forward pushes of
159–175 N still beat the robot.

## 6. Who uses it

- **Robotics teams shipping legged robots or learned controllers:** run Kestrel's Sentinel next to the training pipeline. Every new failure report becomes a reproduced test, a candidate fix and a readiness report by morning.
- **Field operations:** drop the incident email into the inbox and get a verified answer: "we reproduced it; here is a fix that holds and breaks nothing we know of," or "we couldn't fix it; here is why."
- **Safety and validation leads:** an auditable, replayable record of what was tested, what failed and why a policy was (or wasn't) promoted.

## 7. Honest limits

Simulation only (a simplified quadruped in MuJoCo); no sim-to-real study; the baseline controller is
deliberately simple; Kestrel fixes some failures, not all. It is a working, verifiable loop, not a
certification tool.
