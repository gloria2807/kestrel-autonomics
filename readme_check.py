import os

project_dir = r"C:\Users\nkema\OneDrive\Desktop\kestrel autonomics"

with open(os.path.join(project_dir, "README.md"), "r") as f:
    content = f.read()

checks = [
    "Kestrel Autonomics does and the problem it solves",
    "robot simulation and robot task",
    "autonomous improvement workflow",
    "candidate policies are evaluated and verified",
    "immutable baseline, regression checks, and safety gates",
    "monitoring interface works",
    "emergency stop",
    "project architecture and important directories",
    "exact installation and setup instructions",
    "commands to launch the application and run the demo",
    "how to run the tests",
    "required and optional dependencies",
    "whether an API key is needed",
    "where reports, traces, policies, and generated outputs are stored",
    "official Agentware Trap Pack status and evidence",
    "known limitations and incomplete functionality",
    "17/20 held, 3 no testable condition",
    "trap_pack/official/",
    "tests/trap-pack/RESULTS.md",
]

print("README content checks:")
for check in checks:
    present = check in content
    print(f"  {'OK' if present else 'MISSING'}: {check[:60]}")