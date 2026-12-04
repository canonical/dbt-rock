"""Verify that `dbt deps` installed hub and git packages and dbt parsed their macros."""

import json
from pathlib import Path
import re


project = Path("output/project")
# The runner's Python may lack PyYAML, so check the small YAML files as text.
lock = (project / "package-lock.yml").read_text()
print(lock)
revisions = {}
hub_packages = {}
for entry in re.split(r"^\s*- ", lock, flags=re.M)[1:]:
    git = re.search(r"^\s*git: ['\"]?([^'\"\s]+)", entry, re.M)
    pkg = re.search(r"^\s*package: ['\"]?([^'\"\s]+)", entry, re.M)
    if git:
        revision = re.search(r"^\s*revision: ['\"]?([0-9a-f]{40})", entry, re.M)
        assert revision, entry
        revisions[git[1]] = revision[1]
    elif pkg:
        version = re.search(r"^\s*version: ['\"]?([^'\"\s]+)", entry, re.M)
        assert version, entry
        hub_packages[pkg[1]] = version[1]
    else:
        raise AssertionError(f"Unrecognized package-lock entry: {entry!r}")

expected_git = {"https://github.com/dbt-labs/dbt-utils.git", "git@gitserver:ssh_pkg.git"}
assert set(revisions) == expected_git, revisions
assert hub_packages == {"godatadriven/dbt_date": "0.10.1"}, hub_packages

for package in ("dbt_date", "dbt_utils", "ssh_pkg"):
    installed = (project / f"dbt_packages/{package}/dbt_project.yml").read_text()
    assert re.search(rf"^name: ['\"]?{package}['\"]?$", installed, re.M), installed

manifest = json.loads(Path("output/target/manifest.json").read_text())
macros = [m for m in manifest["macros"].values() if m["package_name"] == "dbt_utils"]
date_macros = [m for m in manifest["macros"].values() if m["package_name"] == "dbt_date"]
assert macros, "No dbt_utils macros were parsed"
assert date_macros, "No dbt_date macros were parsed"
nodes = manifest["nodes"]
model = nodes["model.deps_contract.keyed"]
assert "macro.dbt_utils.generate_surrogate_key" in model["depends_on"]["macros"]
assert "macro.dbt_date.date_part" in model["depends_on"]["macros"]
ssh_model = nodes["model.deps_contract.ssh_marker"]
assert ssh_model["depends_on"]["macros"] == ["macro.ssh_pkg.ssh_marker"], ssh_model
tests = [
    node
    for node in nodes.values()
    if node["resource_type"] == "test"
    and node.get("test_metadata", {}).get("namespace") == "dbt_utils"
]
assert [test["test_metadata"]["name"] for test in tests] == ["accepted_range"], tests
for url, revision in sorted(revisions.items()):
    print(f"{url} installed at {revision}")
for name, version in sorted(hub_packages.items()):
    print(f"{name} installed from dbt Hub at {version}")
print(
    f"{len(macros)} dbt_utils and {len(date_macros)} dbt_date macros parsed; "
    "ssh_pkg macro used by ssh_marker"
)
