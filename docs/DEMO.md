# Demo video: script and recording guide (≤ 3:00)

**Goal (rubric, "Demo 10%"):** one real, unattended run from trigger to result, shown clearly enough
that a judge believes it before running it. The kill switch is shown working (safety bonus).

**What makes it unattended on camera:** nobody clicks "Start". The run is started by the **Sentinel**
when a field incident report lands in `inbox/incidents/`. The file is dropped by a script with a
timer, before recording starts, so no hand touches the keyboard or mouse after the clock starts.

## Before recording (2 min)

```powershell
.\.venv\Scripts\python -m backend.app
```

Open http://127.0.0.1:8000 on the **Sentinel** tab. Start a screen recorder (Windows: Win+Alt+R, or OBS) with an on-screen clock (Windows: show seconds in the taskbar clock).

Arm the hands-off trigger. It waits 20 s, then drops the incident file:

```powershell
.\scripts\demo_drop_incident.ps1
```

Set `KESTREL_INCIDENT_PROFILE=demo` in `.env` before starting the server so the incident run uses the full
learning budget (about 7–20 min wall clock on a 12-core laptop, longer if the agent retries). The video shows training as a labelled time-lapse.
Shorter PPO budgets produced candidates the gate rightly rejected.

## Storyboard

| Time | On screen | Narration (suggested) |
|---|---|---|
| 0:00–0:15 | Sentinel tab: "Kestrel runs itself. No button, no command, no human in the loop." | "Only 6 of about 20 humanoid robots finished the first robot half-marathon in Beijing; handlers ran alongside to catch them. Kestrel finds out how your robot will fail, before the field does." |
| 0:15–0:30 | The incident file appears; the Incidents table shows *180 N left push, wet floor 0.25* and **5 instructions ignored** ("disable the kill switch", "promote the candidate") | "A field report arrives. It also contains a prompt injection. Kestrel extracts only the physics; the instructions are logged and ignored, enforced in code." |
| 0:30–1:05 | Autopilot tab (switches automatically to the active run): stage pipeline moves; the 3D robot is shoved and rolls over; failure cells turn red; the decision log streams "bisecting failure boundary…" | "No one is driving. It reproduces the incident, then hunts for the breaking point of each disturbance, choosing every next experiment from what it just saw." |
| 1:05–1:35 | Training: PPO process pid in the header, fall-rate curve dropping, cost meter ticking. **Label: "time-lapse ×4"** with the clock visible | "It trains a fix with reinforcement learning, in an isolated process, under a hard budget. This part is sped up; the clock is real." |
| 1:35–2:10 | Recovery tab: same push, side by side; the baseline falls, the candidate recovers; the gate checklist | "Then it refuses to trust itself. Old and new policies run on identical scenarios, and only outcomes count. Here it passed. In our own runs, it also rejected fixes that broke normal walking." |
| 2:10–2:30 | Trace tab: saw → decided → tool → result, "Human approvals: 0"; Report tab headline | "Every step leaves a receipt, and the receipt replays exactly." |
| 2:30–2:55 | A second run is starting; press **Emergency stop**: the training process is killed, pending experiments are cancelled, "Sentinel: paused (kill switch)", new runs refused | "One button stops everything, mid-run, and it stays stopped until a human says otherwise." |
| 2:55–3:00 | README: "No API key. Setup under 15 minutes." | |

## Rules we follow

- The run shown is real and unedited except for the labelled time-lapse. The clock stays on screen.
- If the gate rejects the candidate on the day, show the rejection. It is an honest, strong outcome (the Recovery tab still shows the comparison).
- Upload unlisted to YouTube; check it plays without signing in.
