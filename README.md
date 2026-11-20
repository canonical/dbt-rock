# dbt rock

This rock packages dbt Core 1.12.7 and the six official dbt-labs adapters:
PostgreSQL, Snowflake, BigQuery, Redshift, Athena, and Spark. It also
includes git with HTTPS and SSH support so `dbt deps` can install git-hosted
packages, and builds `psycopg2` from source against Ubuntu's libpq instead of
using `psycopg2-binary`.
Spark supports the `thrift`, `http` and `odbc` methods; the rock includes the
unixODBC driver manager, but you must supply the vendor Spark ODBC driver.

## Usage

Because this bare rock uses Pebble as its OCI entrypoint (`/usr/bin/pebble enter`)
and runs as non-root `_daemon_` (UID `584792`), invoke `dbt` with
`--entrypoint dbt` (or `exec dbt ...`) and ensure writable output directories
(`target/`, `logs/`) for the mounted project:

```bash
docker run --rm --entrypoint dbt \
  -v "$PWD":/project -w /project \
  ghcr.io/canonical/dbt-rock/dbt:latest --version
```

Stable releases (`vX.Y.Z` tags matching `version` in [rockcraft.yaml](rockcraft.yaml))
publish `X.Y.Z-26.04`, `X.Y.Z`, `X.Y-26.04`, `X.Y`, and `latest`; `main` and
weekly security rebuilds publish `<version>-26.04_edge` and `edge`.

## Build and test

Install Rockcraft, Docker, and Spread, then run:

```bash
rockcraft pack
rockcraft test
```

The Spread integration suite runs smoke checks, an offline parse for each
adapter, `dbt deps` from dbt Hub and git packages over HTTPS and SSH, and full
end-to-end builds against PostgreSQL and Apache Spark Thrift Server containers.
See [TESTING.md](TESTING.md) for individual task commands. Pinned
package versions are listed in [rockcraft.yaml](rockcraft.yaml) and updated
through Renovate pull requests.

## CI/CD

GitHub Actions runs unit tests and builds and tests a non-Pro rock for pull
requests targeting `main`, without publishing it. Pushes to `main`, `v*` tags,
weekly scheduled Monday rebuilds, and manual runs use the Canonical Rock
pipeline to build Ubuntu Pro images; these runs require the Pro secrets
described in [TESTING.md](TESTING.md) and publish the Pro rock to GHCR. Reposcan
scans the source and workflows; Canonical's SBOM action submits the source
archive and published multi-arch OCI images for SBOM generation on published
GitHub releases (or manual dispatch). Configure the SBOM repository variables
described in [TESTING.md](TESTING.md) before publishing a release.