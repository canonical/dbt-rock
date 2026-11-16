# dbt rock

This rock packages dbt Core 1.12.7 and the six official dbt-labs adapters:
PostgreSQL, Snowflake, BigQuery, Redshift, Athena, and Spark.

## Build and test

Install Rockcraft, Docker, and Spread, then run:

```bash
rockcraft pack
rockcraft test
```

The Spread integration suite tests the packed rock against a PostgreSQL
container. See [TESTING.md](TESTING.md) for individual task commands. Pinned
package versions are listed in [rockcraft.yaml](rockcraft.yaml) and updated
through Renovate pull requests.

## CI/CD

GitHub Actions runs the Canonical Rock pipeline on pushes to `main`, pull
requests targeting `main`, and `v*` tags. It builds and tests the rock.
Non-Pro images publish to GHCR; Canonical does not publish Pro-enabled images
to GHCR for public repositories. Reposcan scans the source and workflows;
Canonical's SBOM action submits the source archive for SBOM generation on
published GitHub releases. Configure the SBOM repository variables described
in [TESTING.md](TESTING.md) before publishing a release.

The rock pipeline also builds Pro-enabled variants with `esm-apps` and
`esm-infra`; configure the required Pro secrets described in
[TESTING.md](TESTING.md).