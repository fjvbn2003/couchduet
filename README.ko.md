# couchduet

[English](README.md) · [그림으로 보기](#b에-남은-청구서와-보류된-새-문서) · [로컬 실습](#a에서-청구서-삭제하기) · [실패·복구 데모](https://fjvbn2003.github.io/duet-lab/tools.html?tool=couchduet&lang=ko) · [Wiki](https://github.com/fjvbn2003/couchduet/wiki) · [기여 방법](CONTRIBUTING.ko.md) · [보안 제보](SECURITY.md) · [CI](https://github.com/fjvbn2003/couchduet/actions/workflows/ci.yml)

**CouchDB 두 대 사이에서 어떤 문서가 바뀔지 검토한 뒤 리비전 ID와 첨부 파일을 그대로 복사합니다.**

한쪽에서 변경한 작은 업무 데이터베이스를 점검 시간에 대기 서버로 옮기는 도구입니다.
충돌이 하나라도 있으면 전체 전송을 막고, 원본에서 사라진 문서는 대기 서버에 남깁니다.
Linux 또는 macOS에서 Python 3.9 이상과 [실행 파일 하나](bin/couchduet)로 동작합니다.
CouchDB에 상시 복제 작업이나 로그인 정보를 저장하지 않습니다.

## A에서 청구서 삭제하기

이 저장소의 `main`에서 **Code → Download ZIP**을 선택하세요. 압축을 풀고 `couchduet-main` 폴더에서 실행합니다. 이미 복제했다면 같은 브랜치의 최상위 폴더를 사용하세요.

임시 HTTP 모의 서버 두 대에 실제 클라이언트를 연결합니다. 이 예제에 쓰이는 CouchDB 요청만 로컬에서 처리합니다. 컨테이너나 실제 계정은 필요 없습니다.

```sh
python3 -B tests/demo.py --lang ko
```

예상 출력

```text
로컬 모의 서버 두 대에서 같은 청구서 리비전을 확인했습니다.
A에서 삭제한 뒤 B의 추가 쓰기는 0건입니다.
B에 청구서 43이 남아 있습니다. check 결과는 retained_docs입니다.
```

대기 서버에 원래 청구서가 남아 `check`의 종료 코드는 1입니다. 청구서 삭제까지 전달해야 하는 업무인지 먼저 판단하세요.

[실험 결과와 다른 방식 비교](https://fjvbn2003.github.io/duet-lab/cases/ko/couchduet.html) · [두 VM 실측](tests/two-guest.json)

### B에 남은 청구서와 보류된 새 문서

[![A에서 삭제한 문서 한 건이 B의 사본에는 남아 있습니다.](docs/recovery.ko.svg)](https://fjvbn2003.github.io/duet-lab/flow.html?tool=couchduet&lang=ko&step=1)

로컬 예제에서는 B에 43번 청구서가 남습니다. 아래 비교 실험에서는 다른 문서의 수정이 충돌하자 함께 복사하려던 새 문서도 B에 들어가지 않았습니다. 문서별 리비전과 첨부 파일을 확인하세요.

[직접 조작하기](https://fjvbn2003.github.io/duet-lab/flow.html?tool=couchduet&lang=ko&step=1) · [짧은 GIF 보기](https://fjvbn2003.github.io/duet-lab/animations/couchduet.ko.gif) · [복구 전 확인 순서](https://github.com/fjvbn2003/duet-lab/wiki/Recovery-decisions-KO)

## 대기 서버가 모든 리비전을 받아야 하나요?

지속적으로 변경을 전달하거나 애플리케이션에서 충돌한 리비전을 모두 보려면
[내장 복제기](https://docs.couchdb.org/en/stable/replication/intro.html)가 유용합니다.
반대로 기존 충돌이 있으면 전송 전에 다른 문서의 쓰기까지 중단해야 할 때는
couchduet을 검토하세요.

CouchDB 3.5.3 서버 두 대의 서로 다른 DB에서 같은 변경을 재현했습니다.
내장 복제는 필터 없는 일회성 작업으로 실행했습니다. 삭제 리비전과
`open_revs=all` 결과, 새 문서 ID를 직접 조회했습니다.

| B에서 확인한 결과 | 내장 복제기 | couchduet |
| --- | --- | --- |
| 첫 문서 두 개 복사 | 리비전 일치 | 리비전 일치 |
| A에서 하나를 삭제한 뒤 복사 | 삭제 리비전 반영 | 기존 문서 보존 |
| 다른 문서를 양쪽에서 수정 | 두 최종 리비전 보존 | B의 버전 유지, 계획 차단 |
| 같은 작업에 새 문서 추가 | 복사됨 | 추가되지 않음 |

전용 Docker 호스트에서 `make compare`로 재현하세요.
[시험 코드](tests/compare_replicator.py) · [실측 자료](tests/replicator.json).
쓰기 도중의 중단은 자동으로 되돌릴 수 없습니다. 남겨 둔 문서는 차이로 표시됩니다.

## 직접 시험하기

```sh
make lint test
make integration
```

두 번째 명령은 Docker 또는 `RUNTIME=podman`으로 로컬 루프백에 CouchDB 두 대를
띄웁니다. 한글과 슬래시가 들어간 문서 ID, 압축된 영수증, 바이너리 첨부 파일을 사용합니다.
검토 후 변경된 문서를 거부하고, 정상 복사 후 원본 삭제와 두 종류의 충돌을 재현합니다.
[실제 VM 두 대에서 실행한 결과](tests/two-guest.json)를 확인할 수 있습니다.

## 두 노드 운영 절차

서버 UUID가 다른 CouchDB 3 두 대와 기존 업무 데이터베이스를 준비합니다.
별도 백업의 복원 가능성을 확인하고 양쪽의 클라이언트 쓰기, 영구 삭제, 다른 복제를 멈춥니다.

```sh
src=https://couch-a.example.org/orders
dst=https://couch-b.example.org/orders
bin/couchduet plan "$src" "$dst"
```

| 상태 | 동작 |
| --- | --- |
| A에만 새 문서가 있음 | 같은 리비전으로 생성 |
| B의 현재 리비전이 A의 이력에 있음 | 같은 계보의 최신 버전으로 갱신 |
| 현재 리비전, 문서 내용, 첨부 파일이 일치 | 유지 |
| A에 없거나 삭제됐고 B에는 남아 있음 | B의 사본 보존 및 차이 보고 |
| A에서 진 리비전을 삭제해 충돌을 해소했고 B의 현재 리비전이 A의 이력에 있음 | 살아 있는 리비전과 삭제된 리비전을 함께 복사 |
| 살아 있는 리비전이 둘 이상, 서로 다른 계보, 확인할 수 없는 선조, B에서 지운 문서의 부활, 같은 리비전의 서로 다른 내용 | 전체 전송 차단 |
| 양쪽 모두 삭제됐거나 없음 | 삭제 이력 제외 |

계획에는 문서 ID와 리비전이 들어 있으므로 출력물을 보호하세요. `--json`도 지원합니다.
차단된 계획에는 승인값이 없습니다. 검토가 끝나고 다른 쓰기 경로가 차단된 것을 확인한 뒤
승인값 64자리를 `REVIEWED_PLAN`에 지정합니다.

```sh
bin/couchduet apply "$src" "$dst" --quiesced --approve "$REVIEWED_PLAN"
bin/couchduet verify "$src" "$dst"
bin/couchduet check "$src" "$dst" --json
```

`--quiesced`는 운영자가 쓰기 중단을 확인했다는 표시입니다. 다른 쓰기 작업을 직접 막을 수 없습니다.
`apply`는 두 서버 UUID, 변경 순서 토큰, 리비전, 본문 해시를 다시 확인합니다.
[복제 프로토콜](https://docs.couchdb.org/en/stable/replication/protocol.html)에 따라
`new_edits=false`로 한 번에 요청하고 응답과 실제 반영 결과를 다시 읽습니다.
[일괄 쓰기](https://docs.couchdb.org/en/stable/api/database/bulk-api.html)는 일부만 성공할 수 있고
동시 쓰기는 충돌을 만들 수 있습니다. 실패하면 쓰기를 계속 차단하고 양쪽을 보존한 뒤 새 계획을 검토하세요.
업무 기준으로 충돌을 해소하고 운영자가 복구를 결정합니다. 자동 승격은 없습니다.

### 충돌 해소

양쪽에서 `order-1`을 수정해 계획이 차단된 경우입니다. 두 데이터베이스를 백업하고
클라이언트를 멈춘 상태에서 남길 버전을 정합니다.

1. B의 문서를 A로 가져옵니다. A에 일회성
   [`_replicate`](https://docs.couchdb.org/en/stable/api/server/common.html#replicate) 요청을 보냅니다.
   `source`는 B, `target`은 A로 하고 `"doc_ids": ["order-1"]`을 넣습니다.
   이 단계에서는 A에서 B로 접속할 수 있어야 합니다.
2. A에서 `GET /orders/order-1?conflicts=true`로 두 리비전을 확인합니다.
3. 남기지 않을 리비전을 A에서만 삭제합니다. `DELETE /orders/order-1?rev=LOSING_REVISION`
4. `plan`을 다시 실행합니다. 목록에서 두 번째부터는 삭제된 리비전입니다. 검토한 뒤 `apply`를 실행합니다.

B에서는 진 리비전을 삭제하지 마세요. A에 살아 있는 문서가 B에서 삭제돼 있으면 전체 전송이 차단됩니다.
A와 B에서 서로 반대쪽 버전을 삭제했을 때도 차단됩니다. 그대로 복사하면 두 버전이 모두 삭제되기 때문입니다.

## A가 중단됐을 때 B 검증하기

두 사본에서 같은 문서가 사라져도 서로 비교하면 일치할 수 있습니다. 0.2부터
충돌이 없는 계획은 **이번 반영이 끝났을 때 B가 가져야 할 상태**를 계산해
`standby_sha256`으로 표시합니다. 데이터베이스 주소와 시각, 앱의 마감 기록과
함께 해시를 별도의 보호된 장소에 보관하세요. `approval`은 `apply`에만 씁니다.
0.1에서 만든 계획은 새로 검토하세요. 반영 후 아래 검사를 통과한 경우에만
새 기준으로 확정합니다.

B의 변경을 중지하고 B 읽기 계정만 사용합니다. A의 전원이 꺼져 있어도 실행할 수 있습니다.

```sh
bin/couchduet audit "$dst" --expect-sha256 "$SAVED_STANDBY_SHA256" --json
```

정규화한 B 주소, 서버 UUID, 영구 삭제 시퀀스, 문서 ID, 마지막 리비전,
살아 있는 문서 내용과 첨부파일, B에 남은 삭제 기록을 확인합니다. B에만 둔
문서도 포함합니다. A에만 있는 삭제 기록은 복사하지 않습니다.
[변경 피드](https://docs.couchdb.org/en/stable/api/database/changes.html)에서
ID마다 살아 있는 리비전이 하나 이하여야 합니다. 삭제된 리비전은 해시에 들어가고
디자인 문서는 들어가지 않습니다. 복제 후 달라질 수 있는 이전
리비전 이력과 DB 갱신 시퀀스는 해시에서 제외합니다. 검사 도중 변경이 있었는지는 따로 확인합니다.

종료 코드 0과 `verified: true`를 모두 확인하세요. 불일치는 1이고 검사 도중
오류가 나면 보고서 없이 1로 끝날 수 있습니다. 잘못된 사용은 2입니다.
쓰기 전환 전에 두 이력을 보존하고 차이를 조사합니다. 일치하더라도 이후 변경분,
서버 설정, 승격 승인은 별도 확인이 필요합니다.

[두 VM 실험](tests/two-guest.json)에서는 A를 중지하고 WireGuard를 통해 B의
별도 보관 DB에서 문서 3개와 첨부파일 2개를 읽었습니다. 리비전이 달라진 사본과
보관 DB에 새로 생긴 삭제 기록을 모두 감지했습니다.

[Ubuntu에서 얻은 기록](tests/ubuntu/two-guest.json)에 첨부 수가 4와 2로 나옵니다.
`check`는 양쪽 `shop` DB에 두 개씩 있는 첨부를 합쳐서 셉니다. A를 멈추고 나서는
B에 따로 보관한 `archive` 사본만 `audit`으로 검사했습니다. 이 사본에 있던 첨부는
두 개였습니다. 사본에서 문서 하나를 지우자 다음 검사가 실패했습니다.

## 검증은 통과했는데 주문 조회가 실패합니다

[CouchDB 3.5.3 시험](tests/integration.py)에서는 양쪽에 일반 문서가 두 건씩 있었습니다.
`check`, `verify`, `audit`은 모두 통과했습니다. 그런데 `plan`에는 `not_copied`가 한 건
남았습니다. A에서 만든 `by-value` 인덱스의 디자인 문서였습니다.

주문 한 건을 찾는 [Mango 쿼리](https://docs.couchdb.org/en/stable/api/database/find.html)에
`use_index`를 지정하고 `allow_fallback`을 `false`로 설정했습니다.

| 조회한 때 | A | B |
| --- | --- | --- |
| 일반 문서만 복사한 뒤 | HTTP 200, `order` 한 건 | HTTP 400 |
| 같은 인덱스를 B에 따로 만든 뒤 | HTTP 200, `order` 한 건 | HTTP 200, `order` 한 건 |

두 번째에도 같은 검증값으로 `audit`을 통과했습니다. 전환 전에는 앱이 요구하는
인덱스와 뷰의 정의를 B에서 확인하고, 실제로 쓸 조회를 같은 조건으로 실행하세요.

## 점검 범위와 한도

- `check`와 `verify`는 살아 있는 문서의 일치를 요구합니다. 보존한 문서 때문에 반영 후에도
  차이를 보고할 수 있습니다. `check --prometheus`에는 문서 ID와 내용이 포함되지 않습니다.
  종료 코드 0은 성공, 1은 차이·충돌·실행 실패, 2는 인자나 설정 오류입니다.
- [변경 피드](https://docs.couchdb.org/en/stable/api/database/changes.html)에서 전체를 읽고
  순서 토큰을 다시 확인합니다. 기본 한도는 데이터베이스당 삭제 표시를 포함한 ID 1,000개,
  Base64 첨부를 포함한 문서 JSON 8 MiB입니다. `--max-docs`, `--max-bytes`,
  `--page-size`(기본 100), `--timeout`(명령 전체 기본 300초)으로 조정합니다.
  검증에 본문 크기의 몇 배에 해당하는 메모리와 반복 전송이 필요할 수 있습니다.
- 샤드 수는 제한하지 않습니다. CouchDB 3의 기본값인 2개도 지원하며 양쪽의 샤드 수가 달라도 됩니다.
  순서 토큰은 내부 형식이 정해지지 않은 값이므로 같은 주소에서 받은 토큰끼리만 비교합니다.
- 양쪽 모두 단일 노드 서버를 사용하세요. CouchDB 3.5.3 세 노드 클러스터에서는 쓰기가 없는 DB를 반복해서 읽어도
  토큰이 달라졌습니다. 이때 도구는 `database changed during review`로 중단하거나 `apply`에서 검토가 만료됐다고 거부합니다.
- 저장된 첨부 파일의 MD5를 확인하고, gzip이면 압축 해제 크기를 제한한 뒤 JSON 내용과 대조합니다.
  실제 내용 비교에는 SHA-256을 씁니다. MD5만으로 출처를 보장할 수 없습니다.
- 인덱스, 뷰, 검증 함수가 들어 있는 디자인 문서는 복사하지 않습니다. 리비전이 다르면 `plan`에
  `not_copied`로 표시합니다. 디자인 문서가 달라도 `check`는 정상으로 판정합니다. 텍스트 출력에는
  비교하지 않았다는 문구가 붙지만 `--json`에는 나오지 않습니다. `audit`은 디자인 문서를 검사하지 않습니다.
  `--max-docs`에는 포함됩니다.
  B에는 따로 배포하고 전환 전에 확인하세요.
- B의 검증 함수가 일부 문서만 거부할 수 있습니다. 이때 나머지 문서는 저장되고 `apply`는 실패합니다.
  원인을 고친 뒤 새 계획을 검토하세요.
- 표준 리비전 ID를 쓰는 일반 문서만 복사합니다. 그 밖에 지원하지 않는 ID가 있으면 중단합니다.
  로컬 문서, 사용자와 권한, 과거 본문, 영구 삭제 이력과 전체 삭제 기록은 복사하지 않습니다.
  정리된 이력은 수동 대조가 필요할 수 있습니다. 별도 백업을 유지하세요.

`COUCHDUET_A_USER`, `COUCHDUET_A_PASSWORD`를 환경으로 주입하고 B에도 별도 계정을 설정합니다.
Bearer 인증을 설정했다면 `COUCHDUET_A_TOKEN`, `COUCHDUET_B_TOKEN`을 사용합니다.
양쪽 읽기 권한과 반영 시에만 B 쓰기 권한을 부여하세요. URL에는 인증 정보를 넣지 마세요.
HTTPS는 시스템 인증서 또는 `--ca-file`의 PEM 묶음을 사용합니다.
루프백 IP 이외의 평문 HTTP는 `--allow-http`가 필요합니다. 인증 정보가 노출될 수 있어 격리 시험에만 사용하세요.

위 실습은 `main` 기준입니다. [오프라인 묶음 v0.1.0-rc.2](https://github.com/fjvbn2003/duet-lab/releases/tag/v0.1.0-rc.2)에는 이전 버전의 `couchduet`이 들어 있습니다. 그 묶음에서는 동봉한 안내를 따르세요.

같은 시리즈의 두 노드 도구: [pgduet](https://github.com/fjvbn2003/pgduet/blob/main/README.ko.md) (PostgreSQL) · [mariaduet](https://github.com/fjvbn2003/mariaduet/blob/main/README.ko.md) (MariaDB) · [valkeyduet](https://github.com/fjvbn2003/valkeyduet/blob/main/README.ko.md) (Valkey) · [clickduet](https://github.com/fjvbn2003/clickduet/blob/main/README.ko.md) (ClickHouse) · [etcdduet](https://github.com/fjvbn2003/etcdduet/blob/main/README.ko.md) (etcd) · [weedduet](https://github.com/fjvbn2003/weedduet/blob/main/README.ko.md) (SeaweedFS) · [sqliteduet](https://github.com/fjvbn2003/sqliteduet/blob/main/README.ko.md) (SQLite) · [natsduet](https://github.com/fjvbn2003/natsduet/blob/main/README.ko.md) (NATS JetStream) · [s3duet](https://github.com/fjvbn2003/s3duet/blob/main/README.ko.md) (S3) · [ociduet](https://github.com/fjvbn2003/ociduet/blob/main/README.ko.md) (OCI 이미지) · [gitduet](https://github.com/fjvbn2003/gitduet/blob/main/README.ko.md) (Git). [Duet Lab](https://github.com/fjvbn2003/duet-lab/blob/main/README.ko.md)에서 전체 도구를 비교하고 오프라인 묶음을 받을 수 있습니다.

[설치와 롤백](https://github.com/fjvbn2003/duet-lab/blob/main/docs/deployment.ko.md) · [문제 제보와 시험 결과 공유](https://github.com/fjvbn2003/couchduet/issues/new/choose) · [브랜치 정책](BRANCHING.md) · [변경 기록](CHANGELOG.md) · [보안](SECURITY.md)
