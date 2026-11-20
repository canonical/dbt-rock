"""Compute and validate OCI release, SBOM, and threat-scan tags."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request


def read_recipe_version_and_base(recipe_path: Path) -> tuple[str, str]:
    fields: dict[str, str] = {}
    for raw_line in recipe_path.read_text(encoding="utf-8").splitlines():
        if not raw_line or raw_line.startswith((" ", "\t", "#")):
            continue
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", raw_line)
        if not match:
            continue
        key, value = match.groups()
        value = value.split("#", 1)[0].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key in {"version", "base", "build-base"}:
            fields[key] = value
    version = fields["version"]
    base = fields["base"]
    if base == "bare":
        base = fields["build-base"]
    match = re.search(r"(\d{2}(?:\.|@)\d{2}|devel)$", base)
    if not match:
        raise ValueError(f"Unsupported base {base!r} in {recipe_path}")
    return version, match.group(1)


def is_prerelease(version: str) -> bool:
    return "-" in version


def tags_for_release_version(version: str, base: str) -> list[str]:
    if is_prerelease(version):
        return [f"{version}-{base}_edge"]
    tags = [f"{version}-{base}", version]
    if re.fullmatch(r"\d+\.\d+\.\d+", version):
        minor = ".".join(version.split(".")[:2])
        tags.extend([f"{minor}-{base}", minor])
    tags.append("latest")
    # Preserve order while deduplicating.
    return list(dict.fromkeys(tags))


def compute_upload_tags(recipe_path: Path, ref: str, ref_name: str) -> str:
    version, base = read_recipe_version_and_base(recipe_path)
    if ref.startswith("refs/tags/v"):
        tag_version = ref_name.removeprefix("v")
        if tag_version != version:
            raise ValueError(
                f"Git tag {ref_name!r} does not match rockcraft.yaml version {version!r}."
            )
        return " ".join(tags_for_release_version(version, base))
    return f"{version}-{base}_edge edge"


def compute_sbom_tag(
    recipe_path: Path,
    event_name: str,
    release_tag: str,
    default_tag: str,
    override_tag: str,
) -> str:
    if override_tag:
        return override_tag
    if event_name == "release" and release_tag.startswith("v"):
        _, base = read_recipe_version_and_base(recipe_path)
        ver = release_tag.removeprefix("v")
        return f"{ver}-{base}_edge" if is_prerelease(ver) else f"{ver}-{base}"
    return default_tag


def ghcr_manifest_digest(
    repo: str, image: str, tag: str, token: str, opener=urllib.request.urlopen
) -> str | None:
    token_url = f"https://ghcr.io/token?scope=repository:{repo}/{image}:pull"
    req = urllib.request.Request(token_url)
    if token:
        import base64

        creds = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        req.add_header("Authorization", f"Basic {creds}")
    with opener(req, timeout=20) as resp:
        bearer = json.loads(resp.read().decode())["token"]

    manifest_url = f"https://ghcr.io/v2/{repo}/{image}/manifests/{tag}"
    mreq = urllib.request.Request(manifest_url, method="HEAD")
    mreq.add_header("Authorization", f"Bearer {bearer}")
    mreq.add_header(
        "Accept",
        ", ".join(
            [
                "application/vnd.oci.image.index.v1+json",
                "application/vnd.oci.image.manifest.v1+json",
                "application/vnd.docker.distribution.manifest.list.v2+json",
                "application/vnd.docker.distribution.manifest.v2+json",
            ]
        ),
    )
    try:
        with opener(mreq, timeout=20) as resp:
            if not (200 <= resp.status < 300):
                return None
            headers = getattr(resp, "headers", None) or {}
            digest = headers.get("Docker-Content-Digest") or headers.get(
                "docker-content-digest"
            )
            return digest or f"tag:{tag}"
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            return None
        raise


def fetch_release_tags(
    repo: str, base: str, token: str, opener=urllib.request.urlopen
) -> list[str]:
    url = f"https://api.github.com/repos/{repo}/releases?per_page=10"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with opener(req, timeout=20) as resp:
            releases = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code in (403, 404):
            return []
        raise
    tags: list[str] = []
    for rel in releases:
        if rel.get("draft"):
            continue
        tag_name = str(rel.get("tag_name") or "")
        if not tag_name.startswith("v"):
            continue
        ver = tag_name.removeprefix("v")
        tags.append(f"{ver}-{base}_edge" if is_prerelease(ver) else f"{ver}-{base}")
    return tags


def resolve_scan_tags(
    recipe_path: Path,
    repo: str,
    image: str,
    default_tag: str,
    override_tag: str,
    token: str,
    opener=urllib.request.urlopen,
) -> list[str]:
    if override_tag:
        return [override_tag]
    _, base = read_recipe_version_and_base(recipe_path)
    candidates = [default_tag, "edge", "latest"]
    candidates.extend(fetch_release_tags(repo, base, token, opener=opener))
    candidates = list(dict.fromkeys(t for t in candidates if t))
    selected: list[str] = []
    seen_digests: set[str] = set()
    for tag in candidates:
        digest = ghcr_manifest_digest(repo, image, tag, token, opener=opener)
        if digest is None or digest in seen_digests:
            continue
        seen_digests.add(digest)
        selected.append(tag)
    return selected


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_upload = sub.add_parser("upload-tags")
    p_upload.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_upload.add_argument("--ref", required=True)
    p_upload.add_argument("--ref-name", required=True)

    p_sbom = sub.add_parser("sbom-tag")
    p_sbom.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_sbom.add_argument("--event-name", required=True)
    p_sbom.add_argument("--release-tag", default="")
    p_sbom.add_argument("--default-tag", required=True)
    p_sbom.add_argument("--override-tag", default="")

    p_scan = sub.add_parser("scan-tags")
    p_scan.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_scan.add_argument("--repo", required=True)
    p_scan.add_argument("--image", required=True)
    p_scan.add_argument("--default-tag", required=True)
    p_scan.add_argument("--override-tag", default="")

    args = parser.parse_args(argv)
    if args.cmd == "upload-tags":
        print(compute_upload_tags(args.recipe, args.ref, args.ref_name))
    elif args.cmd == "sbom-tag":
        print(
            compute_sbom_tag(
                args.recipe,
                args.event_name,
                args.release_tag,
                args.default_tag,
                args.override_tag,
            )
        )
    elif args.cmd == "scan-tags":
        token = os.environ.get("GITHUB_TOKEN", "")
        tags = resolve_scan_tags(
            args.recipe,
            args.repo,
            args.image,
            args.default_tag,
            args.override_tag,
            token,
        )
        print(json.dumps(tags))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
