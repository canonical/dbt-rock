# Testing and CI/CD

Integration tests use [Spread](https://github.com/canonical/spread) with the
`craft` backend, following the layout of
[canonical/python-rock](https://github.com/canonical/python-rock/tree/main/spread).
They run against the packed rock, loaded into Docker as `dbt:test`.

## Running

```bash
rockcraft pack
rockcraft test                                   # all tasks on all systems
rockcraft test craft:ubuntu-26.04:spread/general/postgres
rockcraft test craft:ubuntu-26.04:spread/general/trino
```

`bash tests/integration/run.sh` runs the same pack-and-test sequence and
forwards any arguments to `rockcraft test` to select a task.

Locally, the Spread `craft` backend provisions an LXD virtual machine for each
system, requiring LXD VM support, networking, and enough storage for the
worker image. Environments running inside UTM also need nested virtualization
enabled.

The test configuration is kept in `spread.yaml`, as in the other Canonical
rock repositories, because `canonical/rocks-actions` only enables tests for
images that have a `spread.yaml`. Rockcraft warns that this file name is
deprecated in favour of `rockcraft-test.yaml`.

## Test output and troubleshooting

Open the workflow run's **Summary** and find the **dbt integration** sections
for each architecture's build job. Each task records its pass/fail state,
command output (including warnings and expected negative tests), and exit
statuses. Expand the diagnostic files for dbt debug logs, PostgreSQL server
logs, and per-stage `run_results` snapshots. This includes successful runs:
Spread's normal build-step log only shows task progress unless a task fails.

The standard Rockcraft CI backend runs on localhost. The suite passes the
host's `GITHUB_STEP_SUMMARY` path to the worker, and task restore scripts append
reports before deleting their output. No extra build or custom integration
workflow is needed. Reports are size-bounded to fit GitHub's 1 MiB per-step
summary limit; truncated logs are labelled. dbt warnings fail the PostgreSQL
and offline parsing tasks via `--warn-error`. Expected invalid-command,
authentication, and data-test failures are checked explicitly and do not mean
the task failed.

On an unexpected failure, Spread also prints captured command output and runs
the task's debug script. To inspect the worker interactively:

```bash
rockcraft test --debug craft:ubuntu-26.04:spread/general/postgres
# In the task shell:
cat output/commands.log
tail -n 200 output/logs/dbt.log
```

For failed image tests, the `vulnerability-diagnostics` job prints the uploaded
Trivy findings, including installed and fixed versions, to its log. OCI Factory
also adds a vulnerability table to the run summary and uploads the complete
`*.vulnerability-report.json` artifact. If no report was produced, check the
original image-test job for errors before or during the scan.

An allocation failure before task preparation cannot produce task diagnostics;
use the build-step log in that case. Local VM runs have no GitHub job summary.
The host-side reporting and result-verification regression tests can also run
without Docker:

```bash
python3 -m unittest discover -s tests/integration -p 'test_*.py' -v
```

## CI/CD

CI runs the Spread suite while packing the rock, through the `rockcraft-test`
input of OCI Factory's `Build-Rock` workflow (`rockcraft pack` followed by
`rockcraft test`). On CI, Rockcraft runs the suite directly on the build
runner and selects the Spread system that matches the runner's Ubuntu release,
so `spread.yaml` lists `ubuntu-24.04` alongside `ubuntu-26.04`. The rock itself
is always built on its `ubuntu@26.04` base inside LXD.

For pull requests targeting `main`, the `rock` workflow validates the CI
configuration, packs and tests a non-Pro rock for both architectures on
GitHub's Ubuntu 24.04 runners, and runs Canonical's image tests. It does not
need Ubuntu Pro secrets or publish the image. Ubuntu 26.04 runners are not
used: their `sudo` (sudo-rs) drops the `CI` variable when the pack action runs
Rockcraft, so Rockcraft tries to launch an LXD VM instead.

Pushes to `main` and `v*` tags, weekly Monday rebuilds (`schedule`), and manual
runs on them follow the job graph of `canonical/rocks-actions`' `Rock.yaml`
(validate, build and test, image tests, upload) by calling the same pinned
reusable workflows, alongside the `unit-tests` job for host-side test helpers
and release-tag scripts. They are called directly for two reasons. First,
`Rock.yaml` relies on an organisation-level cloner token, while this workflow
uses the repository's `GITHUB_TOKEN`. Second, `Rock.yaml` would also build the
Pro image for pull requests, which cannot use the Pro secrets. The
`.github/ci.yaml` configuration builds the image with Ubuntu Pro's `esm-apps`
and `esm-infra` services and enables GHCR upload and CVE scanning. Release
builds run the Spread suite because `spread.yaml` exists, using OCI Factory's
default runners on public repositories (and GitHub's Ubuntu 24.04 runners
otherwise). Manual runs on other branches skip the release jobs.

**Vulnerability scan coverage:** The pinned OCI Factory `Test-Rock` workflow
loads only the `amd64` manifest from the multi-architecture archive and has
no input for selecting another architecture. The build workflow therefore
scans only `amd64` on pull requests and before publication. Both architectures
are built and run through Spread, but `arm64` vulnerability scanning happens
only after publication: the existing [threat monitor](.github/workflows/threats.yml)
scans the published `amd64` and `arm64` manifests by digest. Those scans do not
gate publication. There is a separate package-coverage limitation: the rock
records Chisel packages in `/var/lib/chisel/manifest.wall`, but the pinned
Trivy scan does not currently use that manifest to identify Ubuntu packages.
The `status.d` files in this rock describe only the five non-Chisel unixODBC
packages. Full Chisel package vulnerability coverage needs support in the
shared scanner pipeline; the rock does not synthesize dpkg metadata for it.

Before pushing a release tag `v<version>`, update `version` in `rockcraft.yaml`
to match (`check-release-config` rejects tag/recipe mismatches). Prerelease
versions containing `-` (and `main` / weekly builds) publish
`<version>-26.04_edge` (plus `edge` on `main`); stable tags publish
`<version>-26.04`, `<version>`, `<major>.<minor>-26.04` / `<major>.<minor>`,
and `latest`.
Configure these GitHub Actions repository secrets:
`UBUNTU_PRO_TOKEN` and `UBUNTU_PRO_ARTIFACT_PASSPHRASE`. The passphrase protects
the Pro-enabled build artifact and must be retained for consumers that need to
decrypt it. Until these secrets are configured, non-PR builds will fail.
The release workflow passes only these Pro secrets and the repository's
`GITHUB_TOKEN` to the build. It supports the configured GHCR upload; adding
other registries requires updating the workflow to pass their credentials
explicitly.

### Publishing the Pro image

The Pro-enabled rock is published to `ghcr.io/canonical/dbt-rock/dbt`.
Canonical's `rocks-actions` skips GHCR uploads for Pro rocks in public
repositories, so this workflow uploads it directly.

GHCR creates new packages as private, whatever the repository's visibility,
and the workflow cannot change that. After the first release, an organisation
or package admin must set the package to public under the package's
Settings > Danger Zone > Change visibility. The organisation must also allow
public packages (Organisation settings > Packages).

### Repository protection and permissions

Pull requests from forks run with a read-only token, without secrets, and only
on GitHub-hosted runners, so they cannot reach the Pro secrets or publish
images. Maintain these repository controls so outside contributors cannot
alter what gets released:

- Add a ruleset for `main` that requires a pull request, an approving review
  from code owners (see `CODEOWNERS`), and the `rock` workflow checks to pass,
  and that blocks force pushes and deletion.
- Add a tag ruleset for `v*` that only maintainers can bypass, so only they
  can create release tags. The `rock` workflow also rejects `v*` tags whose
  commit is not reachable from `main` before running Pro builds or GHCR uploads.
- Under Settings > Actions > General, require approval for workflow runs from
  all outside collaborators' fork pull requests.
- Grant write access only to maintainers: anyone with write access can use the
  Pro secrets and publish images.

For a local Pro-enabled build, use:

```bash
rockcraft pack --pro esm-apps,esm-infra
```

## Layout

```
spread.yaml                    # backend + suite: installs docker, loads the rock
spread/lib/                    # command logging, artifact verification, and job-summary reports
spread/shop/                   # shared dbt models, seeds, macros, tests, and expected CSV
spread/general/
├── smoke/                     # Pebble entrypoint, CLI, pins, plugins, TLS, git, security manifests
├── adapters/                  # network-disabled parsing with all 7 adapters + Spark client errors
├── deps/                      # `dbt deps` from dbt Hub + git over HTTPS, SSH key, and SSH_AUTH_SOCK
├── postgres/
│   ├── task.yaml                  # starts TLS PostgreSQL, runs dbt + ODBC checks in the rock
│   ├── verify_odbc.py             # loads Ubuntu's psqlodbcw.so via pyodbc + unixODBC over TLS
│   ├── init/                      # source tables and TLS/hostssl setup
│   └── shop/                      # PostgreSQL project config, profile, and snapshots
├── spark/
│   ├── task.yaml                  # starts Spark Thrift Server and runs dbt-spark end-to-end
│   ├── query.py                   # runs SQL and exports deterministic CSV via PyHive + thrift
│   ├── init/01-raw-data.sql       # Parquet source tables
│   └── shop/                      # Spark project config and profile
└── trino/
    ├── task.yaml                  # starts Trino and runs dbt-trino end-to-end
    ├── query.py                   # runs SQL and exports CSV via the Trino client
    ├── catalog/memory.properties  # in-memory connector
    └── shop/                      # Trino project config and profile
```

`spread/.extension` is generated by Rockcraft's test profile and allocates the
local or CI test environment.

The PostgreSQL, Spark, and Trino tasks assemble their dbt projects from
`spread/shop/` and the task's own `shop/` configuration. They use the same
models, seed, data tests, and expected CSV. Adapter-specific configuration
and PostgreSQL snapshots remain in each task's `shop/`; source loading and
connection checks remain database-specific.

## The PostgreSQL task

1. Generates a test CA, an untrusted CA, and a server certificate
   (`SAN=DNS:postgres`), unpacks Ubuntu's `odbc-postgresql` driver
   (`psqlodbcw.so`), and starts `postgres:16` on a dedicated Docker network.
   `init/01-raw-data.sql` loads source tables and `init/02-ssl.sh` enables TLS
   with `hostssl` required for all remote connections.
2. Runs the rock with the assembled project and public CA certificates mounted read-only
   (`sslmode` set to `verify-full`). dbt writes `target/` and `logs/` to
   writable output directories, because the rock runs as a non-root user.
   Only these directories are mounted. CA and server private keys stay in
   directories that are never mounted into the rock (the server key is
   mounted only into PostgreSQL).
3. Runs `dbt debug` (including its git check), `ls`, `compile`,
   `source freshness`, `seed`, `run` (views, table, and `unique_key`
   incremental model), `snapshot`, `test`, `docs generate`, and
   `run-operation`.
4. Verifies that `sources.json` and `run_results.json` contain the expected
   freshness, seeds, models, snapshots and tests, with no skipped, missing or
   failed nodes. Checks catalog relations and columns, and generated HTML
   documentation.
5. Loads `psqlodbcw.so` inside the rock to verify ABI/symbol compatibility of
   the source-compiled `pyodbc` and staged `unixODBC` (`libodbc`, `odbcinst`,
   `isql`) over `SSLmode=verify-full` against the live PostgreSQL server.
6. Rejects an incorrect password, a plaintext connection (`sslmode=disable`),
   and an untrusted CA (`sslmode=verify-full` with `wrong-ca.crt`), checking
   both dbt's exit status and each error message.
7. Exports `analytics.customer_orders` as CSV and diffs it against
   `spread/shop/customer_orders.csv`.
8. Runs `dbt build` again to check that re-running (including the incremental
   ledger) is idempotent, then diffs again. Updates a customer row to verify
   SCD Type 2 history tracking in `dbt snapshot`, introduces an invalid order
   status requiring the relationship test to fail, restores the row, and
   verifies that `dbt retry` re-executes only that failed test.
9. Adds a completed order for a customer who previously had none, rebuilds to
   verify incremental append and updated revenue, then removes the order, runs
   `dbt build --full-refresh`, and compares the original CSV again.

To change the scenario, edit the SQL/dbt files and update the expected CSV.

## The Spark task

Starts `apache/spark:3.5.7` (`HiveThriftServer2` in `local[2]` mode with an
embedded Derby metastore and Parquet warehouse) on a dedicated Docker network
on both `amd64` and `arm64`:

1. Loads `raw.customers` and `raw.orders` Parquet tables via `query.py`, using
   the rock's own `PyHive` + `thrift` client over SASL `PLAIN`.
2. Runs `dbt debug`, `seed`, `run` (staging views, a `customer_orders` Parquet
   table, and an append-strategy `completed_order_ledger` incremental Parquet
   model), `test`, and `docs generate`, verifying all dbt artifacts.
3. Verifies connection failure handling against a closed Thrift port, diffs
   `analytics.customer_orders` against `spread/shop/customer_orders.csv`, and
   checks that re-running `dbt build` keeps the incremental ledger idempotent.
4. Injects an invalid order status to verify negative relationship-test failure,
   appends a new completed order to verify incremental `is_incremental()` append
   plus mart recalculation, and resets with `dbt build --full-refresh`.

## The Trino task

Starts `trinodb/trino:478` with the in-memory connector on a dedicated Docker
network. The task uses the Trino Python client included in the rock to load
source data and verify query results. It runs `dbt debug`, `seed`, `run`,
`test`, and `docs generate`, checks the shared expected CSV, and runs `dbt
build` again to verify repeatable materialization. It then adds a completed
order and verifies the incremental ledger and updated customer totals.

## The deps task

Copies a small project to a writable directory, then runs `dbt deps` to install
three packages across all supported source types:

- `godatadriven/dbt_date` (`0.10.1`) from the dbt Package Hub (`hub.getdbt.com`);
- `dbt-labs/dbt-utils` at a pinned tag over HTTPS from GitHub;
- `ssh_pkg` (in `deps/ssh_pkg/`) over SSH, as `git@gitserver:ssh_pkg.git`, from
  a disposable `ubuntu:24.04` container started by `gitserver.sh`. That
  container serves the package from a bare repository through `git-shell`.

The rock's own `ssh-keygen` creates the client key, so the key belongs to the
rock's user. Before `dbt deps`, the task checks that `git ls-remote` over SSH
fails with "Host key verification failed" when `known_hosts` holds the wrong
key, lists the `v1.0.0` tag with the mounted `/etc/ssh/ssh_config.d/dbt.conf`
key configuration, and also verifies `SSH_AUTH_SOCK` agent forwarding without
mounting the private key into the container. The rock containers get only
`target/`, `logs/`, and the individual SSH files they need (read-only), never
the whole task output directory.

The task parses the project and checks that `package-lock.yml` pins both git
commits and the Hub package version, and that macros from all three packages
and the dbt-utils generic test are used. It then removes `dbt_packages/` and
reinstalls from `package-lock.yml` via `SSH_AUTH_SOCK` forwarding (without
mounting the private key), checking that `package-lock.yml` does not change.
The SSH server's log is added to the job summary. This task requires network
access to `hub.getdbt.com`, GitHub, and Docker Hub.

## Other adapter coverage and runtime dependencies

The smoke task exercises the default Pebble entrypoint (`pebble enter`), checks
the exact package versions pinned in `pyproject.toml`, loads all seven adapter
plugins and their bundled macro directories, verifies the runtime is non-root,
checks Python's TLS trust store, and verifies that Chisel/dpkg security
manifests (`/var/lib/chisel/manifest.wall`, `/var/lib/dpkg/status.d/*`, and
`/usr/share/rocks/dpkg.query`) are populated while build-only tools
(`pip`, `setuptools`, `wheel`, `ensurepip`, `python-wheels`, `py3clean`,
`py3compile`), stdlib test/doc suites, unused SSH utilities (`scp`, `sftp`,
`ssh-keyscan`), and `iusql` are excluded and absent from `dpkg.query`.
The smoke task checks that `status.d` contains the five non-Chisel unixODBC
packages and that `dpkg.query`, generated by the standard
[rocks-security-manifest](https://github.com/canonical/rocks-security-manifest)
part, records the runtime package inventory. It also
checks CLI help and the exit status for an invalid command. Command pipelines
preserve dbt failures rather than hiding them behind `tee`.

The adapters task runs a read-only miniature project through
`dbt parse --no-partial-parse` for all seven adapters, with Docker networking
disabled and dummy profile values. It verifies the manifest's adapter type,
model dependency graph, data tests and adapter macros. This exercises profile
validation and parsing, **not database connections or query execution**.

The same task also runs `dbt debug --connection` offline for all seven adapters
(and Spark's `thrift`, `http`, and `odbc` methods) without a server. None may
fail with an `ImportError`, `ModuleNotFoundError`, or missing-dependency error;
in addition, the Spark `thrift` target must fail with `TTransportException`, the
`http` target with `ConnectionRefusedError` from `THttpClient`, and the `odbc`
target with unixODBC's `Can't open lib` error for the missing vendor driver.

| Adapter | Current coverage | Further end-to-end testing |
|---------|------------------|----------------------------|
| PostgreSQL | Full local TLS (`sslmode=verify-full`) scenario (views, table, incremental model, SCD2 snapshot, source freshness, `ls`/`compile`/`run-operation`/`retry`, tests, docs, and `pyodbc` + `unixODBC` via `psqlodbcw.so`) | Additional PostgreSQL versions and auth modes |
| Snowflake | Plugin loading and offline parse | Dedicated account/warehouse and restricted CI credentials |
| BigQuery | Plugin loading and offline parse | Dedicated GCP project/dataset and restricted CI credentials |
| Redshift | Plugin loading and offline parse | Dedicated Redshift service; PostgreSQL is not a substitute for its SQL semantics |
| Athena | Plugin loading and offline parse | AWS Athena, Glue and S3 resources with restricted CI credentials |
| Spark | Full local Thrift server scenario (seed, views, Parquet table, incremental model, tests, docs); offline `http` and `odbc` client checks | Databricks HTTP/ODBC endpoints with vendor ODBC driver and restricted CI credentials |
| Trino | Full local memory-catalog scenario (seed, views, table, incremental model, tests, docs) | External Trino/Starburst services and authentication modes |

dbt-spark is installed with the `PyHive` and `odbc` extras, so the `thrift`,
`http` and `odbc` methods are available. The smoke task checks that dbt-spark
imported PyHive, thrift, thrift-sasl and pyodbc, and prints the unixODBC
configuration (`odbcinst -j`). The rock ships the unixODBC driver manager
(`libodbc`, `libodbcinst`, `isql`, `odbcinst`) and an empty
`/etc/odbcinst.ini`, but **no vendor ODBC driver**: the Databricks/Simba Spark
driver cannot be redistributed. Provide it in a derived image, or mount it and
point the profile's `driver` at its library path; register DSNs by mounting
`/etc/odbc.ini` and `/etc/odbcinst.ini` or by setting `ODBCSYSINI`/`ODBCINI`.
The vendor driver may need extra shared libraries (`ldd` shows them). Among the
bundled adapters only dbt-spark's `odbc` method uses ODBC; the others use native
Python drivers. The `session` method (PySpark and a JVM) is not included.
Any cloud integration jobs should be opt-in, use isolated disposable resources,
and obtain credentials only on trusted refs, never on fork pull requests.

The rock includes `git` with HTTPS support and the OpenSSH client, so
`dbt deps` can install packages from git URLs as well as from the dbt package
hub. Private repositories work over HTTPS with a token in the URL, for example
from an environment variable
(`https://{{ env_var('DBT_ENV_SECRET_GIT_TOKEN') }}@github.com/...`), or over
SSH (`git@github.com:org/repo.git`). The rock has no shell, and git runs
`GIT_SSH_COMMAND` and `core.sshCommand` through `/bin/sh`, so those settings
fail with `cannot exec 'ssh ...'`. Configure SSH with a mounted
`/etc/ssh/ssh_config.d/*.conf` file instead. Mount a `known_hosts` file and a
deploy key. ssh rejects keys that others can read, so the key file must be mode
600 and owned by the rock's `_daemon_` user (UID 584792), for example a copy
prepared with `sudo chown 584792 deploy_key && chmod 600 deploy_key`:

```bash
cat > dbt-ssh.conf <<'CONF'
Host github.com
  IdentityFile /ssh/id
  UserKnownHostsFile /ssh/known_hosts
  StrictHostKeyChecking yes
  BatchMode yes
CONF
docker run --rm \
  -v "$PWD":/project -w /project \
  -v "$PWD/dbt-ssh.conf":/etc/ssh/ssh_config.d/dbt.conf:ro \
  -v "$PWD/deploy_key":/ssh/id:ro -v "$PWD/known_hosts":/ssh/known_hosts:ro \
  --entrypoint dbt dbt:latest deps
```

Alternatively, forward an agent socket and set `SSH_AUTH_SOCK`. Get the host
keys from a trusted source (for GitHub, its published SSH key fingerprints)
rather than accepting whatever `ssh-keyscan` returns.

The image includes Python, libc, libgcc, libstdc++, OpenSSL configuration, CA
certificates and libpq. dbt-postgres (also used by dbt-redshift) depends on
`psycopg2-binary`, whose wheel bundles its own libpq and OpenSSL. Following
[dbt's guidance for production](https://docs.getdbt.com/docs/local/connect-data-platform/postgres-setup#psycopg2-vs-psycopg2-binary),
the build uninstalls it and compiles `psycopg2` at the same version against
Ubuntu's libpq (`libpq-dev` at build time, `libpq5` at runtime), so security
fixes come from Ubuntu. Package metadata still lists the `psycopg2-binary`
requirement, which dependency checkers report as missing; dbt does not check it.
The smoke task fails if `psycopg2-binary` is installed or if `psycopg2` loads
any libpq other than `/usr/lib/<triplet>/libpq.so.5`. Other wheels supply some
native dependencies; the import and PostgreSQL connection checks validate the
currently pinned versions, not every authentication method. pyodbc and thrift
have no Python 3.14 wheels, so the build compiles them (pyodbc against
`unixodbc-dev`).
dbt-spark caps thrift below 0.23, which has known CVEs, so the build installs the
fixed thrift version through the UV override in `pyproject.toml`; the smoke task
checks that this version is installed. Spark Kerberos authentication may need
Kerberos/SASL libraries that are not included.

## Supply-chain workflows

- Enable the Renovate GitHub App for the repository. It reads `renovate.json`
  and proposes updates to the pinned dbt requirements in `pyproject.toml` and
  the GitHub Actions dependencies.
- Python dependencies are locked in `uv.lock`. Rockcraft's `uv` plugin uses
  that lockfile as the source of truth when it runs `uv sync`:
  - On pull requests, the `check-lockfile` job in `rock.yml` runs `uv lock
    --check` to ensure the lock matches `pyproject.toml`.
  - The `Refresh Python lockfile` workflow (`workflow_dispatch` and weekly Mondays
    at 06:30 UTC) runs `uv lock --upgrade`, reports the lockfile diff, and
    uploads the resolved `uv.lock` artifact. Scheduled runs fail when drift is
    detected so maintainers receive GitHub's workflow-failure notification and
    can commit the refreshed lockfile.
- The `rock` workflow runs a scheduled Pro rebuild every Monday at 07:00 UTC to
  incorporate Ubuntu 26.04 and ESM security patches into the edge image. Manual
  runs on `main` or release tags also publish when GHCR upload is enabled.
- The `reposcan` workflow scans the repository and uploads SARIF findings to
  GitHub code scanning when repository permissions allow it. Error-level
  findings fail the workflow; results are also available as a workflow artifact.
- The `threats` monitor scans published GHCR images (both the current edge tag
  and all published GitHub releases listed by `gh api --paginate`), resolving
  each tag to its `amd64` and `arm64` manifest digests, with OCI Factory's
  `Vulnerability-Scan` workflow and prints failed findings via
  `vulnerability-diagnostics`. Unsuppressed `HIGH`/`CRITICAL` or KEV findings
  fail the workflow and render a summary table.
- The `sbom` workflow runs on published GitHub releases (`release: published`,
  mapping stable `vX.Y.Z` releases to `X.Y.Z-26.04` and prereleases to
  `<version>-26.04_edge`) and manual `workflow_dispatch` (using the tag from
  `.github/ci.yaml`). Publish releases via GitHub
  Releases (rather than bare `git tag` pushes) so both `sbom` and the
  `threats` monitor track them. When the `SBOM_DEPARTMENT`,
  `SBOM_TEAM`, `SBOM_PRODUCT_NAME`, and `SBOM_NOTIFICATION_EMAIL` repository
  variables are configured, it submits the source archive, waits (bounded) for
  the GHCR image manifest to be published if the `v*` tag build is still
  running, and submits each published per-architecture (`amd64` and `arm64`)
  GHCR rock image for SBOM generation, uploading the downloaded SBOM reports as
  workflow artifacts. Until all four variables are set, release runs skip SBOM
  submission with a warning.
- Release tag policy and GHCR manifest discovery use `gh` and Docker Buildx
  via the shared `.github/scripts/release_tags.sh`.
