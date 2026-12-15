"""Exercise CouchDB's one-shot replicator and couchduet on the same changes."""

import http.client
import json
import os
import re
import secrets
import shutil
import subprocess
import time
from contextlib import contextmanager

from integration import api, settings
from runtime import IMAGE, command, instance, report


def network_id(records, name):
    if isinstance(records, list) and len(records) == 1 and isinstance(records[0], dict):
        row = {key.lower(): value for key, value in records[0].items()}
        labels = row.get("labels")
        identity = row.get("id")
        if (
            row.get("name") == name
            and isinstance(labels, dict)
            and labels.get("couchduet.trial") == name
            and isinstance(identity, str)
            and re.fullmatch(r"[0-9a-f]{64}", identity)
        ):
            return identity
    raise RuntimeError("cannot confirm ownership of the disposable network")


@contextmanager
def bridge():
    rt = os.getenv("RUNTIME") or ("docker" if shutil.which("docker") else "podman")
    if rt not in ("docker", "podman"):
        raise RuntimeError("expected docker or podman")
    name = "couchduet-compare-" + secrets.token_hex(8)

    def run(*args):
        return subprocess.check_output([rt, "network", *args], timeout=40, text=True)

    run("create", "--label", "couchduet.trial=" + name, name)
    identity = network_id(json.loads(run("inspect", name)), name)
    try:
        yield name
    finally:
        run("rm", identity)


def validated(response, total):
    # The first history row is the newest checkpoint. CouchDB 3.5 carries
    # the cumulative count for this one-shot replication ID across calls.
    history = response.get("history")
    if response.get("ok") is True and isinstance(history, list) and history:
        run = history[0]
        if (
            isinstance(run, dict)
            and type(run.get("docs_written")) is int
            and type(run.get("doc_write_failures")) is int
            and run["docs_written"] == total
            and run["doc_write_failures"] == 0
        ):
            return
    raise RuntimeError("unexpected replication receipt")


def exercise(a, b, seed):
    env, endpoints = {}, []
    for name, addr in (("a", a), ("b", b)):
        req = api(addr, seed + name)
        for _ in range(120):
            try:
                info = req("GET", "/")
                break
            except (OSError, http.client.HTTPException, RuntimeError):
                time.sleep(0.2)
        else:
            raise RuntimeError("CouchDB did not start")
        endpoints.append(req)
        req("PUT", "/_users?q=1&n=1", code=201)
        req("PUT", "/_replicator?q=1&n=1", code=201)
        env["COUCHDUET_" + name.upper() + "_USER"] = "fixture"
        env["COUCHDUET_" + name.upper() + "_PASSWORD"] = seed + name
    src, dst = endpoints

    def replicate(total):
        params = {
            role: {
                "url": f"http://node-{side}:5984/native/",
                "auth": {"basic": {"username": "fixture", "password": seed + side}},
            }
            for role, side in (("source", "a"), ("target", "b"))
        }
        validated(src("POST", "/_replicate", params), total)

    args = ["http://" + a + "/reviewed", "http://" + b + "/reviewed", "--allow-http"]

    def plan(code=0):
        return report("plan", *args, env=env, status=code)

    def apply(plan, code=0):
        command("apply", *args, "--quiesced", "--approve", plan["approval"], env=env, status=code)

    results = {}
    for db in ("native", "reviewed"):
        for req in endpoints:
            req("PUT", f"/{db}?q=1&n=1", code=201)
        removed = f"/{db}/receipt"
        changed = f"/{db}/order"
        addition = f"/{db}/other"
        deleted = src("PUT", removed, {"state": "keep"}, 201)["rev"]
        first = src("PUT", changed, {"state": "open"}, 201)["rev"]
        if db == "native":
            replicate(2)
        else:
            apply(plan())
        assert dst("GET", removed)["_rev"] == deleted
        assert dst("GET", changed)["_rev"] == first
        deletion = src("DELETE", removed + "?rev=" + deleted)["rev"]
        if db == "native":
            replicate(3)
            assert dst("GET", removed, code=404)["reason"] == "deleted"
            tombstone = dst("GET", removed + "?rev=" + deletion)
            assert tombstone["_deleted"] and tombstone["_rev"] == deletion
        else:
            keep = plan()
            assert keep["metrics"]["retained_docs"] == 1
            apply(keep)
            assert dst("GET", removed)["_rev"] == deleted
        left = src("PUT", changed, {"_rev": first, "state": "a"}, 201)["rev"]
        right = dst("PUT", changed, {"_rev": first, "state": "b"}, 201)["rev"]
        added = src("PUT", addition, {"state": "new"}, 201)["rev"]
        if db == "native":
            replicate(5)
            assert dst("GET", addition)["_rev"] == added
        else:
            conflict = plan(1)
            assert conflict["blocked"] and conflict["metrics"]["conflicts"] == 1
            assert conflict["metrics"]["pending_docs"] == 1 and "approval" not in conflict
            apply(keep, 1)
            dst("GET", addition, code=404)
        # CouchDB's visible winner alone does not show all live leaves.
        leaves = dst("GET", changed + "?open_revs=all")
        versions = {item["ok"]["_rev"]: item["ok"]["state"] for item in leaves}
        assert versions == ({left: "a", right: "b"} if db == "native" else {right: "b"})
        results[db] = dict(
            delete_propagated=db == "native",
            unrelated_document_added=db == "native",
            live_revisions=len(leaves),
            initial_revision_matched=True,
        )
    return dict(schema=1, image=IMAGE, couchdb=info["version"], results=results)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Do not use optimized Python")
    seed = secrets.token_hex(24)
    with bridge() as network:

        def node(side):
            opts, entry, env = settings(seed, side)
            return instance([*opts, "--network", network, "--network-alias", "node-" + side], entry, env)

        with node("a") as a, node("b") as b:
            print(json.dumps(exercise(a, b, seed), sort_keys=True, indent=2))
