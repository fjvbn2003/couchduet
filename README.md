# couchduet

[한국어](README.ko.md) · [CI](https://github.com/fjvbn2003/couchduet/actions/workflows/ci.yml) · [Two-VM trial](tests/two-guest.json) · [Contribute](CONTRIBUTING.md) · [Branches](BRANCHING.md) · [Security](SECURITY.md)

**Review a one-way CouchDB copy before it changes a single document.**

Two independent databases, one intentional direction. See exactly which
documents would move forward and which would remain on the standby.
Preserve revision IDs and attachments. A single conflict blocks the batch.
Useful for small, bounded databases with a quiet maintenance window.

[bin/couchduet](bin/couchduet) runs on Linux and macOS with Python 3.9+.
The CLI needs no packages, background worker or replication job stored in CouchDB.

## See the failure cases locally

```sh
make lint test
make integration
```

The second command launches two disposable, loopback-only CouchDB servers
using Docker or `RUNTIME=podman`. It creates a Unicode ID with a slash, a
compressed receipt and a binary attachment. The trial moves a reviewed
revision, restores a clean pair, deletes on A and introduces two kinds of
conflict. It checks B after each refused write. See the [same drill across
two KubeVirt guests](tests/two-guest.json).

## Operating a pair

Use existing application databases on separate CouchDB 3 servers. Both
must report distinct server UUIDs. Keep a tested backup and stop all client
writes, purges and other replication before the maintenance window.

```sh
src=https://couch-a.example.org/orders
dst=https://couch-b.example.org/orders
bin/couchduet plan "$src" "$dst"
```

| State | Action |
| --- | --- |
| New live document on A | Create at the same revision |
| B's leaf is in A's supplied ancestry | Advance along the existing branch |
| Same revision and application body, including attachments | Leave it alone |
| Missing or deleted on A, live on B | Retain B's version and report drift |
| Multiple leaves, divergent revisions, missing ancestry, a tombstone on B facing a live A, or same revision with different data | Block the entire batch |
| Neither side has a live document | Ignore deletion history |

Choose which data to preserve before approving. Plans include IDs and revision
tokens. Protect them. `--json` gives machine-readable output. A blocked plan
has no approval hash. Copy the full approved hash into `REVIEWED_PLAN` only
after checking that competing writers are fenced.

```sh
bin/couchduet apply "$src" "$dst" --quiesced --approve "$REVIEWED_PLAN"
bin/couchduet verify "$src" "$dst"
bin/couchduet check "$src" "$dst" --json
```

`--quiesced` records an operator assertion for this invocation. It cannot
stop other writers. `apply` rechecks UUIDs, database sequence tokens, leaves,
ancestry and body hashes. It submits a single [replication-style batch](https://docs.couchdb.org/en/stable/replication/protocol.html)
with `new_edits=false`, checks the response and reads the target back.
[Bulk writes](https://docs.couchdb.org/en/stable/api/database/bulk-api.html)
can partly succeed. A competing write can create another leaf. If anything
fails, keep traffic stopped, preserve both databases, inspect a fresh plan
and resolve conflicts in the application. Never treat a timeout as authorization
to switch traffic. The command does not promote a node.

## Verification and limits

- `check` and `verify` compare **live** documents and require equality,
  including retained copies. A successful `apply` can leave retained
  documents, which still cause monitoring to report drift.
- `check --prometheus` uses bounded labels. It never prints IDs or bodies.
  Exit 0 means success, 1 indicates drift, conflict or operation failure,
  and 2 means invalid usage or configuration.
- Each scan reads all current leaves through [the changes feed](https://docs.couchdb.org/en/stable/api/database/changes.html)
  and rechecks sequence tokens. The default budget per database is 1,000
  IDs including tombstones and 8 MiB of document JSON including base64 data.
  Use `--max-docs`, `--max-bytes`, `--page-size` (default 100) and
  `--timeout` (default 300 seconds for the command). Allow several times
  this memory and extra bandwidth for checks before and after a write.
- The tool checks attachment digests against the stored bytes. For gzip it
  also bounds decompression and compares the result to the JSON payload.
  Logical content comparisons use SHA-256. MD5 is a CouchDB compatibility
  check. It cannot establish authenticity.
- Only ordinary documents with standard revision IDs are supported. Design
  documents stop the scan. Local documents, security settings, users,
  historical bodies, purge history and complete deletion history are outside
  this copy. Compacted ancestry can require manual reconciliation.
  Keep an independent database backup.

Use separate short-lived credentials in `COUCHDUET_A_USER` and
`COUCHDUET_A_PASSWORD`, and similarly for B, or use `COUCHDUET_A_TOKEN`
and `COUCHDUET_B_TOKEN` for configured bearer authentication. Allow reads
on both and grant write access on B only for approved operations. Never
put credentials in URLs. HTTPS uses system roots or the PEM bundle given
with `--ca-file`. Only literal loopback permits HTTP without `--allow-http`.
The latter is for isolated tests and sends credentials in cleartext.
