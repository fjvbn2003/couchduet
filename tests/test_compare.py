"""Network ownership and replication receipts used by the comparison."""

import unittest

from compare_replicator import network_id, validated


class Comparison(unittest.TestCase):
    def test_ownership_needs_label_name_and_full_id(self):
        name = "couchduet-compare-0123456789abcdef"
        sample = {"Name": name, "Id": "a" * 64, "Labels": {"couchduet.trial": name}}
        for row in (sample, {k.lower(): v for k, v in sample.items()}):
            self.assertEqual(network_id([row], name), "a" * 64)
        for invalid in (
            [],
            [sample, sample],
            [dict(sample, Name="other")],
            [dict(sample, Id="")],
            [dict(sample, Id="f" * 12)],
            [dict(sample, Labels=None)],
            [dict(sample, Labels={"couchduet.trial": "other"})],
        ):
            with self.assertRaises(RuntimeError):
                network_id(invalid, name)

    def test_replication_receipt_must_include_successful_writes(self):
        row = dict(ok=True, history=[{"docs_written": 2, "doc_write_failures": 0}])
        validated(row, 2)
        for wrong in (
            {},
            dict(row, ok=1),
            dict(row, history=[]),
            dict(row, history=[{}]),
            dict(row, history=[{"docs_written": 2, "doc_write_failures": 1}]),
            dict(row, history=[{"docs_written": 1, "doc_write_failures": 0}]),
        ):
            with self.assertRaises(RuntimeError):
                validated(wrong, 2)
