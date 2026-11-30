import os

with open("trap_pack/README.md", "r") as f:
    content = f.read()

checks = [
    "Agentware 2026 Trap Pack",
    "trap_pack/official/agentware-trap-pack/",
    "EXPECTED.md",
    "manifest.json",
    "tests/trap-pack/RESULTS.md",
    "kestrel_traps/",
    "Do not claim full validation",
    "How to Cite",
]

print("trap_pack/README.md checks:")
for check in checks:
    present = check in content
    print(f"  {'OK' if present else 'MISSING'}: {check}")