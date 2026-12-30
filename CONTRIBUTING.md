# Contributing to couchduet

[한국어](CONTRIBUTING.ko.md) · [Branches and releases](BRANCHING.md) · [Security](SECURITY.md)

A has a new document called `another`. Meanwhile, both sites edited `invoice`
independently. If the copy creates `another` on B, you have a useful regression
to report.

## Check the document outside the conflict

Run the [revision tests](tests/test_revisions.py) on Linux or macOS with
Python 3.9+. These tests run without CouchDB.

```sh
python3 -B -m unittest discover -s tests -p test_revisions.py -k test_divergent_documents -k test_missing_ancestry
```

When the two histories of `invoice` diverge, the plan must withhold approval.
Check that B saw zero writes, including writes for `another`. The second test
checks that a truncated revision history cannot establish ancestry.

## Why does the attachment count fall from four to two?

The [runtime helper](tests/runtime.py) starts two CouchDB containers from a
pinned image, binds each to its own loopback port and removes them by ID on exit.
Use a local Docker engine or substitute `podman` for `docker`.

```sh
RUNTIME=docker make integration
```

Read the last JSON line of the [integration test](tests/integration.py).

- `verified.metrics.attachments` is 4. We read two attachments on A and two on B.
- After A stops, `audit_without_source.metrics.attachments` is 2. This check
  reads one archive database on B. Look for three documents there too.
- Deleting one document leaves a tombstone. The earlier approval must fail
  the audit. Look for `new_tombstone_rejected` set to `true`.

When comparing with [the two-VM counts](https://fjvbn2003.github.io/duet-lab/cases/couchduet.html#ubuntu),
record which databases you read at each step.

## Start with a small reproduction

1. Check the [issues](https://github.com/fjvbn2003/couchduet/issues) for related work.
   Include the command, versions, expected behavior and the smallest
   synthetic fixture that demonstrates the problem.
2. Fork the project and create a short-lived branch from current `main`.
3. For a bug, show the failing case before the fix and run the full checks
   after the change.
4. Open a focused pull request against `main`. Describe the risk to existing
   data, test output, compatibility and how an operator can roll back.
   Drafts are welcome for early feedback.

### Other local tests

```sh
make lint test
```

`tests/test_demo.py` runs the local example with an empty home directory and
checks what readers see in [English](README.md) and [Korean](README.ko.md).
If behavior changes, run `python3 -B tests/demo.py` and `python3 -B tests/demo.py --lang ko`.
Explain the new result in both guides. Keep real addresses and credentials out of examples.

## Safety and review

Keep exactly two service endpoints. A third host may observe a test.
A failed probe must never promote, replace, redirect or delete a writer.
Show both refused and successful operations when changing recovery behavior.
Cover a retry after interruption and preserve both originals on uncertainty.
Redact identifiers, secrets, local paths and private network details from
public output. Use [private reporting](SECURITY.md) for vulnerabilities.
