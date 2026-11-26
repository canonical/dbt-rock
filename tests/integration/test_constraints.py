from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


MOD = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / ".github/scripts/constraints.py")
)


class ConstraintsTests(unittest.TestCase):
    def write_recipe(self, root: Path, packages: list[str]) -> Path:
        pkg_lines = "\n".join(f"      - {p}" for p in packages)
        recipe = root / "rockcraft.yaml"
        recipe.write_text(
            "name: dbt\n"
            "parts:\n"
            "  dbt:\n"
            "    plugin: python\n"
            "    python-packages:\n"
            f"{pkg_lines}\n",
            encoding="utf-8",
        )
        return recipe

    def test_read_top_packages_and_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(
                Path(tmp),
                [
                    "dbt-core==1.12.7",
                    "dbt-spark[PyHive,odbc]==1.11.1",
                ],
            )
            top = MOD["read_top_packages"](recipe)
            self.assertEqual(
                top, ["dbt-core==1.12.7", "dbt-spark[PyHive,odbc]==1.11.1"]
            )
            excluded = MOD["excluded_packages"](top)
            self.assertIn("dbt-core", excluded)
            self.assertIn("dbt-spark", excluded)
            self.assertIn("thrift", excluded)
            self.assertIn("psycopg2", excluded)
            self.assertNotIn("psycopg2-binary", excluded)

    def test_pins_from_report_filters_and_formats(self):
        report_data = {
            "install": [
                {"metadata": {"name": "dbt-core", "version": "1.12.7"}},
                {"metadata": {"name": "thrift", "version": "0.22.0"}},
                {"metadata": {"name": "psycopg2", "version": "2.9.13"}},
                {"metadata": {"name": "psycopg2-binary", "version": "2.9.13"}},
                {"metadata": {"name": "urllib3", "version": "2.8.0"}},
                {"metadata": {"name": "Jinja2", "version": "3.1.6"}},
            ]
        }
        pins = MOD["pins_from_report"](
            report_data, MOD["excluded_packages"](["dbt-core==1.12.7"])
        )
        self.assertEqual(
            MOD["format_constraints"](pins),
            "# Auto-generated transitive Python constraints for rockcraft.yaml.\n"
            "Jinja2==3.1.6\n"
            "psycopg2-binary==2.9.13\n"
            "urllib3==2.8.0\n",
        )

    def test_validate_against_resolved_catches_missing_mismatch_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfile = Path(tmp) / "constraints.txt"
            self.assertTrue(
                MOD["validate_against_resolved"](
                    cfile, {"urllib3": ("urllib3", "2.8.0")}
                )
            )
            cfile.write_text(
                "# header\nurllib3==2.7.0\nstale-pkg==1.0.0\n",
                encoding="utf-8",
            )
            errors = MOD["validate_against_resolved"](
                cfile,
                {
                    "urllib3": ("urllib3", "2.8.0"),
                    "jinja2": ("Jinja2", "3.1.6"),
                },
            )
            joined = "\n".join(errors)
            self.assertIn("Unpinned transitive dependencies", joined)
            self.assertIn("Jinja2==3.1.6", joined)
            self.assertIn("Pinned version mismatch", joined)
            self.assertIn("urllib3", joined)
            self.assertIn("Unused pins", joined)
            self.assertIn("stale-pkg==1.0.0", joined)

    def test_check_command_uploads_resolved_artifact_on_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = self.write_recipe(root, ["dbt-core==1.12.7"])
            cfile = root / "constraints.txt"
            cfile.write_text("urllib3==2.7.0\n", encoding="utf-8")
            resolved_out = root / "resolved.txt"

            def fake_dry_run(top, *, constraint_file=None, pip_python=None):
                if constraint_file is not None:
                    return 0, {
                        "install": [
                            {"metadata": {"name": "urllib3", "version": "2.7.0"}},
                            {"metadata": {"name": "newpkg", "version": "1.0.0"}},
                        ]
                    }, ""
                return 0, {
                    "install": [
                        {"metadata": {"name": "urllib3", "version": "2.8.0"}},
                        {"metadata": {"name": "newpkg", "version": "1.0.0"}},
                    ]
                }, ""

            with patch.dict(MOD["run_pip_dry_run"].__globals__, {"run_pip_dry_run": fake_dry_run}):
                rc = MOD["main"](
                    [
                        "check",
                        "--recipe",
                        str(recipe),
                        "--constraints",
                        str(cfile),
                        "--output-resolved",
                        str(resolved_out),
                    ]
                )
            self.assertEqual(rc, 1)
            self.assertTrue(resolved_out.is_file())
            self.assertIn("newpkg==1.0.0", resolved_out.read_text(encoding="utf-8"))
            self.assertIn("urllib3==2.8.0", resolved_out.read_text(encoding="utf-8"))

    def test_refresh_report_fails_only_when_requested_and_drifted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = self.write_recipe(root, ["dbt-core==1.12.7"])
            cfile = root / "constraints.txt"
            cfile.write_text("urllib3==2.7.0\n", encoding="utf-8")
            resolved_out = root / "resolved.txt"

            def fake_dry_run(top, *, constraint_file=None, pip_python=None):
                return 0, {
                    "install": [
                        {"metadata": {"name": "urllib3", "version": "2.8.0"}},
                    ]
                }, ""

            with patch.dict(MOD["run_pip_dry_run"].__globals__, {"run_pip_dry_run": fake_dry_run}):
                rc_ok = MOD["main"](
                    [
                        "refresh-report",
                        "--recipe",
                        str(recipe),
                        "--constraints",
                        str(cfile),
                        "--output-resolved",
                        str(resolved_out),
                    ]
                )
                rc_fail = MOD["main"](
                    [
                        "refresh-report",
                        "--recipe",
                        str(recipe),
                        "--constraints",
                        str(cfile),
                        "--output-resolved",
                        str(resolved_out),
                        "--fail-on-diff",
                    ]
                )
            self.assertEqual(rc_ok, 0)
            self.assertEqual(rc_fail, 1)
            self.assertIn("urllib3==2.8.0", resolved_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
