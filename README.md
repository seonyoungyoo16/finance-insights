# 금융-인사이트

금융·AI, 핀테크의 공개 자료를 읽는 대시보드입니다. 핵심 변화, 전체 자료 검색과 10개 페이징, 출처별 현황을 제공합니다.

GitHub Pages는 `docs/`를 게시합니다. 2026-12-04에 내보낸 공개 목록 3,336건과 기존 요약 1,535건을 포함합니다. 목록 자동 갱신과 전체 일괄 요약은 실행하지 않습니다. 현재 페이지에서 아직 요약하지 않은 최대 10건만 별도 API에 요청합니다.

서버는 `python -m backend.server` 또는 Dockerfile로 실행합니다. `ANTHROPIC_API_KEY`, `SUMMARY_ACCESS_TOKEN`, `ALLOWED_ORIGINS`를 서버 환경 변수로 설정합니다. `DAILY_SUMMARY_LIMIT` 기본값은 100건이며 재시작 시 초기화되는 보호 한도입니다. 과금 한도 자체는 모델 계정에서 관리합니다. `docs/config.json`에는 공개 API 주소만 넣습니다.

기존 요약은 배포 파일에 보관합니다. 새 요약은 서버 메모리와 읽은 브라우저의 IndexedDB에 저장됩니다. 무료 서버 재시작 시 메모리 캐시는 사라지며 브라우저 저장소를 지우면 그 기기에서 추가한 요약도 사라집니다.

로컬 조회: `python -m http.server 8782 --directory docs` 실행 후 브라우저에서 접속합니다. 백엔드는 별도로 실행하며 로컬 테스트 시 허용 출처에 해당 주소를 추가합니다. 연결 코드는 Claude API 키와 다른 제한된 앱 접근 코드입니다.

검증: Windows에서 `powershell -NoProfile -ExecutionPolicy Bypass -File verify.ps1`. 브라우저 통합 검증은 Playwright와 Edge가 있는 환경에서 `tests/browser_check.py`를 실행합니다. 이 검증은 모델 응답만 제어된 응답으로 대체하고 실제 브라우저의 페이지 이동·저장·재방문을 확인합니다.

비밀정보와 로컬 앱 데이터는 저장소에 포함하지 않습니다. GitHub 작업은 연결된 TaskDesk 카드에서 진행합니다. 배포 범위와 복구 기준은 DEPLOYMENT.md에 있습니다.
