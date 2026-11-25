# Security Policy

## Reporting a vulnerability

Please do **not** open public GitHub issues for security vulnerabilities.

Report vulnerabilities privately using [GitHub Private Vulnerability
Reporting](https://github.com/canonical/dbt-rock/security/advisories/new).
Include a description of the issue, reproduction steps, affected versions or
tags, and any known mitigations.

We aim to acknowledge vulnerability reports within 3 business days.

## Supported versions

Security updates are provided for:

- The latest published stable release series on GHCR (`ghcr.io/canonical/dbt-rock/dbt`)
- The `edge` image built from `main` (rebuilt weekly with Ubuntu 26.04 and ESM
  security updates)

Older releases and pre-release `*-dev*` tags are not maintained once superseded.
