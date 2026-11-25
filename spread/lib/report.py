"""Include test output in the build job summary before Spread removes it."""

import html
import os
from pathlib import Path
import sys


def report(task: str, output: Path) -> None:
    status = "PASS" if (output / "passed").exists() else "FAIL (or incomplete)"
    sections = [f"### dbt integration: {html.escape(task)} - {status}\n"]
    logs = sorted(output.rglob("*.log")) + sorted(output.rglob("run_results*.json"))
    budget = 140_000
    if not logs:
        sections.append("No logs were produced; check the Spread prepare/debug output.\n")
    for path in logs:
        raw = path.read_bytes()
        # GitHub limits a single step summary to 1 MiB across all tasks.
        # Reserve space for HTML wrapper and escaping so escaped output stays within budget.
        limit = 48_000 if path.name == "commands.log" else 8_000
        summary_rel = html.escape(str(path.relative_to(output)))
        wrapper_prefix = f"<details><summary>{summary_rel}</summary>\n\n<pre>"
        wrapper_suffix = "</pre>\n</details>\n"
        wrapper_bytes = len((wrapper_prefix + wrapper_suffix).encode())
        trunc_prefix = "[earlier output truncated]\n"
        trunc_bytes = len(trunc_prefix.encode())

        available = budget - wrapper_bytes
        if available <= trunc_bytes:
            sections.append(
                "Remaining diagnostic files omitted (summary size limit).\n"
            )
            break

        truncated = len(raw) > limit
        tail = raw[-limit:] if truncated else raw
        if not truncated:
            escaped = html.escape(tail.decode(errors="replace"))
            if len(escaped.encode()) <= available:
                text = escaped
            else:
                truncated = True
        if truncated:
            content_budget = available - trunc_bytes
            escaped = html.escape(tail.decode(errors="replace"))
            if len(escaped.encode()) > content_budget:
                low, high = 0, len(tail)
                best = ""
                while low <= high:
                    mid = (low + high) // 2
                    candidate = html.escape(
                        tail[len(tail) - mid :].decode(errors="replace")
                    )
                    if len(candidate.encode()) <= content_budget:
                        best = candidate
                        low = mid + 1
                    else:
                        high = mid - 1
                escaped = best
            if not escaped and tail:
                sections.append(
                    "Remaining diagnostic files omitted (summary size limit).\n"
                )
                break
            text = trunc_prefix + escaped

        section = f"{wrapper_prefix}{text}{wrapper_suffix}"
        budget -= len(section.encode())
        sections.append(section)
        if budget <= 0:
            sections.append(
                "Remaining diagnostic files omitted (summary size limit).\n"
            )
            break
    summary = os.environ.get("TEST_SUMMARY_PATH")
    if summary:
        with Path(summary).open("a") as stream:
            stream.write("\n".join(sections) + "\n")
    print(f"{task}: {status}; {len(logs)} diagnostic files")


if __name__ == "__main__":
    report(sys.argv[1], Path(sys.argv[2]))
