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

Pushes to `main` and `v*` tags, and manual runs on them, follow the job graph of
`canonical/rocks-actions`' `Rock.yaml` (validate, build and test, image tests,
upload) by calling the same pinned reusable workflows. They are called
directly for two reasons. First, `Rock.yaml` clones the repository with an
organisation `REPO_CLONER_TOKEN`, while this workflow uses the repository's
`GITHUB_TOKEN`, which works whether the repository is private or public.
Second, `Rock.yaml` would also build the Pro image for pull requests, which
cannot use the Pro secrets. The `.github/ci.yaml` configuration builds the
image with Ubuntu Pro's `esm-apps` and `esm-infra` services and enables GHCR
upload and CVE scanning. Release builds run the Spread suite because
`spread.yaml` exists. While the repository is private they run on GitHub's
Ubuntu 24.04 runners. Once it is public they use OCI Factory's default runners,
including its self-hosted arm64 runners, like other Canonical rocks. Manual
runs on other branches skip the release jobs.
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
Canonical's `rocks-actions` skips this upload in public repositories, so this
workflow uploads it itself. Publishing the Pro image publicly is an approved
interim measure until the rock store is available; after that, publish it
there and stop uploading it to GHCR.

GHCR creates new packages as private, whatever the repository's visibility,
and the workflow cannot change that. After the first release, an organisation
or package admin must set the package to public under the package's
Settings > Danger Zone > Change visibility. The organisation must also allow
public packages (Organisation settings > Packages).

### Making the repository public

The workflows need no changes when the repository becomes public: the runner
selection checks the repository's visibility, and the Pro image is published
the same way. Pull requests from forks run with a read-only token, without
secrets, and only on GitHub-hosted runners, so they cannot reach the Pro
secrets or publish images. Before switching, configure the repository so that
outside contributors cannot change what gets released:

- Add a ruleset for `main` that requires a pull request, an approving review
  from code owners (see `CODEOWNERS`), and the `rock` workflow checks to pass,
  and that blocks force pushes and deletion.
- Add a tag ruleset for `v*` that only maintainers can bypass, so only they
  can create release tags.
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

`spread/.extension` is generated by Rockcraft's test profile and allocates the
local or CI test environment.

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
  GitHub code scanning when repository permissions allow it. Error-level
  findings fail the workflow; results are also available as a workflow artifact.
- The threat monitor scans released GHCR images. It skips the scan with a
  warning if the checked-out revision has no `rockcraft.yaml`. Once a recipe
  exists, the configured image must be available in GHCR. The pinned upstream
  security workflow does not grant its scan job `issues: write`, so creating
  vulnerability issues requires an upstream permissions fix.
- The `sbom` workflow runs on published GitHub releases and submits a source
  archive to Canonical's SBOM service. Set these repository variables to
  enable it: `SBOM_DEPARTMENT`, `SBOM_TEAM`, `SBOM_PRODUCT_NAME`, and
  `SBOM_NOTIFICATION_EMAIL`. The department and team must be accepted by the
   SBOM service. Also allow this repository to use the private
   `canonical/cs-github-actions` repository in GitHub Actions settings. Until
   all four variables are set, the release workflow is skipped.
