"""Verify dbt artifacts (manifest, run_results, catalog, sources) for an adapter."""

import json
from pathlib import Path
import shutil
import sys


def is_ephemeral_model(node: dict) -> bool:
    return (
        node["resource_type"] == "model"
        and node.get("config", {}).get("materialized") == "ephemeral"
    )


def verify_dbt(
    adapter: str,
    project: str,
    stage: str,
    resource_types: list[str],
    target: Path = Path("output/target"),
) -> None:
    manifest = json.loads((target / "manifest.json").read_text())
    assert manifest["metadata"]["adapter_type"] == adapter, manifest["metadata"]
    nodes = manifest["nodes"]

    if stage == "docs":
        catalog = json.loads((target / "catalog.json").read_text())
        expected = {
            key
            for key, node in nodes.items()
            if node["resource_type"] in {"seed", "snapshot"}
            or (node["resource_type"] == "model" and not is_ephemeral_model(node))
        }
        assert set(catalog["nodes"]) == expected, (
            f"Catalog mismatch: {set(catalog['nodes']) ^ expected}"
        )
        columns = {
            name.lower()
            for name in catalog["nodes"][f"model.{project}.customer_orders"]["columns"]
        }
        assert {
            "customer_id",
            "total_orders",
            "completed_orders",
            "lifetime_value",
        } <= columns, columns
        assert (target / "index.html").stat().st_size > 0
        print(f"Docs verified: {len(expected)} relations and customer_orders columns")
    elif stage == "freshness":
        sources = json.loads((target / "sources.json").read_text())["results"]
        assert len(sources) == 1, sources
        assert sources[0]["unique_id"] == f"source.{project}.raw.customers", sources
        assert sources[0]["status"] == "pass", sources
        assert sources[0]["max_loaded_at"].startswith("2024-02-20"), sources
        print(
            f'Freshness verified: {sources[0]["unique_id"]} '
            f'({sources[0]["max_loaded_at"]})'
        )
    else:
        results = json.loads((target / "run_results.json").read_text())["results"]
        actual = {result["unique_id"] for result in results}
        expected = {
            key
            for key, node in nodes.items()
            if node["resource_type"] in resource_types
            and not is_ephemeral_model(node)
        }
        if stage == "negative-data":
            expected = {
                key
                for key, node in nodes.items()
                if node["resource_type"] == "test"
                and f"model.{project}.stg_orders" in node["depends_on"]["nodes"]
            }
            failed = [result for result in results if result["status"] == "fail"]
            assert len(failed) == 1, results
            assert "relationships_stg_orders_status" in failed[0]["unique_id"], failed
            assert failed[0]["failures"] == 1, failed
            allowed = {"pass", "fail"}
        elif stage == "retry":
            expected = {
                key
                for key, node in nodes.items()
                if node["resource_type"] == "test"
                and "relationships_stg_orders_status" in key
            }
            allowed = {"pass"}
        else:
            allowed = {"success", "pass"}
        assert expected, f"No expected nodes for {stage}"
        assert actual == expected, f"Unexpected execution set: {actual ^ expected}"
        assert len(results) == len(actual), "Duplicate execution results"
        assert all(result["status"] in allowed for result in results), results
        for result in results:
            print(f'{stage}: {result["unique_id"]}: {result["status"]}')
        # Later commands overwrite run_results.json; retain each verified result.
        shutil.copyfile(
            target / "run_results.json", target.parent / f"run_results-{stage}.json"
        )


if __name__ == "__main__":
    verify_dbt(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:])
