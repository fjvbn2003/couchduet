"""A disposable pair with compressed attachments, concurrent changes and tombstones."""

import base64
import http.client
import json
import secrets
import time
from contextlib import ExitStack
from urllib.parse import quote

from runtime import command, instance, report


def settings(seed, side):
    return [], [], dict(COUCHDB_USER="fixture", COUCHDB_PASSWORD=seed + side)


def api(addr, password):
    token = base64.b64encode(("fixture:" + password).encode()).decode()
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": "Basic " + token,
    }

    def call(method, path, value=None, code=200):
        conn = http.client.HTTPConnection(addr, timeout=10)
        try:
            conn.request(
                method,
                path,
                body=json.dumps(value).encode() if value is not None else None,
                headers=headers,
            )
            with conn.getresponse() as reply:
                if reply.status != code:
                    raise RuntimeError("unexpected HTTP %d on %s" % (reply.status, method))
                return json.loads(reply.read())
        finally:
            conn.close()

    return call


def resolve_partition(src, dst, args, env):
    """Edit one document on both sides, keep A's version and copy again. Add an index on A."""
    for request in (src, dst):
        request("PUT", "/partition", code=201)
    args = [x.replace("/shop", "/partition") for x in args]

    def copy():
        p = report("plan", *args, env=env)
        command("apply", *args, "--quiesced", "--approve", p["approval"], env=env)
        return p

    base = src("PUT", "/partition/order", {"value": 1}, 201)["rev"]
    copy()
    kept = src("PUT", "/partition/order", {"value": "A", "_rev": base}, 201)["rev"]
    lost = dst("PUT", "/partition/order", {"value": "B", "_rev": base}, 201)["rev"]
    assert report("plan", *args, env=env, status=1)["blocked"]
    # README copies the losing document with the replicator. This request does the same.
    other = dst("GET", "/partition/order?revs=true")
    src("POST", "/partition/_bulk_docs", {"new_edits": False, "docs": [other]}, 201)
    assert report("plan", *args, env=env, status=1)["blocked"]
    src("DELETE", "/partition/order?rev=" + lost)
    index = src("POST", "/partition/_index", {"index": {"fields": ["value"]}, "name": "by-value"})
    src("PUT", "/partition/later", {"value": 2}, 201)
    p = copy()
    assert [x["action"] for x in p["changes"]] == ["create", "advance", "not_copied"]
    assert p["changes"][2]["id"] == index["id"]
    leaves = [r("GET", "/partition/order?deleted_conflicts=true") for r in (src, dst)]
    assert leaves[0] == leaves[1] and leaves[1]["_rev"] == kept and leaves[1]["_deleted_conflicts"]
    dst("GET", "/partition/" + index["id"], code=404)
    command("verify", *args, env=env)
    assert report("check", *args, env=env)["healthy"]
    audit = ["audit", args[1], "--allow-http", "--expect-sha256", p["standby_sha256"]]
    assert report(*audit, env=env)["verified"]

    # The application's query requires the specific index. It cannot fall back to a scan.
    query = {
        "selector": {"value": {"$eq": "A"}},
        "fields": ["_id"],
        "use_index": [index["id"], "by-value"],
        "allow_fallback": False,
    }
    expected = [{"_id": "order"}]
    assert src("POST", "/partition/_find", query)["docs"] == expected
    refused = dst("POST", "/partition/_find", query, code=400)
    assert refused.get("error")
    # Install the same fixture index explicitly. The document checkpoint is unchanged.
    installed = dst("POST", "/partition/_index", {"index": {"fields": ["value"]}, "name": "by-value"})
    assert installed["id"] == index["id"]
    assert dst("POST", "/partition/_find", query)["docs"] == expected
    assert report(*audit, env=env)["verified"]


def exercise(a, b, seed, *, stop_source=None):
    env = {}
    endpoints = []
    for side, addr in (("a", a), ("b", b)):
        prefix = "COUCHDUET_" + side.upper() + "_"
        env[prefix + "USER"] = "fixture"
        env[prefix + "PASSWORD"] = seed + side
        request = api(addr, seed + side)
        endpoints.append(request)
        for _ in range(150):
            try:
                info = request("GET", "/")
                break
            except (OSError, http.client.HTTPException, RuntimeError):
                time.sleep(0.2)
        else:
            raise RuntimeError("CouchDB did not start")
        # Keep the server's default shard count, as an ordinary PUT does.
        request("PUT", "/shop", code=201)
        assert request("GET", "/shop")["cluster"]["q"] > 1
    src, dst = endpoints
    name = "invoice/배송 #1"
    path = "/shop/" + quote(name, safe="")
    text = base64.b64encode(b"delivery receipt\n" * 500).decode()
    data = base64.b64encode(bytes(range(256))).decode()
    attachment = {
        "receipt.txt": {"content_type": "text/plain", "data": text},
        "receipt.bin": {"content_type": "application/octet-stream", "data": data},
    }
    first = src("PUT", path, {"value": 1, "_attachments": attachment}, 201)
    src("PUT", "/shop/second", {"key": 1}, 201)
    args = ["http://" + a + "/shop", "http://" + b + "/shop", "--allow-http", "--page-size", "1"]

    resolve_partition(src, dst, args, env)

    def plan(status=0):
        return report("plan", *args, env=env, status=status)

    def apply(p, status=0):
        return command("apply", *args, "--quiesced", "--approve", p["approval"], env=env, status=status)

    stale = plan()
    src("PUT", "/shop/new", {"key": 2}, 201)
    apply(stale, 1)
    assert dst("GET", "/shop")["doc_count"] == 0
    p = plan()
    assert p["metrics"]["pending_docs"] == 3 and p["metrics"]["attachments"] == 2
    apply(p)
    restored = dst("GET", path + "?attachments=true")
    assert restored["_rev"] == first["rev"]
    assert restored["_attachments"]["receipt.txt"]["data"] == text
    assert restored["_attachments"]["receipt.bin"]["data"] == data
    update = src("PUT", path, {"value": 2, "_attachments": attachment, "_rev": first["rev"]}, 201)
    change = plan()
    assert [x["action"] for x in change["changes"]] == ["advance"]
    apply(change)
    assert dst("GET", path)["_rev"] == update["rev"]
    command("verify", *args, env=env)
    clean = report("check", *args, env=env)
    assert clean["healthy"] and plan()["changes"] == []
    # Keep a separate copy on the same B host for the source-loss drill.
    dst("PUT", "/archive?q=1&n=1", code=201)
    archive = [args[0], "http://" + b + "/archive", "--allow-http"]
    intended = report("plan", *archive, env=env)
    command("apply", *archive, "--approve", intended["approval"], "--quiesced", env=env)
    assert report("plan", *archive, env=env)["standby_sha256"] == intended["standby_sha256"]
    old = src("GET", "/shop/second")
    src("DELETE", "/shop/second?rev=" + old["_rev"])
    retained = plan()
    assert retained["metrics"]["retained_docs"] == 1
    apply(retained)
    assert dst("GET", "/shop/second") == old
    src("PUT", path, {"value": "A", "_rev": update["rev"]}, 201)
    dst("PUT", path, {"value": "B", "_rev": update["rev"]}, 201)
    src("PUT", "/shop/would-copy", {"other": True}, 201)
    blocked = plan(1)
    assert blocked["blocked"] and blocked["metrics"]["conflicts"] == 1
    apply(retained, 1)
    dst("GET", "/shop/would-copy", code=404)
    assert dst("GET", path)["value"] == "B"
    # Manufacture two real source leaves and verify all are considered.
    sibling = dict(_id="new", _rev="1-" + "e" * 32, key=42, _revisions={"start": 1, "ids": ["e" * 32]})
    src("POST", "/shop/_bulk_docs", {"new_edits": False, "docs": [sibling]}, 201)
    final = report("check", *args, env=env, status=1)
    assert final["metrics"]["conflicts"] == 2 and "conflicts" in final["reasons"]
    assert "standby_sha256" not in blocked
    assert retained["standby_sha256"] == change["standby_sha256"]
    if stop_source:
        stop_source()
    standby = {k: v for k, v in env.items() if k.startswith("COUCHDUET_B_")}

    def audit(database, digest, status=0):
        return report(
            "audit",
            database,
            "--expect-sha256",
            digest,
            "--allow-http",
            "--page-size",
            "1",
            env=standby,
            status=status,
        )

    # B's shop database diverged during the conflict test. Its old approval cannot match.
    assert not audit(args[1], retained["standby_sha256"], 1)["verified"]
    digest = intended["standby_sha256"]
    receipt = audit(archive[1], digest)
    assert receipt["verified"] and receipt["metrics"] == dict(documents=3, attachments=2, tombstones=0)
    second = dst("GET", "/archive/second")
    dst("DELETE", "/archive/second?rev=" + second["_rev"])
    changed = audit(archive[1], digest, 1)
    assert not changed["verified"] and changed["metrics"]["tombstones"] == 1
    return dict(
        audit_without_source=receipt,
        source_stopped=bool(stop_source),
        changed_revision_rejected=True,
        new_tombstone_rejected=True,
        version=info["version"],
        verified=clean,
        conflicted=final,
        stale_plan_no_writes=True,
        retained_after_delete=True,
        exact_original_and_advanced_revision=True,
        attachment_bytes_verified=len(base64.b64decode(text)) + len(base64.b64decode(data)),
        unrelated_create_blocked=True,
        resolved_conflict_copied=True,
        design_docs_not_copied=True,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("do not run with optimized Python")
    seed = secrets.token_hex(24)
    with instance(*settings(seed, "b")) as b, ExitStack() as source:
        a = source.enter_context(instance(*settings(seed, "a")))
        print(json.dumps(exercise(a, b, seed, stop_source=source.close), sort_keys=True))
