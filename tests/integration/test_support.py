import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
report = runpy.run_path(str(ROOT / "spread/lib/report.py"))["report"]
VERIFY = ROOT / "spread/lib/verify_dbt.py"
verify_dbt = runpy.run_path(str(VERIFY))["verify_dbt"]


class ReleaseTagTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.recipe = Path(self.directory.name, "rockcraft.yaml")
        self.recipe.write_text('version: "1.2.3"\nbase: bare\nbuild-base: ubuntu@26.04\n')

    def run_tag_script(self, script, *args):
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-c", script, "test", *args],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def test_sbom_uses_release_or_configured_tag_not_override(self):
        script = '. .github/scripts/release_tags.sh; sbom_tag "$@"'
        cases = (
            ("workflow_dispatch", "", "configured-edge", "configured-edge"),
            ("release", "v1.2.3", "configured-edge", "1.2.3-26.04"),
            ("release", "v1.2.3-rc1", "configured-edge", "1.2.3-rc1-26.04_edge"),
        )
        for event, release, default, expected in cases:
            with self.subTest(event=event, release=release):
                result = self.run_tag_script(
                    script, str(self.recipe), event, release, default, "ignored-tag"
                )
                self.assertEqual(result, expected)

    def test_scan_targets_include_configured_and_released_tags(self):
        script = r'''
            . .github/scripts/release_tags.sh
            release_scan_tags() { printf '%s\n' "1.2.3-26.04"; }
            fetch_manifest() {
                local tag=${1##*:}
                printf '{"manifests":[{"platform":{"os":"linux","architecture":"amd64"},"digest":"%s"}]}' "$tag"
            }
            scan_targets "$1" example/repo dbt configured-edge ignored-tag
        '''
        targets = json.loads(self.run_tag_script(script, str(self.recipe)))
        self.assertEqual(
            [target["tag"] for target in targets],
            ["configured-edge", "edge", "latest", "1.2.3-26.04"],
        )


class ReportingTests(unittest.TestCase):
    def render(self, files):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "output"
            output.mkdir()
            for name, content in files.items():
                (output / name).write_text(content)
            summary = root / "summary.md"
            with patch.dict(os.environ, TEST_SUMMARY_PATH=str(summary)):
                with contextlib.redirect_stdout(io.StringIO()):
                    report("sample-task", output)
            return summary.read_text()

    def test_passing_output_is_visible_and_escaped(self):
        summary = self.render({"passed": "", "commands.log": "warning: <sample>&"})
        self.assertIn("sample-task - PASS", summary)
        self.assertIn("warning: &lt;sample&gt;&amp;", summary)

    def test_failure_retains_output_without_pass_marker(self):
        summary = self.render({"commands.log": "database connection failed"})
        self.assertIn("FAIL (or incomplete)", summary)
        self.assertIn("database connection failed", summary)

    def test_prepare_failure_without_logs_is_explicit(self):
        self.assertIn("No logs were produced", self.render({}))

    def test_large_debug_output_stays_bounded(self):
        summary = self.render(
            {f"debug-{i}.log": "<warning>" * 100_000 for i in range(40)}
        )
        self.assertLess(len(summary.encode()), 250_000)
        self.assertIn("truncated", summary)
        self.assertIn("Remaining diagnostic files omitted", summary)
        self.assertNotIn("[earlier output truncated]\nlt;", summary)
        self.assertNotIn("[earlier output truncated]\ngt;", summary)

    def test_quote_heavy_output_accounts_for_html_escaping_budget(self):
        summary = self.render(
            {f"debug-{i}.log": '"' * 100_000 for i in range(40)}
        )
        self.assertLess(len(summary.encode()), 145_000)
        self.assertIn("Remaining diagnostic files omitted", summary)
        self.assertNotIn("[earlier output truncated]\nquot;", summary)

    def test_unwritable_summary_does_not_silently_succeed(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, TEST_SUMMARY_PATH=directory):
                with self.assertRaises(IsADirectoryError):
                    report("sample-task", Path(directory))

    def test_logged_command_preserves_exit_code_through_tee(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "output").mkdir()
            result = subprocess.run(
                [
                    "bash",
                    "-euo",
                    "pipefail",
                    "-c",
                    '. "$1"; run_logged bash -c "echo broken; exit 7"',
                    "test",
                    str(ROOT / "spread/lib/logging.sh"),
                ],
                cwd=directory,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 7)
            self.assertIn("broken", Path(directory, "output/commands.log").read_text())


class ResultVerificationTests(unittest.TestCase):
    def verify(self, results):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory, "output/target")
            target.mkdir(parents=True)
            target.joinpath("manifest.json").write_text(
                json.dumps(
                    {
                        "metadata": {"adapter_type": "postgres"},
                        "nodes": {
                            "model.shop.example": {"resource_type": "model"},
                            "model.shop.ephemeral": {
                                "resource_type": "model",
                                "config": {"materialized": "ephemeral"},
                            },
                        },
                    }
                )
            )
            target.joinpath("run_results.json").write_text(
                json.dumps({"results": results})
            )
            return subprocess.run(
                ["python3", str(VERIFY), "postgres", "shop", "run", "model"],
                cwd=directory,
                capture_output=True,
                text=True,
            )

    def test_successful_expected_node_ignores_ephemeral_models(self):
        result = self.verify([{"unique_id": "model.shop.example", "status": "success"}])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_empty_skipped_failed_or_duplicate_results_are_rejected(self):
        for results in (
            [],
            [{"unique_id": "model.shop.example", "status": "skipped"}],
            [{"unique_id": "model.shop.example", "status": "error"}],
            [{"unique_id": "model.shop.example", "status": "success"}] * 2,
            [{"unique_id": "model.shop.unexpected", "status": "success"}],
        ):
            with self.subTest(results=results):
                self.assertNotEqual(self.verify(results).returncode, 0)

    def test_spark_docs_and_freshness_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory, "output/target")
            target.mkdir(parents=True)
            target.joinpath("manifest.json").write_text(
                json.dumps(
                    {
                        "metadata": {"adapter_type": "spark"},
                        "nodes": {
                            "model.spark_shop.customer_orders": {
                                "resource_type": "model"
                            },
                            "model.spark_shop.ephemeral": {
                                "resource_type": "model",
                                "config": {"materialized": "ephemeral"},
                            },
                            "seed.spark_shop.order_statuses": {
                                "resource_type": "seed"
                            },
                        },
                    }
                )
            )
            target.joinpath("catalog.json").write_text(
                json.dumps(
                    {
                        "nodes": {
                            "model.spark_shop.customer_orders": {
                                "columns": {
                                    "CUSTOMER_ID": {},
                                    "total_orders": {},
                                    "completed_orders": {},
                                    "lifetime_value": {},
                                }
                            },
                            "seed.spark_shop.order_statuses": {"columns": {}},
                        }
                    }
                )
            )
            target.joinpath("index.html").write_text("<html></html>")
            target.joinpath("sources.json").write_text(
                json.dumps(
                    {
                        "results": [
                            {
                                "unique_id": "source.spark_shop.raw.customers",
                                "status": "pass",
                                "max_loaded_at": "2024-02-20T16:45:00+00:00",
                            }
                        ]
                    }
                )
            )
            with contextlib.redirect_stdout(io.StringIO()):
                verify_dbt("spark", "spark_shop", "docs", [], target=target)
                verify_dbt("spark", "spark_shop", "freshness", [], target=target)

    def test_retry_verification_requires_only_previously_failed_test(self):
        rel_test = "test.shop.relationships_stg_orders_status__status__ref_order_statuses_.123"
        other_test = "test.shop.not_null_stg_orders_order_id.456"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory, "output/target")
            target.mkdir(parents=True)
            target.joinpath("manifest.json").write_text(
                json.dumps(
                    {
                        "metadata": {"adapter_type": "postgres"},
                        "nodes": {
                            rel_test: {"resource_type": "test"},
                            other_test: {"resource_type": "test"},
                        },
                    }
                )
            )
            target.joinpath("run_results.json").write_text(
                json.dumps({"results": [{"unique_id": rel_test, "status": "pass"}]})
            )
            with contextlib.redirect_stdout(io.StringIO()):
                verify_dbt("postgres", "shop", "retry", ["test"], target=target)

            # Re-running unrelated tests or failing the retry must be rejected.
            for bad_results in (
                [{"unique_id": rel_test, "status": "fail"}],
                [
                    {"unique_id": rel_test, "status": "pass"},
                    {"unique_id": other_test, "status": "pass"},
                ],
            ):
                target.joinpath("run_results.json").write_text(
                    json.dumps({"results": bad_results})
                )
                with self.assertRaises(AssertionError):
                    verify_dbt("postgres", "shop", "retry", ["test"], target=target)


if __name__ == "__main__":
    unittest.main()
