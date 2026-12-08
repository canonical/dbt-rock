import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tomllib

import dbt
from dbt.adapters.factory import FACTORY


assert os.geteuid() != 0, "The rock must run as a non-root user"
print(f"Runtime: Python {sys.version}; uid={os.geteuid()}")

dbt_root = Path(dbt.__file__).parent
for required_dir in (
    dbt_root / "include/global_project/tests",
    dbt_root / "include/global_project/macros/materializations/tests",
):
    assert required_dir.is_dir(), f"Missing dbt runtime directory: {required_dir}"

project = tomllib.loads(Path("/pyproject.toml").read_text())
for requirement in project["project"]["dependencies"]:
    match = re.fullmatch(r"(dbt-[a-z0-9_-]+)(?:\[[^\]]*\])?==(.+)", requirement)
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
thrift_pin = next(
    (
        re.fullmatch(r"thrift==(.+)", requirement)
        for requirement in project["tool"]["uv"]["override-dependencies"]
        if requirement.startswith("thrift==")
    ),
    None,
)
assert thrift_pin, "pyproject.toml no longer overrides the thrift version"
assert importlib.metadata.version("thrift") == thrift_pin[1], "thrift override not applied"
print(f"pyodbc driver manager: {pyodbc.drivers()=}")

for command in (["odbcinst", "-j"], ["isql", "--version"]):
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    print(f"$ {' '.join(command)}\n{result.stdout.strip()}")

# Build-only tools, stdlib test/doc suites, and unused CLI tools must not ship.
for excluded in (
    "/usr/lib/python3.14/ensurepip",
    "/usr/share/python-wheels",
    "/usr/lib/python3.14/pydoc_data",
    "/usr/lib/python3.14/test",
    "/usr/bin/py3clean",
    "/usr/bin/py3compile",
    "/usr/bin/py3versions",
    "/usr/bin/scp",
    "/usr/bin/sftp",
    "/usr/bin/ssh-keyscan",
    "/usr/bin/iusql",
    "/usr/lib/python3.14/site-packages/test",
    "/usr/lib/python3.14/site-packages/_distutils_hack",
):
    assert not Path(excluded).exists(), f"{excluded} must not be primed into the rock"

for excluded_pkg in ("pip", "setuptools", "wheel", "pkg-resources"):
    try:
        importlib.metadata.version(excluded_pkg)
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise AssertionError(f"Build-only package {excluded_pkg} must not be installed")

# Chisel and dpkg manifests must record all staged slices and non-chiseled debs.
chisel_manifest = Path("/var/lib/chisel/manifest.wall")
assert chisel_manifest.is_file() and chisel_manifest.stat().st_size > 0
expected_odbc_debs = {
    "libodbc2",
    "libodbcinst2",
    "odbcinst",
    "unixodbc",
    "unixodbc-common",
}
status_dir = Path("/var/lib/dpkg/status.d")
assert {p.name for p in status_dir.iterdir()} == expected_odbc_debs
for pkg in sorted(expected_odbc_debs):
    control = (status_dir / pkg).read_text()
    assert f"Package: {pkg}\n" in control and "Version: " in control, control
    assert "Status: install ok installed" in control, control

dpkg_query = Path("/usr/share/rocks/dpkg.query").read_text()
assert dpkg_query.startswith("# os-release\n") and "\n# dpkg-query\n" in dpkg_query
recorded_pkgs = {
    line.split(",")[1]
    for line in dpkg_query.split("\n# dpkg-query\n", 1)[1].splitlines()
    if line.startswith("ii,")
}
required_recorded = expected_odbc_debs | {
    "base-files",
    "git",
    "libpq5",
    "openssh-client",
    "python3.14-minimal",
}
assert required_recorded <= recorded_pkgs, required_recorded - recorded_pkgs
ghost_pkgs = {"python3-pip-whl", "python3-setuptools-whl", "python3.14-venv"}
assert not (ghost_pkgs & recorded_pkgs), f"Unexpected build-only packages in dpkg.query: {ghost_pkgs & recorded_pkgs}"
print(f"Security manifests verified: {len(recorded_pkgs)} packages in dpkg.query")
