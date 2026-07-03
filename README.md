# md2notion

마크다운 파일을 Notion 페이지로 변환·발행하는 도구. 마크다운을 Notion API의 **블록 기반 JSON
모델**로 변환하고, 지정한 페이지/데이터베이스로 생성·갱신(upsert)한다.

## 설치

```bash
uv sync
```

`.env`에 토큰 설정 (발행 시 필요, 변환/`--dry-run`에는 불필요):

```
NOTION_API_TOKEN=<Notion Integration Token, secret_...>
# 선택: NOTION_VERSION=2025-09-03  (기본값; 로컬 파일 업로드 지원 버전)
```

> Notion Integration은 https://www.notion.so/my-integrations 에서 만들고,
> 대상 페이지/데이터베이스의 `···` → `연결(Connections)`에서 그 integration을 **공유**해야
> API가 접근할 수 있다.

## 사용법

설치 후 콘솔 명령 `md2notion` 또는 `python -m md2notion`로 실행한다.

### 변환만 (업로드 없음, 토큰 불필요)

```bash
uv run md2notion convert doc.md            # Notion 블록 JSON 출력
```

### 발행 (upsert)

```bash
uv run md2notion publish doc.md \
    [--parent PAGE_ID] [--database DATABASE_ID] [--page-id PAGE_ID] \
    [--title T] [--toc] [--dry-run]
```

`--dry-run`은 대상(create/update)과 변환된 블록 JSON만 출력하고 네트워크 쓰기를 하지 않는다(토큰 불필요).

대상은 front matter 또는 CLI 인자로 지정한다 (CLI가 우선).

```markdown
---
# page_id 있으면 그 페이지 본문을 갱신(기존 블록 삭제 후 재작성)
page_id: "24abcd..."
# 또는 신규 생성 시 부모 지정 (둘 중 하나)
# parent_id: "부모 페이지 id"
# database_id: "데이터베이스 id"
title: 문서 제목
toc: true
---

# 제목

본문...
```

- `page_id`가 있으면 그 페이지를 갱신.
- 없으면 `parent_id`(부모 페이지) 또는 `database_id`(데이터베이스) 아래 새 페이지 생성.
- 제목은 `--title` > front matter `title` > 본문 첫 `# 헤딩` > 파일명 순으로 결정.

## 지원 변환

- 헤딩 `#`~`######` → heading_1/2/3 (h4~h6은 heading_3로 클램프)
- 문단, 굵게/기울임/인라인코드/취소선/링크 → rich_text(annotations)
- 코드블록(언어 지정) → `code` 블록 (Mermaid 포함)
- 불릿/번호 리스트(들여쓰기 중첩) → bulleted/numbered_list_item
- 표(GFM) → `table` + `table_row` 블록
- GFM alert(`> [!NOTE|TIP|IMPORTANT|WARNING|CAUTION]`) → `callout`(아이콘+색)
- 인용(`>`) → `quote`, 구분선(`---`) → `divider`
- `[TOC]` 또는 front matter `toc: true` → `table_of_contents` 블록
- 이미지: 외부 URL은 `image` 블록, **로컬 파일은 File Upload API로 업로드** 후 이미지 블록에 연결
  (경로는 마크다운 파일 기준 상대경로; 파일이 없으면 에러)

### Notion API 제약(자동 처리)

- 요청당 블록 100개 → create 시 100개까지 넣고 나머지는 append로 분할.
- rich_text 조각당 2000자 → 초과 시 자동 분할.
- 로컬 파일 업로드는 File Upload API를 지원하는 `Notion-Version`이 필요(기본값 `2025-09-03`).
  단일 파트 업로드는 소형 파일(약 20MB 미만)용이며, 업로드 후 1시간 내 연결되지 않으면 archive된다.

## 모듈

- `src/md2notion/converter.py` — 마크다운 → Notion 블록 JSON 변환 (순수, 네트워크 무관)
- `src/md2notion/frontmatter.py` — YAML front matter 파싱
- `src/md2notion/publisher.py` — 변환 + 대상 해석 + upsert(clear+append)
- `src/md2notion/notion_client.py` — Notion REST API 래퍼(urllib)
- `src/md2notion/cli.py` / `__main__.py` — CLI

## 개발

```bash
uv run pytest                          # 테스트 (토큰 불필요, 변환/발행 로직 단위테스트)
uv run md2notion convert <file.md>     # 변환 스모크 (토큰 불필요)
```
