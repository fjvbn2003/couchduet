# Changelog

All notable changes to couchduet are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, any release may change commands, options or output.

## [Unreleased]

- `tests/demo.py` runs a short local example with synthetic data, in English
  or Korean. The offline tests check its command and output against both READMEs.
- `make compare` runs reviewed changes beside the CouchDB replicator. The
  observations are in [tests/replicator.json](tests/replicator.json).

## 0.2.0 (2026-12-15)

- Add `audit`, which checks the standby database alone against a saved
  checkpoint.
- `plan` reports that checkpoint as `standby_sha256`. It binds the target URL,
  database UUID, purge sequence and the leaf of every document.
- `apply` fails if the resulting database differs from that checkpoint.

## 0.1.0 (2026-12-15)

- `plan`, `apply`, `verify` and `check` for a one-way copy between two CouchDB
  databases that preserves revisions and attachments.

Versions 0.1.0 and 0.2.0 were set in the source on these dates. Neither
has a Git tag. `couchduet --version` reports the version of a checkout.
