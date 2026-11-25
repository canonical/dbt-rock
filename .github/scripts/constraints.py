"""Resolve, validate, and diff transitive Python constraints for rockcraft.yaml."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


BASE_EXCLUDED = frozenset(
    {
        "pip",
        "psycopg2",
        "psycopg2-binary",
        "setuptools",
        "thrift",
        "wheel",
    }
)
HEADER = "# Auto-generated transitive Python constraints for rockcraft.yaml."


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    head = requirement.split(";", 1)[0].strip()
    match = re.match(r"^([A-Za-z0-9_.-]+)", head)
    if not match:
        raise ValueError(f"Cannot parse package name from requirement {requirement!r}")
    return normalize_name(match.group(1))


def read_top_packages(recipe_path: Path) -> list[str]:
    packages: list[str] = []
    in_dbt = False
    in_pkgs = False
    for raw_line in recipe_path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^  [A-Za-z0-9_-]+:\s*$", raw_line):
            in_dbt = raw_line.strip() == "dbt:"
            in_pkgs = False
            continue
        if in_dbt and re.match(r"^    python-packages:\s*$", raw_line):
            in_pkgs = True
            continue
        if in_pkgs:
            match = re.match(r"^      -\s+(.+?)\s*$", raw_line)
            if match:
                pkg = match.group(1).strip()
                if (
                    len(pkg) >= 2
                    and pkg[0] == pkg[-1]
                    and pkg[0] in {"'", '"'}
                ):
                    pkg = pkg[1:-1]
                packages.append(pkg)
            elif raw_line.strip() and not raw_line.lstrip().startswith("#"):
                in_pkgs = False
    if not packages:
        raise ValueError(f"No parts.dbt.python-packages found in {recipe_path}")
    return packages


def excluded_packages(top_packages: list[str]) -> set[str]:
    return set(BASE_EXCLUDED) | {requirement_name(req) for req in top_packages}


def parse_constraints_text(text: str) -> dict[str, tuple[str, str]]:
    pins: dict[str, tuple[str, str]] = {}
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        if "==" not in line or any(op in line for op in ("<", ">", "~=", "!=")):
            raise ValueError(
                f"Line {lineno} in constraints file must use an exact '==' pin: {raw_line!r}"
            )
        name, version = [part.strip() for part in line.split("==", 1)]
        if not name or not version:
            raise ValueError(f"Invalid constraint on line {lineno}: {raw_line!r}")
        norm = normalize_name(name)
        if norm in pins and pins[norm][1] != version:
            raise ValueError(
                f"Conflicting pins for {name!r} in constraints file: "
                f"{pins[norm][1]} vs {version}"
            )
        pins[norm] = (name, version)
    return pins


def pins_from_report(
    report_data: dict, excluded: set[str]
) -> dict[str, tuple[str, str]]:
    pins: dict[str, tuple[str, str]] = {}
    for item in report_data.get("install") or []:
        meta = item.get("metadata") or {}
        name = str(meta.get("name") or "").strip()
        version = str(meta.get("version") or "").strip()
        if not name or not version:
            continue
        norm = normalize_name(name)
        if norm in excluded:
            continue
        pins[norm] = (name, version)
    return pins


def format_constraints(pins: dict[str, tuple[str, str]]) -> str:
    lines = [HEADER]
    for _, (name, version) in sorted(
        pins.items(), key=lambda kv: kv[1][0].lower()
    ):
        lines.append(f"{name}=={version}")
    return "\n".join(lines) + "\n"


def run_pip_dry_run(
    top_packages: list[str],
    *,
    constraint_file: Path | None = None,
    pip_python: str = sys.executable,
) -> tuple[int, dict | None, str]:
    with tempfile.TemporaryDirectory() as tmp:
        report_path = Path(tmp) / "pip-report.json"
        cmd = [
            pip_python,
            "-m",
            "pip",
            "install",
            "--dry-run",
            "--ignore-installed",
            "--report",
            str(report_path),
            *top_packages,
        ]
        env = os.environ.copy()
        if constraint_file is not None:
            env["PIP_CONSTRAINT"] = str(constraint_file)
        else:
            env.pop("PIP_CONSTRAINT", None)
        proc = subprocess.run(
            cmd, capture_output=True, text=True, env=env
        )
        if proc.returncode != 0:
            return proc.returncode, None, proc.stderr or proc.stdout
        report_data = json.loads(report_path.read_text(encoding="utf-8"))
        return 0, report_data, proc.stderr or proc.stdout


def compare_pins(
    current: dict[str, tuple[str, str]],
    target: dict[str, tuple[str, str]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str, str]], list[tuple[str, str]]]:
    added: list[tuple[str, str]] = []
    updated: list[tuple[str, str, str]] = []
    removed: list[tuple[str, str]] = []

    for norm in sorted(set(current) | set(target)):
        in_cur = norm in current
        in_tgt = norm in target
        if not in_cur and in_tgt:
            name, ver = target[norm]
            added.append((name, ver))
        elif in_cur and not in_tgt:
            name, ver = current[norm]
            removed.append((name, ver))
        else:
            cur_name, cur_ver = current[norm]
            tgt_name, tgt_ver = target[norm]
            if cur_ver != tgt_ver:
                updated.append((tgt_name, cur_ver, tgt_ver))
    return added, updated, removed


def render_markdown_diff(
    added: list[tuple[str, str]],
    updated: list[tuple[str, str, str]],
    removed: list[tuple[str, str]],
    *,
    title: str,
) -> str:
    lines = [f"### {title}\n"]
    if not (added or updated or removed):
        lines.append("`constraints.txt` is up to date.\n")
        return "\n".join(lines)

    lines.append("| Change | Package | Current | Resolved |")
    lines.append("| --- | --- | --- | --- |")
    for name, ver in added:
        lines.append(f"| Added | `{name}` | — | `{ver}` |")
    for name, old_ver, new_ver in updated:
        lines.append(f"| Updated | `{name}` | `{old_ver}` | `{new_ver}` |")
    for name, ver in removed:
        lines.append(f"| Removed | `{name}` | `{ver}` | — |")
    lines.append("")
    return "\n".join(lines)


def write_step_summary(markdown: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with Path(summary_path).open("a", encoding="utf-8") as stream:
            stream.write(markdown + "\n")


def validate_against_resolved(
    constraints_path: Path, resolved_pins: dict[str, tuple[str, str]]
) -> list[str]:
    errors: list[str] = []
    if not constraints_path.is_file() or constraints_path.stat().st_size == 0:
        return [f"{constraints_path} is missing or empty."]
    current_pins = parse_constraints_text(constraints_path.read_text(encoding="utf-8"))
    added, updated, removed = compare_pins(current_pins, resolved_pins)
    if added:
        names = ", ".join(f"{n}=={v}" for n, v in added)
        errors.append(f"Unpinned transitive dependencies not in {constraints_path}: {names}")
    if updated:
        diffs = ", ".join(f"{n} (pinned {o}, resolved {r})" for n, o, r in updated)
        errors.append(f"Pinned version mismatch against {constraints_path}: {diffs}")
    if removed:
        names = ", ".join(f"{n}=={v}" for n, v in removed)
        errors.append(f"Unused pins in {constraints_path} no longer required by rockcraft.yaml: {names}")
    return errors


def resolve_latest_pins(
    recipe_path: Path, *, pip_python: str = sys.executable
) -> dict[str, tuple[str, str]]:
    top = read_top_packages(recipe_path)
    rc, report_data, output = run_pip_dry_run(top, pip_python=pip_python)
    if rc != 0 or report_data is None:
        raise RuntimeError(f"pip resolution failed:\n{output}")
    return pins_from_report(report_data, excluded_packages(top))


def cmd_resolve(args: argparse.Namespace) -> int:
    pins = resolve_latest_pins(args.recipe)
    rendered = format_constraints(pins)
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    top = read_top_packages(args.recipe)
    excluded = excluded_packages(top)
    constraints_path: Path = args.constraints

    if not constraints_path.is_file() or constraints_path.stat().st_size == 0:
        msg = f"::error::{constraints_path} is missing or empty."
        print(msg, file=sys.stderr)
        if args.output_resolved:
            latest = resolve_latest_pins(args.recipe)
            args.output_resolved.write_text(
                format_constraints(latest), encoding="utf-8"
            )
            write_step_summary(
                render_markdown_diff(
                    *compare_pins({}, latest),
                    title="Python constraints check failed (`constraints.txt` missing)",
                )
            )
        return 1

    current_pins = parse_constraints_text(constraints_path.read_text(encoding="utf-8"))
    rc, report_data, output = run_pip_dry_run(
        top, constraint_file=constraints_path
    )
    if rc != 0 or report_data is None:
        print(
            f"::error::{constraints_path} is incompatible with {args.recipe}:\n{output}",
            file=sys.stderr,
        )
        if args.output_resolved:
            latest = resolve_latest_pins(args.recipe)
            args.output_resolved.write_text(
                format_constraints(latest), encoding="utf-8"
            )
            write_step_summary(
                render_markdown_diff(
                    *compare_pins(current_pins, latest),
                    title="Python constraints check failed (incompatible with `rockcraft.yaml`)",
                )
            )
        return 1

    resolved_pins = pins_from_report(report_data, excluded)
    errors = validate_against_resolved(constraints_path, resolved_pins)
    if errors:
        for err in errors:
            print(f"::error::{err}", file=sys.stderr)
        if args.output_resolved:
            latest = resolve_latest_pins(args.recipe)
            args.output_resolved.write_text(
                format_constraints(latest), encoding="utf-8"
            )
            write_step_summary(
                render_markdown_diff(
                    *compare_pins(current_pins, latest),
                    title="Python constraints check failed (`constraints.txt` out of sync)",
                )
            )
        return 1

    print(f"{constraints_path} matches all {len(resolved_pins)} transitive dependencies.")
    return 0


def cmd_refresh_report(args: argparse.Namespace) -> int:
    latest = resolve_latest_pins(args.recipe)
    rendered = format_constraints(latest)
    if args.output_resolved:
        args.output_resolved.write_text(rendered, encoding="utf-8")

    current_pins: dict[str, tuple[str, str]] = {}
    if args.constraints.is_file():
        current_pins = parse_constraints_text(
            args.constraints.read_text(encoding="utf-8")
        )

    added, updated, removed = compare_pins(current_pins, latest)
    has_diff = bool(added or updated or removed)
    summary = render_markdown_diff(
        added,
        updated,
        removed,
        title="Weekly Python transitive constraints check",
    )
    print(summary)
    write_step_summary(summary)

    if has_diff and args.fail_on_diff:
        print(
            "::error::constraints.txt is out of date with PyPI. "
            "Download the `constraints-txt` artifact from this run or run "
            "`python3 .github/scripts/constraints.py resolve` on Python 3.14 and commit it.",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_resolve = sub.add_parser("resolve")
    p_resolve.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_resolve.add_argument("--output", type=Path, default=None)

    p_check = sub.add_parser("check")
    p_check.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_check.add_argument("--constraints", type=Path, default=Path("constraints.txt"))
    p_check.add_argument("--output-resolved", type=Path, default=None)

    p_refresh = sub.add_parser("refresh-report")
    p_refresh.add_argument("--recipe", type=Path, default=Path("rockcraft.yaml"))
    p_refresh.add_argument("--constraints", type=Path, default=Path("constraints.txt"))
    p_refresh.add_argument("--output-resolved", type=Path, default=None)
    p_refresh.add_argument("--fail-on-diff", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "resolve":
        return cmd_resolve(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "refresh-report":
        return cmd_refresh_report(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
