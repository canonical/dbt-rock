"""Verify compiled pyodbc + staged unixODBC loading a real ODBC driver (.so) over TLS."""

from decimal import Decimal
import os
import subprocess

import pyodbc


assert "PostgreSQL Unicode" in pyodbc.drivers(), pyodbc.drivers()
assert pyodbc.dataSources().get("warehouse") == "PostgreSQL Unicode", pyodbc.dataSources()

for flag, expected in (("-d", "[PostgreSQL Unicode]"), ("-s", "[warehouse]")):
    queried = subprocess.run(
        ["odbcinst", "-q", flag], check=True, capture_output=True, text=True
    )
    assert expected in queried.stdout, queried.stdout

password = os.environ["DBT_PG_PASSWORD"]
with pyodbc.connect(f"DSN=warehouse;UID=dbt;PWD={password}") as conn:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), sum(lifetime_value) FROM analytics.customer_orders"
        )
        count, total = cur.fetchone()
        assert count == 4, count
        assert Decimal(str(total)) == Decimal("140.50"), total

batch = subprocess.run(
    ["isql", "-b", "-d,", "warehouse", "dbt", password],
    input="SELECT count(*), sum(lifetime_value) FROM analytics.customer_orders\n\n",
    check=True,
    capture_output=True,
    text=True,
)
assert "4,140.50" in batch.stdout.replace(" ", ""), batch.stdout
print(f"pyodbc + unixODBC (odbcinst, isql) verified over TLS: {count} customers, total={total}")

