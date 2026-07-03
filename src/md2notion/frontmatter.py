"""마크다운 상단 YAML front matter 파싱."""

from __future__ import annotations

import yaml


def split_frontmatter(text: str) -> tuple[dict, str]:
    """`---`로 둘러싼 YAML front matter를 분리해 (메타 dict, 본문)을 반환.

    front matter가 없거나 매핑이 아니면 ({}, 원문)을 반환한다.
    """
    if not text.startswith("---"):
        return {}, text

    lines = text.splitlines(keepends=True)
    end = None
    for i in range(1, len(lines)):
        if lines[i].rstrip("\r\n") == "---":
            end = i
            break
    if end is None:
        return {}, text

    fm = "".join(lines[1:end])
    body = "".join(lines[end + 1 :])
    try:
        meta = yaml.safe_load(fm)
    except yaml.YAMLError:
        meta = None
    if not isinstance(meta, dict):
        return {}, body.lstrip("\n")
    return meta, body.lstrip("\n")
