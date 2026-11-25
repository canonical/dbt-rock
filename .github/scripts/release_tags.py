"""Compute and validate OCI release, SBOM, and threat-scan tags."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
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


def verify_tag_reachable(
    ref: str,
    sha: str,
    main_ref: str = "refs/remotes/origin/main",
    repo_dir: Path = Path("."),
) -> str:
    if not ref.startswith("refs/tags/v"):
        return sha
    commit = subprocess.check_output(
        ["git", "-C", str(repo_dir), "rev-parse", "--verify", f"{sha}^{{commit}}"],
        text=True,
    ).strip()
    subprocess.check_output(
        [
            "git",
            "-C",
            str(repo_dir),
            "rev-parse",
            "--verify",
            f"{main_ref}^{{commit}}",
        ],
        text=True,
    )
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_dir),
            "merge-base",
            "--is-ancestor",
            commit,
            main_ref,
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise ValueError(
            f"Release tag {ref!r} points to commit {commit}, "
            f"which is not reachable from {main_ref}."
        )
    return commit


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


MANIFEST_ACCEPT_TYPES = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


def _ghcr_bearer_token(
    repo: str, image: str, token: str, opener=urllib.request.urlopen
) -> str:
    token_url = f"https://ghcr.io/token?scope=repository:{repo}/{image}:pull"
    req = urllib.request.Request(token_url)
    if token:
        import base64

        creds = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        req.add_header("Authorization", f"Basic {creds}")
    with opener(req, timeout=20) as resp:
        return json.loads(resp.read().decode())["token"]


def _get_header(headers, name: str) -> str | None:
    if not headers:
        return None
    if hasattr(headers, "get"):
        val = headers.get(name) or headers.get(name.lower())
        if val is not None:
            return val
    target = name.lower()
    for key, val in getattr(headers, "items", lambda: [])():
        if str(key).lower() == target:
            return val
    return None


def ghcr_manifest_digest(
    repo: str, image: str, tag: str, token: str, opener=urllib.request.urlopen
) -> str | None:
    bearer = _ghcr_bearer_token(repo, image, token, opener=opener)
    manifest_url = f"https://ghcr.io/v2/{repo}/{image}/manifests/{tag}"
    mreq = urllib.request.Request(manifest_url, method="HEAD")
    mreq.add_header("Authorization", f"Bearer {bearer}")
    mreq.add_header("Accept", MANIFEST_ACCEPT_TYPES)
    try:
        with opener(mreq, timeout=20) as resp:
            if not (200 <= resp.status < 300):
                return None
            digest = _get_header(getattr(resp, "headers", None), "Docker-Content-Digest")
            return digest or f"tag:{tag}"
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            return None
        raise


def ghcr_manifest_targets(
    repo: str, image: str, tag: str, token: str, opener=urllib.request.urlopen
) -> list[tuple[str, str]]:
    bearer = _ghcr_bearer_token(repo, image, token, opener=opener)
    manifest_url = f"https://ghcr.io/v2/{repo}/{image}/manifests/{tag}"
    mreq = urllib.request.Request(manifest_url, method="GET")
    mreq.add_header("Authorization", f"Bearer {bearer}")
    mreq.add_header("Accept", MANIFEST_ACCEPT_TYPES)
    try:
        with opener(mreq, timeout=20) as resp:
            if not (200 <= resp.status < 300):
                return []
            raw = resp.read()
            digest = _get_header(getattr(resp, "headers", None), "Docker-Content-Digest")
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 404:
            return []
        raise

    payload = json.loads(raw.decode()) if raw else {}
    manifests = payload.get("manifests")
    if isinstance(manifests, list):
        targets: list[tuple[str, str]] = []
        for entry in manifests:
            platform = entry.get("platform") or {}
            arch = platform.get("architecture")
            entry_digest = entry.get("digest")
            if (
                platform.get("os") == "linux"
                and arch
                and arch != "unknown"
                and entry_digest
            ):
                targets.append((str(arch), str(entry_digest)))
        return targets

    if not digest:
        digest = f"sha256:{hashlib.sha256(raw).hexdigest()}"
    arch = "default"
    config_digest = (payload.get("config") or {}).get("digest")
    if config_digest:
        creq = urllib.request.Request(
            f"https://ghcr.io/v2/{repo}/{image}/blobs/{config_digest}",
            method="GET",
        )
        creq.add_header("Authorization", f"Bearer {bearer}")
        try:
            with opener(creq, timeout=20) as cresp:
                if 200 <= cresp.status < 300:
                    config_data = json.loads(cresp.read().decode())
                    if config_data.get("architecture"):
                        arch = str(config_data["architecture"])
        except urllib.error.HTTPError as exc:
            exc.close()
    return [(arch, digest)]


def parse_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        match = re.match(r'\s*<([^>]+)>\s*(?:;\s*(.+))?$', part.strip())
        if not match:
            continue
        url, params = match.groups()
        if not params:
            continue
        for param in params.split(";"):
            rel_match = re.match(r'^rel\s*=\s*"?([^"]+)"?$', param.strip(), re.I)
            if rel_match and "next" in rel_match.group(1).split():
                return url
    return None


def fetch_release_tags(
    repo: str, base: str, token: str, opener=urllib.request.urlopen
) -> list[str]:
    url: str | None = f"https://api.github.com/repos/{repo}/releases?per_page=100"
    tags: list[str] = []
    seen_urls: set[str] = set()
    while url and url not in seen_urls:
        seen_urls.add(url)
        req = urllib.request.Request(url)
        req.add_header("Accept", "application/vnd.github+json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with opener(req, timeout=20) as resp:
                releases = json.loads(resp.read().decode())
                next_url = parse_next_link(
                    _get_header(getattr(resp, "headers", None), "Link")
                )
        except urllib.error.HTTPError as exc:
            code = exc.code
            exc.close()
            if code in (403, 404):
                return tags
            raise
        for rel in releases:
            if rel.get("draft"):
                continue
            tag_name = str(rel.get("tag_name") or "")
            if not tag_name.startswith("v"):
                continue
            ver = tag_name.removeprefix("v")
            tags.append(f"{ver}-{base}_edge" if is_prerelease(ver) else f"{ver}-{base}")
        url = next_url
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


def resolve_scan_targets(
    recipe_path: Path,
    repo: str,
    image: str,
    default_tag: str,
    override_tag: str,
    token: str,
    opener=urllib.request.urlopen,
) -> list[dict[str, str]]:
    if override_tag:
        candidates = [override_tag]
    else:
        _, base = read_recipe_version_and_base(recipe_path)
        candidates = [default_tag, "edge", "latest"]
        candidates.extend(fetch_release_tags(repo, base, token, opener=opener))
        candidates = list(dict.fromkeys(t for t in candidates if t))

    selected: list[dict[str, str]] = []
    seen_digests: set[str] = set()
    for tag in candidates:
        for arch, digest in ghcr_manifest_targets(
            repo, image, tag, token, opener=opener
        ):
            if digest in seen_digests:
                continue
            seen_digests.add(digest)
            selected.append({"tag": tag, "architecture": arch, "digest": digest})
    return selected


def wait_for_manifest(
    repo: str,
    image: str,
    tag: str,
    token: str,
    *,
    timeout_seconds: float = 3600,
    interval_seconds: float = 30,
    opener=urllib.request.urlopen,
    monotonic=time.monotonic,
    sleep=time.sleep,
) -> str:
    deadline = monotonic() + timeout_seconds
    while True:
        digest = ghcr_manifest_digest(repo, image, tag, token, opener=opener)
        if digest is not None:
            return digest
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError(
                f"Timed out waiting for ghcr.io/{repo}/{image}:{tag} manifest."
            )
        sleep(min(interval_seconds, remaining))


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

    p_targets = sub.add_parser("scan-targets")
    p_targets.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_targets.add_argument("--repo", required=True)
    p_targets.add_argument("--image", required=True)
    p_targets.add_argument("--default-tag", required=True)
    p_targets.add_argument("--override-tag", default="")

    p_verify = sub.add_parser("verify-tag-reachable")
    p_verify.add_argument("--ref", required=True)
    p_verify.add_argument("--sha", required=True)
    p_verify.add_argument("--main-ref", default="refs/remotes/origin/main")
    p_verify.add_argument("--repo-dir", type=Path, default=Path("."))

    p_wait = sub.add_parser("wait-for-manifest")
    p_wait.add_argument("--repo", required=True)
    p_wait.add_argument("--image", required=True)
    p_wait.add_argument("--tag", required=True)
    p_wait.add_argument("--timeout-seconds", type=float, default=3600)
    p_wait.add_argument("--interval-seconds", type=float, default=30)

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
    elif args.cmd == "scan-targets":
        token = os.environ.get("GITHUB_TOKEN", "")
        targets = resolve_scan_targets(
            args.recipe,
            args.repo,
            args.image,
            args.default_tag,
            args.override_tag,
            token,
        )
        print(json.dumps(targets))
    elif args.cmd == "verify-tag-reachable":
        print(
            verify_tag_reachable(
                args.ref,
                args.sha,
                main_ref=args.main_ref,
                repo_dir=args.repo_dir,
            )
        )
    elif args.cmd == "wait-for-manifest":
        token = os.environ.get("GITHUB_TOKEN", "")
        print(
            wait_for_manifest(
                args.repo,
                args.image,
                args.tag,
                token,
                timeout_seconds=args.timeout_seconds,
                interval_seconds=args.interval_seconds,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
