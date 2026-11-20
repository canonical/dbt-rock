"""Execute Spark SQL statements or export a SELECT query to CSV via PyHive."""

import csv
from decimal import Decimal
from pathlib import Path
import sys

from pyhive import hive


def format_cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


mode, arg = sys.argv[1], sys.argv[2]
with hive.connect(host="spark", port=10000, username="dbt") as conn:
    with conn.cursor() as cursor:
        if mode == "file":
            for raw in Path(arg).read_text().split(";"):
                statement = "\n".join(
                    line
                    for line in raw.splitlines()
                    if not line.strip().startswith("--")
                ).strip()
                if statement:
                    cursor.execute(statement)
        elif mode == "exec":
            cursor.execute(arg)
        elif mode == "scalar":
            cursor.execute(arg)
            row = cursor.fetchone()
            assert row is not None
            print(",".join(format_cell(val) for val in row))
        elif mode == "csv":
            cursor.execute(arg)
            headers = [col[0].split(".")[-1] for col in cursor.description]
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(headers)
            for row in cursor.fetchall():
                writer.writerow([format_cell(val) for val in row])
        else:
            raise ValueError(f"Unknown mode: {mode!r}")
