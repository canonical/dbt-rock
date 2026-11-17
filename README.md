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

GitHub Actions builds and tests a non-Pro rock for pull requests targeting
`main`, without publishing it. Pushes to
`main`, `v*` tags, and manual runs use the Canonical Rock pipeline to build
Ubuntu Pro images; these runs require the Pro secrets described in
[TESTING.md](TESTING.md). Canonical does not publish Pro-enabled images to
GHCR for public repositories. Reposcan scans the source and workflows;
Canonical's SBOM action submits the source archive for SBOM generation on
published GitHub releases. Configure the SBOM repository variables described
in [TESTING.md](TESTING.md) before publishing a release.