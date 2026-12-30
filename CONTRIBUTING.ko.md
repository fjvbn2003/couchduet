# couchduet 기여 안내

[English](CONTRIBUTING.md) · [브랜치와 릴리스](BRANCHING.md) · [비공개 제보](SECURITY.md)

A에서 새 문서 `another`를 만들었습니다. 별개의 문서 `invoice`는
두 서버에서 서로 다르게 수정했습니다. 이때 `another`가 B에 생긴다면
원인을 좁히는 데 도움이 되는 사례입니다.

## 충돌과 함께 보낸 문서 확인하기

Linux나 macOS에서 Python 3.9 이상으로 [리비전 시험](tests/test_revisions.py)을 실행하세요.
CouchDB가 없어도 됩니다.

```sh
python3 -B -m unittest discover -s tests -p test_revisions.py -k test_divergent_documents -k test_missing_ancestry
```

`invoice`의 수정 이력이 갈라지면 승인을 만들지 않고 쓰기를 전부 보류합니다.
B가 받은 쓰기 요청이 0건인지 확인하세요. 두 번째 시험은 과거 리비전 정보가
잘려 있어도 A의 문서가 더 최신이라고 추측하지 않는지 봅니다.

## 첨부 파일이 네 개에서 두 개가 된 이유

로컬 Docker에서 [지정한 이미지](tests/runtime.py)로 CouchDB 두 개를 실행합니다.
각각 다른 루프백 포트를 씁니다. 시험을 마치면 만든 컨테이너를 ID로 지웁니다.
로컬 Podman을 쓴다면 `docker`를 `podman`으로 바꾸세요.

```sh
RUNTIME=docker make integration
```

[통합 시험](tests/integration.py)의 마지막 JSON에서 다음 값을 찾아보세요.

- `verified.metrics.attachments`는 4입니다. A와 B에서 각각 두 개를 확인했습니다.
- A를 중지한 뒤 `audit_without_source.metrics.attachments`는 2입니다.
  이번에는 B의 보관용 DB 한 곳에서 세었습니다. 문서 3개도 함께 확인하세요.
- 문서 하나를 삭제한 뒤에는 같은 승인으로 검사를 통과할 수 없습니다.
  `new_tombstone_rejected`가 `true`여야 합니다.

[두 VM에서 센 첨부 파일](https://fjvbn2003.github.io/duet-lab/cases/ko/couchduet.html#ubuntu)과 비교할 때도 어느 DB를 몇 곳 읽었는지 적어 주세요.

## 시작하기

1. [이슈 목록](https://github.com/fjvbn2003/couchduet/issues)에서 같은 작업을 확인하세요.
   사용한 버전, 명령, 예상 결과와 실제 결과를 합성 데이터로 적어 주세요.
2. 포크의 최신 `main`에서 작은 작업 브랜치를 만드세요.
3. 아래 오프라인 검사를 실행하세요. 버그가 있다면 먼저 시험으로 재현한 뒤 고치세요.
4. 시험 데이터로 변경 동작을 확인하고 원본의 `main`으로 PR을 보내세요.
   데이터에 미치는 영향, 테스트 결과, 이전 버전 호환성과 되돌리는 절차를 적어 주세요.
   초안 PR로 일찍 피드백을 받아도 좋습니다.

## 오프라인 검사

```sh
make lint test
```

`tests/test_demo.py`에서 빈 홈 디렉터리로 실습을 실행하고 [한국어](README.ko.md)와 [영어](README.md) 안내의 출력과 대조합니다. 동작이 달라졌다면 `python3 -B tests/demo.py`와 `python3 -B tests/demo.py --lang ko`를 각각 실행하고 결과와 이유를 두 문서에 함께 반영하세요. 실제 주소나 인증 정보는 예제에 넣지 마세요.

## 안전 기준

서비스 노드는 두 개로 유지합니다. 별도 관찰자는 테스트 결과만 수집합니다.
상태 이상을 감지해도 자동으로 쓰기 노드를 승격하거나 교체하거나 지우지 않습니다.
복구 변경에는 거부되는 경우, 성공하는 경우, 중단 후 재시도를 포함하세요.
판단할 수 없을 때에는 양쪽 원본을 보존하세요. 공개 자료에서 식별자, 인증 정보,
내부 주소와 로컬 경로를 제거하세요. 취약점은 [비공개 절차](SECURITY.md)로 알려 주세요.
