import json
import sys
from pathlib import Path


def display(value):
    return json.dumps(value, ensure_ascii=True)


def main(directory):
    reports = sorted(Path(directory).rglob("*.vulnerability-report.json"))
    if not reports:
        print(
            "::warning::No vulnerability report was uploaded. "
            "Check the original test job for the failure."
        )
        return

    for path in reports:
        print(f"Report: {display(str(path))}")
        report = json.loads(path.read_text())
        results = report["scanner"]["result"].get("Results", [])
        if not isinstance(results, list):
            raise ValueError(f"{path}: scanner results must be a list")
        if not results:
            print("  Report contains no scan results.")
            continue
        count = 0
        for result in results:
            for vulnerability in result.get("Vulnerabilities") or []:
                count += 1
                print(
                    "  "
                    f"ID={display(vulnerability['VulnerabilityID'])} "
                    f"severity={display(vulnerability['Severity'])} "
                    f"package={display(vulnerability['PkgName'])} "
                    f"installed={display(vulnerability.get('InstalledVersion'))} "
                    f"fixed={display(vulnerability.get('FixedVersion'))} "
                    f"target={display(result['Target'])}"
                )
        print(f"  Findings: {count}")


if __name__ == "__main__":
    main(sys.argv[1])
