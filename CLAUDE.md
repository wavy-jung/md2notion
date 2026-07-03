# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**md2notion** — 마크다운 파일을 Notion 페이지로 변환·발행하는 도구. **Notion API는 블록
객체(JSON) 배열**을 받으므로, 변환기가 마크다운을 Notion block dict 리스트로 만드는 것이 핵심이다.

## 아키텍처

- `src/md2notion/converter.py` — 마크다운을 **줄 단위로 파싱**해 Notion block dict 리스트 생성.
  `markdown` 라이브러리(HTML 생성)를 쓰지 않고 직접 파싱한다(블록 모델에 직접 매핑이 깔끔).
  순수 함수 → 토큰 없이 테스트 가능.
- `src/md2notion/notion_client.py` — Notion REST API 얇은 래퍼(파일 업로드 외엔 stdlib urllib).
- `src/md2notion/publisher.py` — 변환 + 대상 해석 + upsert(clear+append).
- `src/md2notion/frontmatter.py` — YAML front matter 분리.
- `src/md2notion/cli.py` / `__main__.py` — `publish` / `convert` 서브커맨드.

## Notion API 핵심 규칙(레슨런)

### 블록 모델 & 발행

- **본문 통째 교체 API가 없다.** update = 기존 자식 블록 전체 삭제(`DELETE /v1/blocks/{id}`) 후
  새 블록 append(`PATCH /v1/blocks/{page_id}/children`). publisher의 `clear + append` 패턴.
- **요청당 블록 100개 제한.** create의 `children`은 100개까지, 초과분은 append로 분할(자동 처리).
- **rich_text.content 2000자 제한.** 초과 시 여러 rich_text 노드로 분할(converter `_emit_text`).
- **create 시 중첩 깊이 2단계 제한.** 표(table→table_row)·중첩 리스트는 1단계라 안전.

### 인증 & 대상

- 헤더: `Authorization: Bearer <secret_...>` + **`Notion-Version` 필수**(기본 `2025-09-03` —
  파일 업로드/`file_upload` 블록 지원 버전. 구버전 `2022-06-28`은 외부 URL 이미지만 가능).
- Integration을 대상 페이지/DB에 **명시적으로 공유(Connections)** 해야 접근 가능. 공유 안 하면
  `object_not_found`/`restricted` 에러.
- 대상: `page_id`(갱신) | `parent_id`(부모 페이지 아래 생성) | `database_id`(DB 아래 생성).
- DB 아래 생성 시 title 속성 이름이 DB마다 다름 → `_database_title_prop`로 title 타입 속성명 조회.

### 변환 매핑

- 헤딩 h4~h6은 Notion에 없음 → `heading_3`로 클램프.
- GFM alert → `callout`(타입별 emoji+color). 인용 → `quote`. `---` → `divider`.
- 코드블록 언어는 Notion enum으로 매핑, 미지원은 `plain text`. **Mermaid는 Notion이 렌더링**하므로
  코드블록 그대로 두면 다이어그램으로 표시된다.
- 표는 항상 `has_column_header: true`(GFM는 헤더 필수). cells는 width에 맞춰 패딩.
- **표 인식**: 헤더 바로 아래 줄이 구분자(`---`)인지 lookahead로 판정하므로, 헤더 위 빈 줄이
  없어도 표로 인식한다.

### 이미지

- 외부 URL(`http(s)://`)은 `image` 블록의 `external`로 바로 참조.
- **로컬 파일은 File Upload API로 업로드**(3단계): `POST /v1/file_uploads`(생성) →
  `POST /v1/file_uploads/{id}/send`(multipart, `file` 필드, requests 사용) → 이미지 블록에서
  `{"type":"file_upload","file_upload":{"id":<id>}}`로 연결.
- 변환기는 순수 함수라 업로드를 못 한다 → 로컬 이미지는 `image` 블록 + 내부 키 `_local`(상대경로)로
  표식만 남기고, publisher `_upload_local_images`가 업로드 후 id를 채우고 `_local`을 제거한다
  (`_local`이 남으면 API가 거부). 경로는 마크다운 파일 기준 상대경로, 없으면 SystemExit.
- 단일 파트 업로드는 소형 파일(~20MB) 전용. 업로드 후 1시간 내 미연결 시 archive.

## Environment Variables

`.env`(gitignored):

- `NOTION_API_TOKEN` — Notion Integration Token(`secret_...`)
- `NOTION_VERSION` — 선택, 기본 `2025-09-03`
- `NOTION_BASE_URL` — 선택, 기본 `https://api.notion.com/v1`

`source .env` 금지(변수에 `export` 없음). 스크립트/클라이언트가 `.env`를 직접 읽는다.

## 개발

```bash
uv run pytest                        # 단위 테스트(토큰 불필요)
uv run md2notion convert <file.md>   # 변환 스모크(토큰 불필요)
uv run md2notion publish <file.md> --page-id <id> --dry-run   # 발행 미리보기(토큰 불필요)
```
