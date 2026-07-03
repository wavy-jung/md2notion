"""md2notion 커맨드라인 인터페이스."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .converter import convert
from .frontmatter import split_frontmatter
from .publisher import publish


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="md2notion")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("publish", help="마크다운을 변환해 Notion에 발행")
    p.add_argument("file")
    p.add_argument("--parent", dest="parent_id", help="부모 페이지 id (신규 생성)")
    p.add_argument("--database", dest="database_id", help="부모 데이터베이스 id (신규 생성)")
    p.add_argument("--page-id", dest="page_id", help="갱신할 기존 페이지 id")
    p.add_argument("--title")
    p.add_argument("--toc", action="store_true", default=None)
    p.add_argument("--dry-run", action="store_true")

    c = sub.add_parser("convert", help="변환 결과(Notion 블록 JSON)만 출력")
    c.add_argument("file")
    c.add_argument("--toc", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "publish":
        publish(
            args.file,
            parent_id=args.parent_id,
            database_id=args.database_id,
            page_id=args.page_id,
            title=args.title,
            toc=args.toc,
            dry_run=args.dry_run,
        )
    elif args.cmd == "convert":
        meta, body = split_frontmatter(Path(args.file).read_text())
        want_toc = args.toc or bool(meta.get("toc"))
        result = convert(body, toc=want_toc)
        print(json.dumps(result.blocks, ensure_ascii=False, indent=2))
    return 0
