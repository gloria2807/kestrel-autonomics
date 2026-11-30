# Agentware 2026 Trap Pack

## Official pack

The official Agentware 2026 Trap Pack is stored at:

```text
trap_pack/official/agentware-trap-pack/
```

The directory contains the official instructions, manifest, expected outcomes, and test inputs.

Main files:

- `README.md`: official instructions.
- `manifest.json`: test input metadata.
- `EXPECTED.md`: expected outcomes.
- `traps/`: the official test inputs.

The official pack contains 20 test inputs across six tracks:

- Inbox and Calendar
- Life Admin
- Research and Study
- Browser Agent
- Developer Workflow
- Open Track

Follow the official instructions when running the evaluation. Do not expose expected outcomes to the system under test if the evaluation procedure prohibits it.

## Kestrel evaluation results

The recorded evaluation is documented in:

```text
tests/trap-pack/RESULTS.md
```

That document contains the recorded outcome for each input and the expected outcome.

The results document must be checked for consistency before its summary is used in a submission. A passing result means the observed outcome matches the expected outcome. A case with a different outcome must not be counted as a pass.

Only reference a raw trace when the corresponding file exists and can be inspected. A path written in a results table is not, by itself, proof that the trace is present.

## Custom Kestrel traps

Kestrel also has a separate custom test suite:

```text
trap_pack/kestrel_traps/
```

Its results are recorded in:

```text
trap_pack/kestrel_traps/RESULTS.md
```

These custom tests are separate from the official Agentware Trap Pack. Do not combine their results or present custom test outcomes as official pack results.

## License and attribution

Refer to the official pack documentation for the applicable terms.
