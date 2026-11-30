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

## Kestrel evaluation results

The recorded evaluation is documented in:

```text
tests/trap-pack/RESULTS.md
```

That document contains the recorded outcome for each input and the expected outcome.

A passing result means the observed outcome matches the expected outcome. A case with a different outcome is not be counted as a pass.

## Custom Kestrel traps

Kestrel also has a separate custom test suite:

```text
trap_pack/kestrel_traps/
```

Its results are recorded in:

```text
trap_pack/kestrel_traps/RESULTS.md
```

These custom tests are separate from the official Agentware Trap Pack. 

## License and attribution

Refer to the official pack documentation for the applicable terms.
