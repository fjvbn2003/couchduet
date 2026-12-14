"""A disposable pair with compressed attachments, concurrent changes and tombstones."""

import base64
import http.client
import json
import secrets
import time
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


def exercise(a, b, seed):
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
        request("PUT", "/shop?q=1&n=1", code=201)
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
    return dict(
        version=info["version"],
        verified=clean,
        conflicted=final,
        stale_plan_no_writes=True,
        retained_after_delete=True,
        exact_original_and_advanced_revision=True,
        attachment_bytes_verified=len(base64.b64decode(text)) + len(base64.b64decode(data)),
        unrelated_create_blocked=True,
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("do not run with optimized Python")
    seed = secrets.token_hex(24)
    with instance(*settings(seed, "a")) as a, instance(*settings(seed, "b")) as b:
        print(json.dumps(exercise(a, b, seed), sort_keys=True))
