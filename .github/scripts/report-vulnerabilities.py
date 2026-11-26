import json
import sys
from pathlib import Path


PEBBLE_TARGETS = frozenset({"bin/pebble", "usr/bin/pebble"})


def display(value):
    return json.dumps(value, ensure_ascii=True)


def is_pebble(target):
    return str(target or "").lstrip("/") in PEBBLE_TARGETS


def sarif_findings(sarif, path):
    runs = sarif.get("runs")
    if not isinstance(runs, list):
        raise ValueError(f"{path}: SARIF runs must be a list")
    findings = []
    has_results = False
    for run in runs:
        kev_keys = set()
        suppressed_keys = set()
        sarif_rows = []
        for item in run.get("results") or []:
            props = item.get("properties") or {}
            vuln = props.get("ociFactory/vulnerability")
            if not isinstance(vuln, dict):
                continue
            key = (vuln["VulnerabilityID"], vuln["PkgName"], vuln["Target"])
            kev = bool(props.get("ociFactory/knownExploited"))
            suppressions = item.get("suppressions") or []
            pebble_exempt = is_pebble(vuln["Target"]) or any(
                isinstance(s, dict)
                and "ociFactory/pebble" in (s.get("properties") or {})
                for s in suppressions
            )
            if pebble_exempt or (suppressions and not kev):
                suppressed_keys.add(key)
                continue
            if kev:
                kev_keys.add(key)
            sarif_rows.append(vuln)

        details = (run.get("properties") or {}).get("ociFactory/scannerDetails")
        if isinstance(details, dict) and "Results" in details:
            trivy_rows, trivy_has_results = trivy_findings(
                details.get("Results", []), path, kev_keys, suppressed_keys
            )
            has_results = has_results or trivy_has_results
            findings.extend(trivy_rows)
        elif sarif_rows:
            has_results = True
            for vuln in sarif_rows:
                key = (vuln["VulnerabilityID"], vuln["PkgName"], vuln["Target"])
                findings.append(
                    (
                        vuln["VulnerabilityID"],
                        vuln["Severity"],
                        vuln["PkgName"],
                        vuln.get("InstalledVersion"),
                        vuln.get("FixedVersion"),
                        vuln["Target"],
                        key in kev_keys,
                    )
                )
    return findings, has_results


def trivy_findings(results, path, kev_keys=frozenset(), suppressed_keys=frozenset()):
    if not isinstance(results, list):
        raise ValueError(f"{path}: scanner results must be a list")
    if not results:
        return [], False
    findings = []
    for result in results:
        target = result["Target"]
        for vulnerability in result.get("Vulnerabilities") or []:
            key = (
                vulnerability["VulnerabilityID"],
                vulnerability["PkgName"],
                target,
            )
            if key in suppressed_keys:
                continue
            findings.append(
                (
                    vulnerability["VulnerabilityID"],
                    vulnerability["Severity"],
                    vulnerability["PkgName"],
                    vulnerability.get("InstalledVersion"),
                    vulnerability.get("FixedVersion"),
                    target,
                    key in kev_keys or bool(vulnerability.get("KnownExploited")),
                )
            )
    return findings, True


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
        document = json.loads(path.read_text())
        payload = (
            document["scanner"]["result"]
            if "scanner" in document
            else document
        )
        if not isinstance(payload, dict):
            raise ValueError(f"{path}: scanner result must be an object")
        if "runs" in payload:
            findings, has_results = sarif_findings(payload, path)
        elif "Results" in payload:
            findings, has_results = trivy_findings(payload["Results"], path)
        else:
            raise ValueError(f"{path}: unsupported vulnerability report format")

        if not has_results:
            print("  Report contains no scan results.")
            continue
        for vuln_id, severity, pkg, installed, fixed, target, kev in findings:
            suffix = " kev=true" if kev else ""
            print(
                "  "
                f"ID={display(vuln_id)} "
                f"severity={display(severity)} "
                f"package={display(pkg)} "
                f"installed={display(installed)} "
                f"fixed={display(fixed)} "
                f"target={display(target)}"
                f"{suffix}"
            )
        print(f"  Findings: {len(findings)}")


if __name__ == "__main__":
    main(sys.argv[1])
