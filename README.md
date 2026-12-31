# couchduet

[한국어](README.ko.md) · [Illustrated drill](#a-retained-invoice-and-a-blocked-batch) · [Try locally](#delete-an-invoice-on-a) · [Interactive drill](https://fjvbn2003.github.io/duet-lab/tools.html?tool=couchduet) · [Wiki](https://github.com/fjvbn2003/couchduet/wiki) · [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [CI](https://github.com/fjvbn2003/couchduet/actions/workflows/ci.yml)

**Review a one-way CouchDB copy before it changes a single document.**

Two independent databases, one intentional direction. See exactly which
documents would move forward and which would remain on the standby.
Preserve revision IDs and attachments. A single conflict blocks the batch.
Useful for small, bounded databases with a quiet maintenance window.

[bin/couchduet](bin/couchduet) runs on Linux and macOS with Python 3.9+.
The CLI needs no packages, background worker or replication job stored in CouchDB.

## Delete an invoice on A

On `main`, choose **Code → Download ZIP** and open the extracted `couchduet-main` directory. From a clone, use the root of the same branch.

Run the real client against two temporary loopback HTTP fixtures. They simulate the CouchDB calls used in this example. No container or account is needed.

```sh
python3 -B tests/demo.py
```

Expected output

```text
Verified the same invoice revision on both local fixtures after copying.
After deletion on A, B received 0 further writes.
B kept invoice 43. check reported retained_docs.
```

The standby still has the original invoice. `check` exits 1 to flag that difference. Decide whether deletion must propagate before choosing this copy policy.

[See the experiment and alternatives](https://fjvbn2003.github.io/duet-lab/cases/couchduet.html) · [Two-VM trial](tests/two-guest.json)

### A retained invoice and a blocked batch

[![A has deleted the document. The reviewed copy retains one live document on B.](docs/recovery.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=couchduet&lang=en&step=1)

The local demo keeps invoice 43 on B. In the comparison below a conflicting edit to a different document also blocked a new document in the same batch. Check revisions and attachment contents for each document.

[Interactive walkthrough](https://fjvbn2003.github.io/duet-lab/flow.html?tool=couchduet&lang=en&step=1) · [Watch the GIF](https://fjvbn2003.github.io/duet-lab/animations/couchduet.gif) · [Recovery checklist](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions)

## Should the standby receive every revision?

Use the [built-in replicator](https://docs.couchdb.org/en/stable/replication/intro.html)
for ongoing changes or when an application needs to see divergent leaves.
Choose couchduet for a reviewed copy to a quiet standby where a known
conflict should stop unrelated writes before the transfer starts.

We repeated three steps on CouchDB 3.5.3. The same changes were made in
separate databases on the same two servers. We inspected the deletion
revision, read both live leaves with `open_revs=all` and queried the
unrelated document by ID. Native replication was one-shot, with no filter.

| Observation on B | Native replicator | couchduet |
| --- | --- | --- |
| Initial copy of two documents | Same revisions | Same revisions |
| Delete one on A and copy again | Deleted revision on B | Live document retained |
| Edit the other on both sides | Two live leaves | B's version kept, plan blocked |
| Add an unrelated document in that batch | Copied | Absent |

Run `make compare` on a disposable Docker host.
[Source](tests/compare_replicator.py) · [Observed versions and results](tests/replicator.json).
A blocking preflight cannot roll back changes after an interrupted write.
A retained document still counts as a difference.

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
| Conflict resolved on A by deleting the losing revision, B's leaf in A's ancestry | Copy the live leaf and the deleted leaves together |
| Two or more live leaves, divergent revisions, missing ancestry, a tombstone on B facing a live A, or same revision with different data | Block the entire batch |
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

### Resolve a conflict

Both sides edited `order-1`, and the plan is blocked. Back up both databases.
Keep clients stopped and choose the version to keep.

1. Copy B's version of this document to A. Send a one-shot
   [`_replicate`](https://docs.couchdb.org/en/stable/api/server/common.html#replicate)
   request to A with B as `source`, A as `target` and `"doc_ids": ["order-1"]`.
   A must be able to reach B for this step.
2. Read `GET /orders/order-1?conflicts=true` on A. It shows both revisions.
3. Delete the revision you do not keep, on A only, with
   `DELETE /orders/order-1?rev=LOSING_REVISION`.
4. Run a new `plan`. A listed revision after the first one is a deleted leaf.
   Review it and run `apply`.

Do not delete the losing revision on B. A tombstone on B that faces a live
document on A blocks the batch. If A and B deleted opposite versions, the plan
also stays blocked, because a copy would delete both.

## Verify B when A is unavailable

A successful comparison can miss data lost from both copies. Starting
with 0.2, every unblocked plan prints `standby_sha256` for the **expected
state of B after this batch**. Keep the hash, database URL, time and the
application checkpoint in an independent, protected record. Use `approval`
only for `apply`. Review a new plan after upgrading from 0.1. Test the
audit after the copy before accepting the new checkpoint.

Freeze changes on B and use only B's read credentials. You can run this
even if A has been powered down.

```sh
bin/couchduet audit "$dst" --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

The hash binds the normalized B URL, server UUID, purge sequence, document
IDs, leaf revisions, live content, attachments and existing standby
tombstones. Retained documents stay in scope. An A-only tombstone is
never copied. The [changes feed](https://docs.couchdb.org/en/stable/api/database/changes.html)
must provide at most one live leaf per ID. Deleted leaves are part of the
checkpoint. Design documents are not. Old revision history and the
database update sequence can differ after replication. They are excluded
from the checkpoint. Each scan separately checks for concurrent changes.

Require exit 0 and `verified: true`. A mismatch exits 1. An invalid or
incomplete scan can exit 1 without a report. Incorrect usage exits 2.
Preserve both histories and investigate before allowing writes. A match
does not cover later changes, server settings or authorization to promote.

The [two-guest trial](tests/two-guest.json) stopped A and read three
documents and two attachments from a separate archive database on B.
The audit rejected a divergent copy and then a new tombstone on the
archive. The two hosts communicated through WireGuard.

Why does the [Ubuntu run](tests/ubuntu/two-guest.json) show four attachments
in `check` and two in `audit`? Each `shop` database held two, and `check` counted
both databases. After stopping A we audited B’s separate `archive` copy. It held
two attachments. Deleting one document there caused the next audit to fail.

## The checks passed. Why did the order lookup fail?

In the [CouchDB 3.5.3 test](tests/integration.py) both servers held two ordinary documents.
`check`, `verify` and `audit` passed. One `not_copied` entry remained in `plan`.
It was the design document for the `by-value` index on A.

We requested the index with `use_index` and set `allow_fallback` to `false` in the
[Mango query](https://docs.couchdb.org/en/stable/api/database/find.html).

| When we ran the query | A | B |
| --- | --- | --- |
| After copying the documents | HTTP 200, one `order` | HTTP 400 |
| After installing the same index separately on B | HTTP 200, one `order` | HTTP 200, one `order` |

The same checkpoint still passed `audit`. Before switching traffic, check the required
indexes and views on B and run the application's queries with their original options.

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
- Any shard count works, including the CouchDB 3 default of two. The two
  databases can use different counts. Sequence tokens are opaque, so the
  tool compares only tokens returned by the same endpoint.
- Use single-node servers. In a three-node CouchDB 3.5.3 cluster, repeated
  reads of an idle database returned different tokens. The tool then refuses
  with `database changed during review`, or `apply` reports an expired review.
- The tool checks attachment digests against the stored bytes. For gzip it
  also bounds decompression and compares the result to the JSON payload.
  Logical content comparisons use SHA-256. MD5 is a CouchDB compatibility
  check. It cannot establish authenticity.
- Design documents hold indexes, views and validation functions. They are never
  copied. `plan` lists each one whose revision differs as `not_copied`. `check`
  stays healthy when they differ. Its text output says that they were not
  compared, and `--json` does not. `audit` ignores them. They count toward `--max-docs`.
  Deploy them on B separately and confirm them before a switchover.
- A validation function on B can reject some documents of a batch and accept
  the others. `apply` then fails. Correct the cause and review a new plan.
- Only ordinary documents with standard revision IDs are copied. Other
  unsupported IDs stop the scan. Local documents, security settings, users,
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

Use `main` for the local example. The [v0.1.0-rc.2 offline kit](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2) contains an earlier build of `couchduet`. Use the instructions inside that kit.

Two-node tools in the same series: [pgduet](https://github.com/fjvbn2003/pgduet) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet) (SQLite) · [natsduet](https://github.com/fjvbn2003/natsduet) (NATS JetStream) · [s3duet](https://github.com/fjvbn2003/s3duet) (S3) · [ociduet](https://github.com/fjvbn2003/ociduet) (OCI images) · [gitduet](https://github.com/fjvbn2003/gitduet) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab) compares them and ships the offline kit.

[Install and roll back](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.md) · [Report a problem or share a trial](https://github.com/fjvbn2003/couchduet/issues/new/choose) · [Branches](BRANCHING.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)
