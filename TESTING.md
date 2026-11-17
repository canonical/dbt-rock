# Testing and CI/CD

Integration tests use [Spread](https://github.com/canonical/spread) with the
`craft` backend, following the layout of
[canonical/python-rock](https://github.com/canonical/python-rock/tree/main/spread).
They run against the packed rock, loaded into Docker as `dbt:test`.

## Running

```bash
rockcraft pack
rockcraft test                                   # all tasks
rockcraft test craft:ubuntu-24.04:spread/general/postgres
```

`bash tests/integration/run.sh` runs the same pack-and-test sequence and
forwards any arguments to `rockcraft test` to select a task.

The Spread `craft` backend provisions an LXD virtual machine, so local runs
require working LXD VM support, networking, and enough storage for the worker
image. Environments running inside UTM also need nested virtualization enabled;
otherwise, run the Spread tests on a compatible host or in CI.

For pull requests targeting `main`, the `rock` workflow validates the CI
configuration, packs a non-Pro rock, runs the Spread tests, and runs Canonical's
image tests. It does not need Ubuntu Pro secrets or publish the image.

Pushes to `main`, `v*` tags, and manual runs use `canonical/rocks-actions`.
The `.github/ci.yaml` configuration builds the image with Ubuntu Pro's
`esm-apps` and `esm-infra` services and enables GHCR upload and CVE scanning.
Canonical's action skips GHCR publishing for Pro-enabled images in public
repositories. Configure these GitHub Actions repository secrets:
`UBUNTU_PRO_TOKEN` and `UBUNTU_PRO_ARTIFACT_PASSPHRASE`. The passphrase protects
the Pro-enabled build artifact and must be retained for consumers that need to
decrypt it. Until these secrets are configured, non-PR builds will fail.

The pinned `rocks-actions` version detects Spread tests via `spread.yaml`;
this repository uses `rockcraft-test.yaml`, so its non-PR pipeline does not
currently run the Spread suite.

For a local Pro-enabled build, use:

```bash
rockcraft pack --pro esm-apps,esm-infra
```

## Layout

```
rockcraft-test.yaml            # backend + suite: installs docker, loads the rock
spread/general/
├── smoke/task.yaml            # `dbt --version`: core + all 6 adapters present
└── postgres/
    ├── task.yaml              # starts PostgreSQL, runs dbt in the rock, checks results
    ├── init/01-raw-data.sql   # source tables (raw.customers, raw.orders)
    ├── shop/                  # dbt project, mounted read-only into the rock
    │   ├── dbt_project.yml
    │   ├── profiles.yml
    │   ├── macros/            # cents_to_dollars
    │   ├── seeds/             # order_statuses.csv
    │   ├── models/staging/    # sources, stg_customers, stg_orders (views)
    │   ├── models/marts/      # customer_orders (table)
    │   └── tests/             # singular data test
    └── expected/customer_orders.csv
```

## The PostgreSQL task

1. Starts `postgres:16` on a dedicated Docker network. The SQL in `init/`
   runs through `/docker-entrypoint-initdb.d`.
2. Runs the rock with `shop/` mounted read-only. dbt writes `target/` and
   `logs/` to a writable `output/` directory, because the rock runs as a
   non-root user.
3. Runs `dbt debug --connection`, `seed`, `run`, `test` and `docs generate`.
4. Exports `analytics.customer_orders` as CSV and diffs it against
   `expected/customer_orders.csv`.
5. Runs `dbt build` again to check that re-running is idempotent, then diffs
   again.

To change the scenario, edit the SQL/dbt files and update the expected CSV.
Nothing is generated at test time.

`dbt debug` uses `--connection` because `git` is not shipped in the rock, so
the full dependency check (and git-sourced `dbt deps` packages) is unavailable.

## Supply-chain workflows

- Enable the Renovate GitHub App for the repository. It reads `renovate.json`
   and proposes updates to the Python package pins in `rockcraft.yaml` and the
   GitHub Actions dependencies.
- The `reposcan` workflow scans the repository and uploads SARIF findings to
  GitHub code scanning when repository permissions allow it.
- The `sbom` workflow runs on published GitHub releases and submits a source
  archive to Canonical's SBOM service. Set these repository variables to
  enable it: `SBOM_DEPARTMENT`, `SBOM_TEAM`, `SBOM_PRODUCT_NAME`, and
  `SBOM_NOTIFICATION_EMAIL`. The department and team must be accepted by the
   SBOM service. Also allow this repository to use the private
   `canonical/cs-github-actions` repository in GitHub Actions settings. Until
   all four variables are set, the release workflow is skipped.
