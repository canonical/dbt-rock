import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
import urllib.error


MOD = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / ".github/scripts/release_tags.py")
)


class FakeResponse:
    def __init__(self, payload: bytes, status: int = 200, headers=None):
        self._buf = io.BytesIO(payload)
        self.status = status
        self.headers = headers or {}

    def read(self):
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ReleaseTagTests(unittest.TestCase):
    def write_recipe(self, root: Path, version: str, base: str = "ubuntu@26.04") -> Path:
        recipe = root / "rockcraft.yaml"
        recipe.write_text(
            f'name: dbt\nversion: "{version}"\nbase: bare\nbuild-base: {base}\n',
            encoding="utf-8",
        )
        return recipe

    def test_main_branch_uploads_edge_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0-dev3")
            self.assertEqual(
                MOD["compute_upload_tags"](recipe, "refs/heads/main", "main"),
                "1.0-dev3-26.04_edge edge",
            )

    def test_prerelease_tag_must_match_and_uploads_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0-dev3")
            self.assertEqual(
                MOD["compute_upload_tags"](recipe, "refs/tags/v1.0-dev3", "v1.0-dev3"),
                "1.0-dev3-26.04_edge",
            )
            with self.assertRaises(ValueError):
                MOD["compute_upload_tags"](recipe, "refs/tags/v1.0.0", "v1.0.0")

    def test_stable_semver_tag_promotes_release_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0.2")
            self.assertEqual(
                MOD["compute_upload_tags"](recipe, "refs/tags/v1.0.2", "v1.0.2"),
                "1.0.2-26.04 1.0.2 1.0-26.04 1.0 latest",
            )

    def test_sbom_tag_matches_release_or_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0.2")
            self.assertEqual(
                MOD["compute_sbom_tag"](
                    recipe, "release", "v1.0.2", "1.0.2-26.04_edge", ""
                ),
                "1.0.2-26.04",
            )
            self.assertEqual(
                MOD["compute_sbom_tag"](
                    recipe, "release", "v1.0-dev3", "1.0-dev3-26.04_edge", ""
                ),
                "1.0-dev3-26.04_edge",
            )
            self.assertEqual(
                MOD["compute_sbom_tag"](
                    recipe, "workflow_dispatch", "", "1.0.2-26.04_edge", "latest"
                ),
                "latest",
            )

    def test_resolve_scan_tags_filters_missing_manifests_and_dedups_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0-dev3")
            existing = {
                "edge": "sha256:edge1",
                "latest": "sha256:rel1",
                "1.0.0-26.04": "sha256:rel1",
            }

            def fake_open(req, timeout=20):
                url = req.full_url
                if "ghcr.io/token" in url:
                    return FakeResponse(json.dumps({"token": "tok"}).encode())
                if "api.github.com" in url:
                    return FakeResponse(
                        json.dumps(
                            [
                                {"tag_name": "v1.0.0", "draft": False},
                                {"tag_name": "v1.0-draft", "draft": True},
                            ]
                        ).encode()
                    )
                tag = url.rsplit("/", 1)[-1]
                if tag in existing:
                    return FakeResponse(
                        b"",
                        status=200,
                        headers={"Docker-Content-Digest": existing[tag]},
                    )
                raise urllib.error.HTTPError(
                    url, 404, "Not Found", {}, io.BytesIO(b"")
                )

            tags = MOD["resolve_scan_tags"](
                recipe,
                "canonical/dbt-rock",
                "dbt",
                "1.0-dev3-26.04_edge",
                "",
                "secret",
                opener=fake_open,
            )
            self.assertEqual(tags, ["edge", "latest"])


if __name__ == "__main__":
    unittest.main()
