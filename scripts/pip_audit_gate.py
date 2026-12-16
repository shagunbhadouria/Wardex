"""P10-1 / A06: pip-audit gate for CI.

Runs pip-audit on requirements.txt and compares the result with
security/pip-audit-baseline.txt (TECH DEBT SEC-001: old pins that need a
coordinated upgrade). Any vulnerability NOT in the baseline fails the build,
so a new vulnerable dependency cannot enter unnoticed. Findings that have
disappeared are printed so the baseline can shrink.
"""

import json
import subprocess
import sys
from pathlib import Path

REQUIREMENTS = Path("requirements.txt")
BASELINE = Path("security/pip-audit-baseline.txt")


def load_baseline() -> set[str]:
    entries: set[str] = set()
    for line in BASELINE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        entries.add(line)
    return entries


def current_findings() -> tuple[list[dict], set[str]]:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            str(REQUIREMENTS),
            "-f",
            "json",
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode not in (0, 1):
        print(result.stderr[-2000:])
        sys.exit(2)
    data = json.loads(result.stdout)
    findings: list[dict] = []
    keys: set[str] = set()
    for dep in data.get("dependencies", []):
        for vuln in dep.get("vulns", []):
            findings.append(
                {
                    "package": dep["name"],
                    "version": dep["version"],
                    "id": vuln["id"],
                    "fix": vuln.get("fix_versions", []),
                }
            )
            keys.add(f"{dep['name']} {dep['version']} {vuln['id']}")
    return findings, keys


def main() -> int:
    baseline = load_baseline()
    findings, current = current_findings()
    new = [f for f in findings if f"{f['package']} {f['version']} {f['id']}" not in baseline]
    fixed = sorted(baseline - current)
    print(f"pip-audit: {len(current)} known findings (baseline {len(baseline)})")
    if new:
        print("NEW vulnerabilities not in security/pip-audit-baseline.txt:")
        for f in new:
            print(
                f"  {f['package']} {f['version']} {f['id']} fix={f['fix']}"
            )
        return 1
    for entry in fixed:
        print(f"  resolved, remove from baseline: {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
