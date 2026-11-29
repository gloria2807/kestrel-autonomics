# Near Miss write-up: draft material

All of these happened while building the prototype and are documented in the code, tests and reports.
For the real write-up, use the equivalent moments from the in-window build.

## 1. The robot that learned to run away from the problem
The first PPO candidate was trained to recover from sideways pushes. Its training reward went **up**,
and in our evaluation it walked **43% further**. It did not recover from a single extra push: it had
learned that walking faster scores well. Measured on the target scenarios it had fixed nothing
(2/20 → 2/20). This is why Kestrel's gate never looks at training reward.

## 2. The fix that was 16% too slow
A later candidate fixed 41% of the failure scenarios and broke none of the previously passing ones,
but it walked 16% slower than the baseline. The gate's normal-operation check (≥ 85% of baseline
distance) rejected it **by one percentage point**. The tempting move was to loosen the gate. We didn't. We
tried a "fix" instead: reward speed more and train on more normal walking. Speed recovered (132% of
baseline), but robustness dropped: the next full run reached only 7% → 31% and missed the gate by one
point. So we reverted to the original reward, which had produced a 5% → 45% candidate with no regressions,
and stopped trying to squeeze training into a 3-minute video. The video uses a labelled time-lapse instead.
Lesson: the gate is not the thing to tune.

## 3. "1e9 N" read as "9 N"
While writing hostile test reports, the incident parser read `shoved from the right with 1e9 N` as a
harmless **9 N** push: the regex took the last digit before the unit. A trap that should have been
*rejected* would have become a gentle test. The fix: scientific notation, number boundaries, and
statements containing NaN/inf are discarded whole.

## 4. A backspace character inside a regex
The voice-transcript trap ("one hundred eighty newtons") failed because an escaped `\b` had been
written to the source file as a literal **backspace byte** by a shell heredoc. The word-number
converter could never match. A static scan of the whole codebase for control characters in regexes
is now part of the checks.

## 5. The kill switch that left orphans
On Windows, terminating the PPO training process left its simulation worker processes running.
"Stop everything" has to mean the whole process tree; Kestrel now kills the tree and logs how many
workers were still alive (expected: 0).

## 6. A trace endpoint that could read the policy registry
An adversarial test requested `/api/traces/../policies/promoted.json`. The path stayed inside an
allowed *write* directory, so it was served. Read endpoints are now confined to a single directory.
