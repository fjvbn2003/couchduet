"""Read back one invoice after a source deletion using two loopback CouchDB fixtures."""

import argparse
from contextlib import ExitStack

from runtime import command, report
from test_revisions import revision, start_peer


def exercise():
    with ExitStack() as stack:
        a = start_peer(stack.callback, "a")
        b = start_peer(stack.callback, "b")
        endpoints = a.url, b.url
        invoice = revision(value="43")
        a.docs["invoice"] = invoice
        initial = report("plan", *endpoints)
        if [change["action"] for change in initial["changes"]] != ["create"]:
            raise RuntimeError("Expected just one new document")
        command("apply", *endpoints, "--approve", initial["approval"], "--quiesced")
        command("verify", *endpoints)
        if b.docs != {"invoice": invoice}:
            raise RuntimeError("Expected the same document and revision on B")

        a.docs["invoice"] = revision(history="ba", _deleted=True)
        before = len(b.writes)
        plan = report("plan", *endpoints)
        if plan["metrics"]["retained_docs"] != 1 or plan["blocked"]:
            raise RuntimeError("Expected one retained document")
        command("apply", *endpoints, "--approve", plan["approval"], "--quiesced")
        check = report("check", *endpoints, status=1)
        extra = len(b.writes) - before
        if a.writes or extra or b.docs["invoice"] != invoice or check["reasons"] != ["retained_docs"]:
            raise RuntimeError("A deletion must leave the original revision intact on B")
        return b.docs["invoice"]["value"], extra, check["reasons"][0]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lang", choices=("en", "ko"), default="en")
    args = parser.parse_args()
    number, writes, reason = exercise()
    if args.lang == "ko":
        print("로컬 모의 서버 두 대에서 같은 청구서 리비전을 확인했습니다.")
        print(f"A에서 삭제한 뒤 B의 추가 쓰기는 {writes}건입니다.")
        print(f"B에 청구서 {number}이 남아 있습니다. check 결과는 {reason}입니다.")
    else:
        print("Verified the same invoice revision on both local fixtures after copying.")
        print(f"After deletion on A, B received {writes} further writes.")
        print(f"B kept invoice {number}. check reported {reason}.")


if __name__ == "__main__":
    main()
