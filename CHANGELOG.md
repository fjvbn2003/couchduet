# Changelog

All notable changes to couchduet are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the version
numbers follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
While the version is 0.x, any release may change commands, options or output.

## [Unreleased]

- Copy a document whose conflict was resolved on A by deleting the losing
  revision. The deleted leaf stayed in the changes feed, and `plan`, `apply`,
  `verify`, `check` and `audit` treated it as an open conflict for good. The
  live leaf and the deleted leaves are now copied in one batch. Two live
  leaves still block it.
- Accept databases with design documents. One index or view stopped every
  command, also after its deletion. Design documents are listed as
  `not_copied` in the plan and are left out of `verify`, `check`, `audit` and
  `standby_sha256`. `verify` and the text output of `check` say so.
  JSON reports keep the same fields and metrics.
- Name an unsupported document or attachment ID in the error.
- Saved `standby_sha256` values remain valid. Replace the executable.
- Fix every command on databases with more than one shard, including those
  created with the CouchDB 3 default of two. `plan`, `apply`, `verify` and
  `audit` stopped with `incomplete or unstable changes feed`, and `check`
  reported `source_invalid` or `target_invalid` on healthy, idle databases.
  The scan compared two opaque sequence tokens from different endpoints. It
  still requires the full document count and an unchanged database.
  Replace the executable. Saved `standby_sha256` values remain valid.
- State that both servers must be single-node. A multi-node cluster can return
  different sequence tokens for an idle database, which stops the scan.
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
