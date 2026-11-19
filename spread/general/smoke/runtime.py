import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys

from dbt.adapters.factory import FACTORY
import yaml


assert os.geteuid() != 0, "The rock must run as a non-root user"
print(f"Runtime: Python {sys.version}; uid={os.geteuid()}")

recipe = yaml.safe_load(Path("/rockcraft.yaml").read_text())
for requirement in recipe["parts"]["dbt"]["python-packages"]:
    match = re.fullmatch(r"(dbt-[a-z]+)(?:\[[^\]]*\])?==(.+)", requirement)
    assert match, f"Update this check for requirement {requirement!r}"
    package, expected = match.groups()
    actual = importlib.metadata.version(package)
    assert actual == expected, f"{package}: installed {actual}, expected {expected}"
    print(f"{package}: {actual}")
    if package != "dbt-core":
        adapter = package.removeprefix("dbt-")
        FACTORY.load_plugin(adapter)
        assert Path(FACTORY.plugins[adapter].include_path).is_dir()
        print(f"Adapter plugin and bundled macros loaded: {adapter}")

context = ssl.create_default_context()
assert context.get_ca_certs(), "The rock needs a usable CA trust store"
print(f"TLS: {ssl.OPENSSL_VERSION}; {len(context.get_ca_certs())} trusted CA certificates")

git = shutil.which("git")
assert git, "git is required by `dbt deps` for git-sourced packages"
version = subprocess.run([git, "--version"], check=True, capture_output=True, text=True)
assert Path("/usr/lib/git-core/git-remote-https").exists(), "git lacks HTTPS support"
print(f"{version.stdout.strip()} with HTTPS remote helper")
ssh = subprocess.run(["ssh", "-V"], check=True, capture_output=True, text=True)
print(f"SSH client for git: {ssh.stderr.strip()}")

# psycopg2 must be the source build linked to the system libpq, not the
# psycopg2-binary wheel with its bundled libpq and OpenSSL copies.
import psycopg2

try:
    importlib.metadata.version("psycopg2-binary")
except importlib.metadata.PackageNotFoundError:
    pass
else:
    raise AssertionError("psycopg2-binary must not be installed")
assert importlib.metadata.version("psycopg2") == psycopg2.__version__.split()[0]
maps = Path("/proc/self/maps").read_text()
libpq = sorted({line.split()[-1] for line in maps.splitlines() if "libpq.so" in line})
assert libpq and all(re.fullmatch(r"/usr/lib/[^/]+-linux-[^/]+/libpq\.so\.5[.0-9]*", p) for p in libpq), libpq
assert "psycopg2_binary.libs" not in maps, "psycopg2 loads bundled libraries"
print(f"psycopg2 {psycopg2.__version__}; libpq {psycopg2.__libpq_version__} from {libpq[0]}")

# dbt-spark silently disables connection methods whose client libraries fail
# to import, so check the thrift/http (PyHive) and odbc (pyodbc) clients.
from dbt.adapters.spark import connections as spark_connections

assert spark_connections.hive is not None, "PyHive is missing for thrift/http"
assert spark_connections.ThriftState is not None, "TCLIService is missing"
assert spark_connections.THttpClient is not None, "thrift is missing for http"
assert spark_connections.TTransportException is not None, "thrift_sasl is missing"
assert spark_connections.pyodbc is not None, "pyodbc is missing for odbc"
import pyodbc

for name in ("PyHive", "thrift", "thrift_sasl", "pure-sasl", "pyodbc"):
    print(f"{name}: {importlib.metadata.version(name)}")
thrift_pin = re.search(r'"thrift==([^"]+)"', recipe["parts"]["dbt"]["override-build"])
assert thrift_pin, "rockcraft.yaml no longer overrides the thrift version"
assert importlib.metadata.version("thrift") == thrift_pin[1], "thrift override not applied"
print(f"pyodbc driver manager: {pyodbc.drivers()=}")

for command in (["odbcinst", "-j"], ["isql", "--version"]):
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    print(f"$ {' '.join(command)}\n{result.stdout.strip()}")
