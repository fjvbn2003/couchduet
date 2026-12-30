"""Exercise the HTTP contract without connecting to a real database."""

import base64
import gzip
import hashlib
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from runtime import command, report


def revision(name="invoice", value="one", history="a", start=None, **opts):
    start = start or len(history)
    ids = [char * 32 for char in history]
    return {
        "_id": name,
        "value": value,
        "_rev": str(start) + "-" + ids[0],
        "_revisions": {"start": start, "ids": ids},
        **opts,
    }


def attachment(data, compressed=None):
    stored = data if compressed is None else compressed
    props = dict(
        content_type="text/plain",
        revpos=1,
        data=base64.b64encode(data).decode(),
        digest="md5-" + base64.b64encode(hashlib.md5(stored, usedforsecurity=False).digest()).decode(),
    )
    if compressed is not None:
        props.update(encoding="gzip", encoded_length=len(compressed))
    return {"file": props}


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, content, status=200, compressed=False):
        raw = content if compressed else json.dumps(content).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream" if compressed else "application/json")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        s = self.server
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            self.send({"uuid": s.uuid, "version": "3.5.3"})
        elif u.path == "/shop":
            s.reads += 1
            deleted = sum(d.get("_deleted") is True for d in s.docs.values())
            self.send(
                {
                    "db_name": "shop",
                    "doc_count": len(s.docs) - deleted,
                    "doc_del_count": deleted,
                    "purge_seq": "0-token",
                    "update_seq": "%d-token" % (len(s.docs) + (s.reads if s.moving else 0)),
                }
            )
        elif u.path == "/shop/_changes":
            if q.get("style") != ["all_docs"]:
                return self.send({}, 400)
            first = int(q["since"][0].split("-")[0])
            page = sorted(s.docs)[first : first + int(q["limit"][0])]
            rows = []
            for key in page:
                row = dict(id=key, changes=[dict(rev=s.docs[key]["_rev"])])
                row["changes"] += s.conflicts.get(key, [])
                row["changes"] += [dict(rev=x["_rev"]) for x in s.leaves.get(key, [])]
                if s.docs[key].get("_deleted") is True:
                    row["deleted"] = True
                rows.append(row)
            last = first + len(rows)
            if s.stall:
                rows, last = [], 0
            pending = len(s.docs) - last
            if s.short:
                rows, pending = rows[:-1], 0
            # Several shards. This endpoint lists them in another order than GET /shop.
            suffix = "-reordered" if s.sharded else "-token"
            self.send({"results": rows, "last_seq": str(last) + suffix, "pending": pending})
        elif u.path.endswith("/file"):
            self.send(s.compressed, compressed=True)
        else:
            key = unquote(u.path[len("/shop/") :])
            if key not in s.docs:
                return self.send({}, 404)
            s.doc_reads += 1
            doc = s.docs[key]
            extra = s.leaves.get(key, [])
            if q.get("conflicts") == ["true"] and q.get("deleted_conflicts") == ["true"]:
                live = [x["_rev"] for x in extra if "_deleted" not in x]
                live += [x["rev"] for x in s.conflicts.get(key, [])]
                gone = [x["_rev"] for x in extra if "_deleted" in x]
                lists = dict(_conflicts=live, _deleted_conflicts=gone)
                fields = {k: v for k, v in doc.items() if k != "_revisions"}
                return self.send({**fields, **{k: v for k, v in lists.items() if v}})
            doc = next((x for x in extra if q.get("rev") == [x["_rev"]]), doc)
            if (
                q.get("rev") != [doc["_rev"]]
                or q.get("revs") != ["true"]
                or q.get("attachments") != ["true"]
            ):
                return self.send({}, 400)
            self.send(doc)

    def do_POST(self):
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.writes.append((self.path, body))
        if self.path != "/shop/_bulk_docs" or body["new_edits"] is not False:
            return self.send({}, 400)
        if s.failure == "denied":
            return self.send([{"id": "sensitive", "error": "forbidden"}], 201)
        for doc in body["docs"]:
            if s.failure != "dropped":
                s.store(doc)
        self.send([], 201)


def ancestry(doc):
    start = doc["_revisions"]["start"]
    return ["%d-%s" % (start - i, x) for i, x in enumerate(doc["_revisions"]["ids"])]


class Peer(ThreadingHTTPServer):
    def store(self, doc):
        """Keep the leaves of a revision tree. A live leaf wins over a deleted one."""
        key = doc["_id"]
        held = [self.docs[key]] if key in self.docs else []
        held += [x for x in self.leaves.pop(key, []) if x["_rev"] != doc["_rev"]]
        if any(doc["_rev"] in ancestry(x)[1:] for x in held):
            keep = held
        else:
            keep = [x for x in held if x["_rev"] not in ancestry(doc)] + [doc]
        keep.sort(key=lambda x: ("_deleted" not in x, x["_rev"]), reverse=True)
        self.docs[key] = keep[0]
        if keep[1:]:
            self.leaves[key] = keep[1:]


def start_peer(on_cleanup, letter):
    r = Peer(("127.0.0.1", 0), Fixture)
    r.uuid = letter * 32
    r.reads = r.doc_reads = 0
    r.conflicts = {}
    r.leaves = {}
    r.writes = []
    r.moving = r.stall = r.sharded = r.short = False
    r.failure = ""
    r.docs = {}
    r.url = "http://127.0.0.1:%d/shop" % r.server_port
    on_cleanup(r.server_close)
    threading.Thread(target=r.serve_forever, args=(0.01,), daemon=True).start()
    on_cleanup(r.shutdown)
    return r


class Revisions(unittest.TestCase):
    def setUp(self):
        self.a, self.b = start_peer(self.addCleanup, "a"), start_peer(self.addCleanup, "b")
        self.a.docs["invoice"] = revision()
        self.args = [self.a.url, self.b.url]

    def plan(self, status=0, *opts):
        return report("plan", *self.args, *opts, status=status)

    def apply(self, plan, status=0):
        command("apply", *self.args, "--approve", plan, "--quiesced", status=status)

    def test_create_and_advance_preserve_revision_ids(self):
        plan = self.plan()
        self.assertEqual(plan["changes"][0]["action"], "create")
        self.apply(plan["approval"])
        self.assertEqual(self.a.docs, self.b.docs)
        self.a.docs["invoice"] = revision(value="two", history="ba")
        plan = self.plan()
        self.assertEqual(plan["changes"][0]["action"], "advance")
        self.apply(plan["approval"])
        self.assertEqual(self.a.docs, self.b.docs)
        self.assertEqual(self.a.writes, [])
        self.assertEqual(len(self.b.writes), 2)
        self.assertTrue(report("check", *self.args)["healthy"])
        command("verify", *self.args)

    def test_bodies_are_not_in_the_plan_or_monitoring(self):
        self.a.docs["invoice"]["value"] = "private-body"
        self.assertNotIn("private-body", json.dumps(self.plan()))
        r = report("check", *self.args, status=1)
        self.assertEqual(r["reasons"], ["pending_changes"])
        self.assertNotIn("invoice", json.dumps(r))
        m = command("check", *self.args, "--prometheus", status=1)
        self.assertIn("couchduet_healthy 0", m)
        self.assertNotIn("invoice", m)
        self.assertEqual(self.a.writes + self.b.writes, [])

    def test_divergent_documents_block_the_whole_batch(self):
        self.a.docs["another"] = revision("another")
        self.b.docs["invoice"] = revision(history="bc")
        plan = self.plan(1)
        self.assertTrue(plan["blocked"])
        self.assertNotIn("approval", plan)
        self.apply("0" * 64, 1)
        self.assertEqual(self.b.writes, [])
        self.assertIn("conflicts", report("check", *self.args, status=1)["reasons"])

    def test_same_id_and_revision_with_different_content_is_a_conflict(self):
        self.b.docs["invoice"] = revision(value="changed")
        self.assertTrue(self.plan(1)["blocked"])
        command("verify", *self.args, status=1)

    def test_missing_ancestry_is_not_assumed(self):
        self.b.docs["invoice"] = revision()
        self.a.docs["invoice"] = revision(history="b", start=2)
        self.assertTrue(self.plan(1)["blocked"])
        self.assertEqual(self.b.writes, [])

    def test_retention_never_propagates_a_delete(self):
        self.a.docs["invoice"] = revision(history="ba", _deleted=True)
        self.b.docs["invoice"] = revision()
        self.b.docs["other"] = revision("other")
        p = self.plan()
        self.assertEqual(p["metrics"]["retained_docs"], 2)
        self.apply(p["approval"])
        self.assertEqual(self.b.writes, [])
        self.assertEqual(report("check", *self.args, status=1)["reasons"], ["retained_docs"])

    def test_standby_tombstone_cannot_be_resurrected(self):
        self.b.docs["invoice"] = revision(history="ba", _deleted=True)
        self.assertTrue(self.plan(1)["blocked"])
        self.assertEqual(self.b.writes, [])

    def test_conflict_leaves_on_either_side_block_all_writes(self):
        for side in (self.a, self.b):
            side.docs["invoice"] = revision()
            side.conflicts["invoice"] = [dict(rev="2-" + "b" * 32)]
            self.assertTrue(self.plan(1)["blocked"])
            side.conflicts.clear()

    def test_two_live_leaves_are_not_read_or_copied(self):
        self.a.store(revision(value="A", history="ca"))
        self.a.store(revision(value="B", history="ba"))
        self.b.docs["invoice"] = revision()
        self.assertEqual(self.plan(1)["metrics"]["body_bytes"], len(json.dumps(revision())))
        self.assertEqual(self.b.writes, [])

    def test_conflict_resolved_on_a_is_copied_with_its_deleted_leaf(self):
        # B still holds the revision that lost on A. It is an ancestor of the deleted leaf.
        for loser in (revision(), revision(value="B", history="ba")):
            self.a.docs.clear()
            self.a.leaves.clear()
            self.b.docs = {"invoice": loser}
            self.b.leaves.clear()
            self.a.store(revision(value="A", history="ca"))
            self.a.store(revision(history="dba", _deleted=True))
            self.a.docs["another"] = revision("another")
            plan = self.plan()
            self.assertEqual([x["action"] for x in plan["changes"]], ["create", "advance"])
            self.assertEqual(plan["changes"][1]["source"], ["2-" + "c" * 32, "3-" + "d" * 32])
            self.apply(plan["approval"])
            self.assertEqual((self.a.docs, self.a.leaves), (self.b.docs, self.b.leaves))
            self.assertEqual(self.plan()["changes"], [])
            command("verify", *self.args)
            self.assertTrue(report("check", *self.args)["healthy"])
            audit = ["audit", self.b.url, "--expect-sha256", plan["standby_sha256"]]
            self.assertTrue(report(*audit)["verified"])
            del self.b.leaves["invoice"]
            self.assertFalse(report(*audit, status=1)["verified"])

    def test_deleted_leaves_on_b_survive_an_ordinary_update(self):
        self.b.store(revision())
        self.b.store(revision(history="ef", _deleted=True))
        plan = self.plan()
        self.assertEqual(plan["changes"], [])
        self.a.docs["invoice"] = revision(value="two", history="ba")
        plan = self.plan()
        self.apply(plan["approval"])
        self.assertEqual(self.b.docs["invoice"]["value"], "two")
        self.assertEqual(self.b.leaves["invoice"][0]["_rev"], "2-" + "e" * 32)
        audit = ["audit", self.b.url, "--expect-sha256", plan["standby_sha256"]]
        self.assertTrue(report(*audit)["verified"])

    def test_opposite_resolutions_never_delete_both_versions(self):
        self.a.store(revision(value="A", history="ca"))
        self.a.store(revision(history="dba", _deleted=True))
        self.b.store(revision(value="B", history="ba"))
        self.b.store(revision(history="eca", _deleted=True))
        self.assertEqual([x["action"] for x in self.plan(1)["changes"]], ["conflict"])
        self.args.reverse()
        self.assertEqual([x["action"] for x in self.plan(1)["changes"]], ["conflict"])
        self.assertEqual(self.a.writes + self.b.writes, [])

    def test_all_leaves_deleted_counts_as_deleted(self):
        self.a.store(revision(history="ca", _deleted=True))
        self.a.store(revision(history="ba", _deleted=True))
        self.assertEqual(self.plan()["changes"], [])
        self.b.docs["invoice"] = revision()
        self.assertEqual([x["action"] for x in self.plan()["changes"]], ["retain"])
        self.args.reverse()
        self.assertEqual([x["action"] for x in self.plan(1)["changes"]], ["conflict"])

    def test_leaf_lists_must_match_the_changes_feed(self):
        self.a.store(revision(value="A", history="ca"))
        self.a.store(revision(history="dba", _deleted=True))
        self.a.leaves["invoice"][0]["_deleted"] = "yes"
        command("plan", *self.args, status=1)
        self.assertEqual(self.b.writes, [])

    def test_revision_body_must_match_leaf_and_history(self):
        for k, v in [
            ("_id", "wrong"),
            ("_rev", "nonsense"),
            ("_revisions", {"start": 1, "ids": ["b" * 32]}),
            ("_revisions", {"start": 1, "ids": ["a" * 32, "b" * 32]}),
            ("_deleted", "false"),
        ]:
            self.a.docs["invoice"] = dict(revision(), **{k: v})
            with self.subTest(field=k):
                command("plan", *self.args, status=1)

    def test_attachments_are_independently_validated(self):
        raw = b"verified" * 512
        self.a.docs["invoice"] = revision(_attachments=attachment(raw))
        self.assertEqual(self.plan()["metrics"]["attachments"], 1)
        compressed = gzip.compress(raw)
        self.a.compressed = self.b.compressed = compressed
        self.a.docs["invoice"] = revision(_attachments=attachment(raw, compressed))
        self.apply(self.plan()["approval"])
        self.assertEqual(self.a.docs, self.b.docs)
        self.a.compressed = compressed[:-1]
        command("plan", *self.args, status=1)
        self.a.compressed = gzip.compress(b"other")
        self.a.docs["invoice"] = revision(_attachments=attachment(raw, self.a.compressed))
        command("plan", *self.args, status=1)

    def test_incomplete_or_corrupted_attachments_cannot_be_approved(self):
        for fields in [
            {"data": "YWJj"},
            {"data": "!"},
            {"stub": True},
            {"revpos": 2},
            {"digest": "md5-x"},
        ]:
            attachments = attachment(b"verified")
            attachments["file"].update(fields)
            self.a.docs["invoice"] = revision(_attachments=attachments)
            with self.subTest(fields=fields):
                command("plan", *self.args, status=1)
        self.assertEqual(self.b.writes, [])

    def test_pagination_and_non_ascii_ids(self):
        for name in ("sites/one", "온도 + #2", "percent%sign"):
            self.a.docs[name] = revision(name)
        p = self.plan(0, "--page-size", "1")
        self.assertEqual(p["approval"], self.plan()["approval"])
        self.apply(p["approval"])
        self.assertEqual(self.a.docs, self.b.docs)
        self.a.stall = True
        command("plan", *self.args, status=1)

    def test_count_and_byte_limits(self):
        self.a.docs["second"] = revision("second")
        command("plan", *self.args, "--max-docs", 1, status=1)
        self.assertEqual(self.a.doc_reads, 0)
        command("plan", *self.args, "--max-bytes", 20, status=1)
        self.assertEqual(self.b.writes, [])

    def test_changed_source_or_target_invalidates_review(self):
        p = self.plan()
        self.a.docs["invoice"]["value"] = "changed"
        self.apply(p["approval"], 1)
        p = self.plan()
        self.b.docs["late"] = revision("late")
        self.apply(p["approval"], 1)
        self.assertEqual(self.b.writes, [])

    def test_moving_inputs_and_pagination_stalls_are_refused(self):
        self.a.moving = True
        command("plan", *self.args, status=1)
        self.a.moving = False
        self.a.stall = True
        command("plan", *self.args, status=1)

    def test_sharded_databases_with_differently_encoded_sequences(self):
        # CouchDB 3 creates two shards by default. The same position then has
        # one opaque token in the database information and another in the feed.
        self.a.docs["second"] = revision("second")
        self.a.sharded = self.b.sharded = True
        for size in ("1", "2", "100"):
            self.assertEqual(self.plan(0, "--page-size", size)["metrics"]["pending_docs"], 2)
        plan = self.plan()
        self.apply(plan["approval"])
        command("verify", *self.args)
        self.assertTrue(report("check", *self.args)["healthy"])
        audited = report("audit", self.b.url, "--expect-sha256", plan["standby_sha256"])
        self.assertTrue(audited["verified"])
        self.a.moving = True
        command("plan", *self.args, status=1)

    def test_a_feed_that_ends_early_is_refused(self):
        self.a.docs["second"] = revision("second")
        self.a.short = True
        command("plan", *self.args, status=1)
        self.a.sharded = True
        command("plan", *self.args, status=1)

    def test_per_document_errors_or_missing_writes_prevent_success(self):
        for failure in ("denied", "dropped"):
            self.b.failure = failure
            self.apply(self.plan()["approval"], 1)
        self.assertEqual(len(self.b.writes), 2)

    def test_design_docs_are_reported_and_never_copied(self):
        before = self.plan()["standby_sha256"]
        self.a.docs["_design/v"] = revision("_design/v")
        self.a.docs["_design/both"] = self.b.docs["_design/both"] = revision("_design/both")
        self.a.docs["_design/old"] = revision("_design/old", history="ba", _deleted=True)
        plan = self.plan()
        listed = dict(id="_design/v", action="not_copied", source=["1-" + "a" * 32], target=[])
        self.assertEqual([x["action"] for x in plan["changes"]], ["create", "not_copied"])
        self.assertEqual(plan["changes"][1], listed)
        # duet-lab refuses reports with other fields.
        fields = "schema tool source target blocked metrics changes standby_sha256 approval"
        self.assertEqual(set(plan), set(fields.split()))
        self.assertEqual(plan["standby_sha256"], before)
        self.assertEqual(plan["metrics"]["source_docs"], 1)
        self.assertEqual(plan["metrics"]["tombstones"], 0)
        self.assertIn('not_copied "_design/v" []', command("plan", *self.args))
        self.apply(plan["approval"])
        self.assertEqual(set(self.b.docs), {"invoice", "_design/both"})
        self.assertIn("Design documents were not compared", command("verify", *self.args))
        self.assertIn("HEALTHY. Design documents were not compared", command("check", *self.args))
        checked = report("check", *self.args)
        self.assertTrue(checked["healthy"])
        self.assertEqual(set(checked["metrics"]), set(plan["metrics"]))
        self.assertNotIn("design", " ".join(plan["metrics"]))
        audited = report("audit", self.b.url, "--expect-sha256", before)
        self.assertEqual(audited["metrics"]["documents"], 1)
        # They still count toward the limit, because the changes feed lists them.
        command("plan", *self.args, "--max-docs", "3", status=1)

    def test_an_unsupported_id_is_named(self):
        self.a.docs["bad\\id"] = revision("bad\\id")
        with self.assertRaisesRegex(RuntimeError, 'unsupported document or attachment ID "bad'):
            self.plan()

    def test_same_server_is_refused(self):
        self.b.uuid = self.a.uuid
        command("plan", *self.args, status=1)
        self.assertIn("identity_mismatch", report("check", *self.args, status=1)["reasons"])

    def test_requires_operator_acknowledgement_and_two_valid_origins(self):
        command("apply", *self.args, "--approve", "a" * 64, status=2)
        command("plan", self.a.url, self.a.url, status=2)
        command("plan", self.a.url, self.b.url + "/sub", status=2)
        command("plan", self.a.url, "http://example.invalid/shop", status=2)
        self.assertEqual(self.a.reads + self.b.reads, 0)

    def test_review_rejects_a_result_too_large_to_verify(self):
        self.b.docs["other"] = revision("other")
        command("plan", *self.args, "--max-docs", "1", status=1)
        command("plan", *self.args, "--max-bytes", "220", status=1)
        self.assertEqual(self.a.writes + self.b.writes, [])

    def test_invalid_approval_cannot_be_applied_as_a_prefix(self):
        p = self.plan()
        self.apply(p["approval"][:16], 2)
        self.assertEqual(self.b.writes, [])

    def test_standby_checkpoint_covers_advances_attachments_tombstones_and_retained_ids(self):
        self.a.docs["invoice"] = revision(history="ba", value="new", _attachments=attachment(b"one"))
        self.b.docs["invoice"] = revision()
        self.b.docs["old"] = revision("old")
        self.b.docs["gone"] = revision("gone", history="ba", _deleted=True)
        self.a.docs["retired"] = revision("retired", history="ba", _deleted=True)
        plan = self.plan()
        self.apply(plan["approval"])
        self.assertNotIn("retired", self.b.docs)
        digest = plan["standby_sha256"]
        self.assertEqual(digest, self.plan()["standby_sha256"])
        self.assertNotEqual(digest, plan["approval"])

        def check(status=0):
            return report(
                "audit", self.b.url, "--expect-sha256", digest, "--page-size", "1", status=status
            )

        before = (self.a.reads, self.a.doc_reads, len(self.b.writes))
        receipt = check()
        self.assertTrue(receipt["verified"])
        self.assertEqual(receipt["metrics"], dict(documents=2, tombstones=1, attachments=1))
        self.assertNotIn("invoice", str(receipt))
        self.b.docs["invoice"]["_attachments"] = attachment(b"two")
        self.assertFalse(check(1)["verified"])
        self.b.docs["invoice"]["_attachments"] = attachment(b"one")
        self.b.docs["invoice"]["value"] = "same revision, different body"
        self.assertFalse(check(1)["verified"])
        self.b.docs["invoice"]["value"] = "new"
        self.b.uuid = "c" * 32
        self.assertFalse(check(1)["verified"])
        self.b.uuid = "b" * 32
        removed = self.b.docs.pop("gone")
        self.assertFalse(check(1)["verified"])
        self.b.docs["gone"] = removed
        self.assertTrue(check()["verified"])
        self.b.docs.pop("old")
        self.assertFalse(check(1)["verified"])
        self.assertEqual(before, (self.a.reads, self.a.doc_reads, len(self.b.writes)))

    def test_two_missing_copies_can_pass_pair_verification_but_fail_the_checkpoint(self):
        p = self.plan()
        self.apply(p["approval"])
        self.a.docs.clear()
        self.b.docs.clear()
        command("verify", *self.args)
        args = ["audit", self.b.url, "--expect-sha256", p["standby_sha256"]]
        self.assertFalse(report(*args, status=1)["verified"])
        self.b.moving = True
        self.assertEqual(command(*args, status=1), "")
        for value in ("", "0" * 63, "a" * 65, "z" * 64):
            command("audit", self.b.url, "--expect-sha256", value, status=2)

    def test_conflicts_cannot_be_treated_as_a_recovery_point(self):
        clean = self.plan()
        self.apply(clean["approval"])
        self.b.conflicts["invoice"] = [dict(rev="1-" + "d" * 32)]
        self.assertNotIn("standby_sha256", self.plan(1))
        self.assertEqual(
            command("audit", self.b.url, "--expect-sha256", clean["standby_sha256"], status=1), ""
        )
