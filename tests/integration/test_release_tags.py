import io
import json
from pathlib import Path
import runpy
import subprocess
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

    def test_fetch_release_tags_follows_pagination_links(self):
        pages = {
            "https://api.github.com/repos/canonical/dbt-rock/releases?per_page=100": (
                [{"tag_name": "v1.0.2", "draft": False}],
                {
                    "Link": (
                        '<https://api.github.com/repos/canonical/dbt-rock/releases?per_page=100&page=2>; rel="next", '
                        '<https://api.github.com/repos/canonical/dbt-rock/releases?per_page=100&page=2>; rel="last"'
                    )
                },
            ),
            "https://api.github.com/repos/canonical/dbt-rock/releases?per_page=100&page=2": (
                [
                    {"tag_name": "v1.0.1", "draft": False},
                    {"tag_name": "v1.0-dev1", "draft": False},
                ],
                {},
            ),
        }

        def fake_open(req, timeout=20):
            payload, headers = pages[req.full_url]
            return FakeResponse(json.dumps(payload).encode(), headers=headers)

        tags = MOD["fetch_release_tags"](
            "canonical/dbt-rock", "26.04", "secret", opener=fake_open
        )
        self.assertEqual(tags, ["1.0.2-26.04", "1.0.1-26.04", "1.0-dev1-26.04_edge"])

    def test_resolve_scan_targets_expands_multiarch_and_dedups_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            recipe = self.write_recipe(Path(tmp), "1.0-dev3")
            manifests = {
                "edge": {
                    "manifests": [
                        {
                            "digest": "sha256:amd64-edge",
                            "platform": {"os": "linux", "architecture": "amd64"},
                        },
                        {
                            "digest": "sha256:arm64-edge",
                            "platform": {"os": "linux", "architecture": "arm64"},
                        },
                        {
                            "digest": "sha256:att",
                            "platform": {"os": "unknown", "architecture": "unknown"},
                        },
                    ]
                },
                "latest": {
                    "manifests": [
                        {
                            "digest": "sha256:amd64-rel",
                            "platform": {"os": "linux", "architecture": "amd64"},
                        },
                        {
                            "digest": "sha256:arm64-rel",
                            "platform": {"os": "linux", "architecture": "arm64"},
                        },
                    ]
                },
                "1.0.0-26.04": {
                    "manifests": [
                        {
                            "digest": "sha256:amd64-rel",
                            "platform": {"os": "linux", "architecture": "amd64"},
                        },
                        {
                            "digest": "sha256:arm64-rel",
                            "platform": {"os": "linux", "architecture": "arm64"},
                        },
                    ]
                },
            }

            def fake_open(req, timeout=20):
                url = req.full_url
                if "ghcr.io/token" in url:
                    return FakeResponse(json.dumps({"token": "tok"}).encode())
                if "api.github.com" in url:
                    return FakeResponse(
                        json.dumps([{"tag_name": "v1.0.0", "draft": False}]).encode()
                    )
                tag = url.rsplit("/", 1)[-1]
                if tag in manifests:
                    return FakeResponse(
                        json.dumps(manifests[tag]).encode(),
                        headers={"Docker-Content-Digest": f"sha256:idx-{tag}"},
                    )
                raise urllib.error.HTTPError(
                    url, 404, "Not Found", {}, io.BytesIO(b"")
                )

            targets = MOD["resolve_scan_targets"](
                recipe,
                "canonical/dbt-rock",
                "dbt",
                "1.0-dev3-26.04_edge",
                "",
                "secret",
                opener=fake_open,
            )
            self.assertEqual(
                targets,
                [
                    {"tag": "edge", "architecture": "amd64", "digest": "sha256:amd64-edge"},
                    {"tag": "edge", "architecture": "arm64", "digest": "sha256:arm64-edge"},
                    {"tag": "latest", "architecture": "amd64", "digest": "sha256:amd64-rel"},
                    {"tag": "latest", "architecture": "arm64", "digest": "sha256:arm64-rel"},
                ],
            )

    def test_verify_tag_reachable_rejects_unmerged_commits_and_accepts_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            git = lambda *args: subprocess.check_output(
                ["git", "-C", str(repo), *args], text=True
            ).strip()
            git("init", "-b", "main")
            git("config", "user.name", "Tester")
            git("config", "user.email", "tester@example.invalid")
            (repo / "README.md").write_text("v1\n", encoding="utf-8")
            git("add", "README.md")
            git("commit", "-m", "init")
            c1 = git("rev-parse", "HEAD")

            git("checkout", "-b", "feature")
            (repo / "README.md").write_text("feature\n", encoding="utf-8")
            git("commit", "-am", "unmerged")
            unmerged = git("rev-parse", "HEAD")

            git("checkout", "main")
            (repo / "README.md").write_text("v2\n", encoding="utf-8")
            git("commit", "-am", "main2")
            git("update-ref", "refs/remotes/origin/main", "HEAD")

            self.assertEqual(
                MOD["verify_tag_reachable"](
                    "refs/tags/v1.0.0", c1, repo_dir=repo
                ),
                c1,
            )
            with self.assertRaises(ValueError):
                MOD["verify_tag_reachable"](
                    "refs/tags/v1.0.1", unmerged, repo_dir=repo
                )

    def test_wait_for_manifest_retries_and_times_out(self):
        calls = {"count": 0}
        now = {"t": 0.0}

        def fake_open(req, timeout=20):
            if "ghcr.io/token" in req.full_url:
                return FakeResponse(json.dumps({"token": "tok"}).encode())
            calls["count"] += 1
            if calls["count"] < 3:
                raise urllib.error.HTTPError(
                    req.full_url, 404, "Not Found", {}, io.BytesIO(b"")
                )
            return FakeResponse(
                b"", headers={"Docker-Content-Digest": "sha256:ready"}
            )

        digest = MOD["wait_for_manifest"](
            "canonical/dbt-rock",
            "dbt",
            "1.0.0-26.04",
            "secret",
            timeout_seconds=100,
            interval_seconds=10,
            opener=fake_open,
            monotonic=lambda: now["t"],
            sleep=lambda s: now.__setitem__("t", now["t"] + s),
        )
        self.assertEqual(digest, "sha256:ready")
        self.assertEqual(calls["count"], 3)

        now["t"] = 0.0

        def always_404(req, timeout=20):
            if "ghcr.io/token" in req.full_url:
                return FakeResponse(json.dumps({"token": "tok"}).encode())
            raise urllib.error.HTTPError(
                req.full_url, 404, "Not Found", {}, io.BytesIO(b"")
            )

        with self.assertRaises(TimeoutError):
            MOD["wait_for_manifest"](
                "canonical/dbt-rock",
                "dbt",
                "1.0.0-26.04",
                "secret",
                timeout_seconds=25,
                interval_seconds=10,
                opener=always_404,
                monotonic=lambda: now["t"],
                sleep=lambda s: now.__setitem__("t", now["t"] + s),
            )


if __name__ == "__main__":
    unittest.main()
