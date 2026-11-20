"""Include test output in the build job summary before Spread removes it."""

import html
import os
from pathlib import Path
import sys


def report(task: str, output: Path) -> None:
    status = "PASS" if (output / "passed").exists() else "FAIL (or incomplete)"
    sections = [f"### dbt integration: {html.escape(task)} - {status}\n"]
    logs = sorted(output.rglob("*.log")) + sorted(output.rglob("run_results*.json"))
    budget = 180_000
    if not logs:
        sections.append("No logs were produced; check the Spread prepare/debug output.\n")
    for path in logs:
        text = path.read_text(errors="replace")
        # GitHub limits a single step summary to 1 MiB. Keep console output and
        # the end of debug logs without exceeding that limit across the tasks.
        limit = 48_000 if path.name == "commands.log" else 8_000
        text = html.escape(text)
        limit = min(limit, budget)
        if len(text.encode()) > limit:
            text = "[earlier output truncated]\n" + text.encode()[-limit:].decode(
                errors="replace"
            )
        budget -= len(text.encode())
        sections.append(
            f"<details><summary>{html.escape(str(path.relative_to(output)))}</summary>"
            f"\n\n<pre>{text}</pre>\n</details>\n"
        )
        if budget <= 0:
            sections.append("Remaining diagnostic files omitted (summary size limit).\n")
            break
    summary = os.environ.get("TEST_SUMMARY_PATH")
    if summary:
        with Path(summary).open("a") as stream:
            stream.write("\n".join(sections) + "\n")
    print(f"{task}: {status}; {len(logs)} diagnostic files")


if __name__ == "__main__":
    report(sys.argv[1], Path(sys.argv[2]))
