"""마크다운 파일을 Notion 페이지로 발행(upsert).

Notion은 "본문 통째 교체" API가 없다. 따라서 update는 기존 자식 블록을
모두 삭제한 뒤 새 블록을 append하는 방식(clear + append)으로 한다.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from .converter import convert
from .frontmatter import split_frontmatter
from .notion_client import MAX_CHILDREN, NotionClient

_H1_RE = re.compile(r"^#\s+(.+)$", re.M)


def _resolve_title(meta: dict, cli_title: str | None, body: str, path: str) -> str:
    if cli_title:
        return cli_title
    if meta.get("title"):
        return str(meta["title"])
    m = _H1_RE.search(body)
    if m:
        return m.group(1).strip()
    return Path(path).stem


def _upload_local_images(client, blocks, base_dir: Path) -> int:
    """`_local` 표식이 붙은 이미지 블록의 파일을 업로드하고 file_upload id를 채운다.

    `_local`은 내부 전용 키라 업로드 후 제거(그대로 두면 Notion API가 거부).
    """
    count = 0
    for blk in blocks:
        local = blk.get("_local")
        if not local:
            continue
        img_path = base_dir / local
        if not img_path.exists():
            raise SystemExit(f"이미지 파일을 찾을 수 없습니다: {img_path}")
        file_id = client.upload_file(str(img_path))
        blk["image"]["file_upload"]["id"] = file_id
        del blk["_local"]
        count += 1
    return count


def publish(
    path: str,
    *,
    parent_id: str | None = None,
    database_id: str | None = None,
    page_id: str | None = None,
    title: str | None = None,
    toc: bool | None = None,
    dry_run: bool = False,
    client: NotionClient | None = None,
):
    """파일을 읽어 변환하고 대상 페이지에 upsert. CLI 인자가 front matter보다 우선.

    - `page_id`가 있으면 그 페이지 본문을 갱신(기존 블록 삭제 후 재작성).
    - 없으면 `parent_id`/`database_id` 아래 새 페이지를 생성.
    """
    src = Path(path)
    meta, body = split_frontmatter(src.read_text())

    parent_id = parent_id or (str(meta["parent_id"]) if meta.get("parent_id") else None)
    database_id = database_id or (str(meta["database_id"]) if meta.get("database_id") else None)
    page_id = page_id or (str(meta["page_id"]) if meta.get("page_id") else None)
    want_toc = toc if toc is not None else bool(meta.get("toc"))
    title = _resolve_title(meta, title, body, path)

    result = convert(body, toc=want_toc)
    base_dir = src.resolve().parent

    if dry_run:
        import json

        action = "update" if page_id else "create"
        target = page_id or database_id or parent_id or "?"
        print(
            f"[dry-run] action={action} target={target} "
            f"blocks={len(result.blocks)} local_images={len(result.images)}"
        )
        if result.images:
            names = ", ".join(img.path for img in result.images)
            print(f"[dry-run] 발행 시 업로드할 로컬 이미지: {names}", file=sys.stderr)
        print(json.dumps(result.blocks, ensure_ascii=False, indent=2))
        return None

    client = client or NotionClient()

    _upload_local_images(client, result.blocks, base_dir)

    if page_id:
        client.update_page_title(page_id, title)
        client.clear_children(page_id)
        client.append_children(page_id, result.blocks)
        page = client.retrieve_page(page_id)
    else:
        if not (parent_id or database_id):
            raise SystemExit("parent_id 또는 database_id가 필요합니다 (front matter 또는 --parent/--database).")
        page = client.create_page(
            title=title,
            parent_id=parent_id,
            database_id=database_id,
            children=result.blocks[:MAX_CHILDREN],
        )
        if len(result.blocks) > MAX_CHILDREN:
            client.append_children(page["id"], result.blocks[MAX_CHILDREN:])

    url = client.page_url(page)
    print(url)
    return page
