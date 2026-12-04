import json
from pathlib import Path
import sys


adapter = sys.argv[1]
manifest = json.loads(Path(f"output/{adapter}/target/manifest.json").read_text())
assert manifest["metadata"]["adapter_type"] == adapter
nodes = manifest["nodes"]
models = {key for key, value in nodes.items() if value["resource_type"] == "model"}
assert models == {"model.adapter_contract.base", "model.adapter_contract.derived"}
assert "model.adapter_contract.base" in nodes["model.adapter_contract.derived"][
    "depends_on"
]["nodes"]
tests = [node for node in nodes.values() if node["resource_type"] == "test"]
assert len(tests) == 3, f"Expected three data tests, got {len(tests)}"
assert any(macro["package_name"] == f"dbt_{adapter}" for macro in manifest["macros"].values())
print(f"{adapter}: offline parse verified (2 models, 3 tests, bundled adapter macros)")
