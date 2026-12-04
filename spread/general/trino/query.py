"""Execute Trino SQL statements or export a SELECT query to CSV."""

import csv
from decimal import Decimal
from pathlib import Path
import sys

from trino.dbapi import connect


def format_cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


mode, arg = sys.argv[1], sys.argv[2]
connection = connect(host="trino", port=8080, user="dbt")
try:
    cursor = connection.cursor()
    try:
        if mode == "file":
            for statement in Path(arg).read_text().split(";"):
                if statement.strip():
                    cursor.execute(statement)
        elif mode == "exec":
            cursor.execute(arg)
        elif mode == "scalar":
            cursor.execute(arg)
            row = cursor.fetchone()
            assert row is not None
            print(",".join(format_cell(value) for value in row))
        elif mode == "csv":
            cursor.execute(arg)
            headers = [column[0] for column in cursor.description]
            writer = csv.writer(sys.stdout, lineterminator="\n")
            writer.writerow(headers)
            for row in cursor.fetchall():
                writer.writerow([format_cell(value) for value in row])
        else:
            raise ValueError(f"Unknown mode: {mode!r}")
    finally:
        cursor.close()
finally:
    connection.close()
