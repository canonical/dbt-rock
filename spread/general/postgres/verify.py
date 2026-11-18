"""Verify dbt artifacts, not just the CLI exit status."""

import json
from pathlib import Path
import shutil
import sys


stage, *resource_types = sys.argv[1:]
target = Path("output/target")
manifest = json.loads((target / "manifest.json").read_text())
assert manifest["metadata"]["adapter_type"] == "postgres"
nodes = manifest["nodes"]

if stage == "docs":
    catalog = json.loads((target / "catalog.json").read_text())
    expected = {
        key for key, node in nodes.items() if node["resource_type"] in {"seed", "model"}
    }
    assert set(catalog["nodes"]) == expected, "Catalog is missing relations"
    columns = catalog["nodes"]["model.shop.customer_orders"]["columns"]
    assert {"customer_id", "total_orders", "completed_orders", "lifetime_value"} <= set(
        columns
    )
    assert (target / "index.html").stat().st_size > 0
    print(f"Docs verified: {len(expected)} relations and customer_orders columns")
else:
    results = json.loads((target / "run_results.json").read_text())["results"]
    actual = {result["unique_id"] for result in results}
    expected = {
        key for key, node in nodes.items() if node["resource_type"] in resource_types
    }
    if stage == "negative-data":
        expected = {
            key
            for key, node in nodes.items()
            if node["resource_type"] == "test"
            and "model.shop.stg_orders" in node["depends_on"]["nodes"]
        }
        failed = [result for result in results if result["status"] == "fail"]
        assert len(failed) == 1, results
        assert "relationships_stg_orders_status" in failed[0]["unique_id"], failed
        assert failed[0]["failures"] == 1, failed
        allowed = {"pass", "fail"}
    else:
        allowed = {"success", "pass"}
    assert expected, f"No expected nodes for {stage}"
    assert actual == expected, f"Unexpected execution set: {actual ^ expected}"
    assert len(results) == len(actual), "Duplicate execution results"
    assert all(result["status"] in allowed for result in results), results
    for result in results:
        print(f'{stage}: {result["unique_id"]}: {result["status"]}')
    # Later commands overwrite run_results.json; retain each verified result.
    shutil.copyfile(target / "run_results.json", f"output/run_results-{stage}.json")
