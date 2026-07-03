"""마크다운 → Notion 블록(JSON) 변환.

Notion API는 마크업 문자열이 아니라 블록 객체(JSON) 배열을 받는다.
따라서 이 변환기는 마크다운을 줄 단위로 파싱해 Notion block dict 리스트를 만든다.

- 순수 함수(네트워크 무관). `convert()`가 진입점.
- inline(굵게/기울임/코드/취소선/링크)은 rich_text 배열로 변환.
- Notion 제약: rich_text.content ≤ 2000자 → 자동 분할.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

MAX_TEXT = 2000  # Notion rich_text.content 최대 길이

# GFM alert 타입 → (아이콘 emoji, Notion callout color)
ALERT_CALLOUT = {
    "NOTE": ("ℹ️", "blue_background"),
    "INFO": ("ℹ️", "blue_background"),
    "TIP": ("💡", "green_background"),
    "IMPORTANT": ("❗", "purple_background"),
    "WARNING": ("⚠️", "yellow_background"),
    "CAUTION": ("🔥", "red_background"),
}

# Notion code 블록이 인식하는 언어(일부). 그 외는 "plain text"로 폴백.
_NOTION_LANGS = {
    "abap", "arduino", "bash", "basic", "c", "clojure", "coffeescript", "c++",
    "c#", "css", "dart", "diff", "docker", "elixir", "elm", "erlang", "flow",
    "fortran", "fsharp", "gherkin", "glsl", "go", "graphql", "groovy", "haskell",
    "html", "java", "javascript", "json", "julia", "kotlin", "latex", "less",
    "lisp", "livescript", "lua", "makefile", "markdown", "markup", "matlab",
    "mermaid", "nix", "objective-c", "ocaml", "pascal", "perl", "php",
    "plain text", "powershell", "prolog", "protobuf", "python", "r", "reason",
    "ruby", "rust", "sass", "scala", "scheme", "scss", "shell", "sql", "swift",
    "typescript", "vb.net", "verilog", "vhdl", "visual basic", "webassembly",
    "xml", "yaml",
}
_LANG_ALIAS = {
    "sh": "shell", "zsh": "shell", "console": "shell",
    "py": "python", "js": "javascript", "jsx": "javascript",
    "ts": "typescript", "tsx": "typescript", "yml": "yaml",
    "md": "markdown", "cpp": "c++", "cc": "c++", "cs": "c#", "csharp": "c#",
    "golang": "go", "rb": "ruby", "text": "plain text", "txt": "plain text",
    "": "plain text",
}


def _map_language(lang: str) -> str:
    lang = (lang or "").strip().lower()
    lang = _LANG_ALIAS.get(lang, lang)
    return lang if lang in _NOTION_LANGS else "plain text"


@dataclass
class LocalImage:
    """로컬 이미지 참조. Notion API는 로컬 업로드 미지원이라 발행 시 경고 대상."""

    filename: str
    path: str


@dataclass
class ConversionResult:
    blocks: list[dict] = field(default_factory=list)
    images: list[LocalImage] = field(default_factory=list)


# ---------- inline (rich_text) ----------


def _rt(content: str, *, bold=False, italic=False, strike=False, code=False, link=None) -> dict:
    node: dict = {"type": "text", "text": {"content": content}}
    if link:
        node["text"]["link"] = {"url": link}
    ann = {}
    if bold:
        ann["bold"] = True
    if italic:
        ann["italic"] = True
    if strike:
        ann["strikethrough"] = True
    if code:
        ann["code"] = True
    if ann:
        node["annotations"] = ann
    return node


def _emit_text(content: str, bold, italic, strike, link, code=False) -> list[dict]:
    """평문 조각을 rich_text로. 2000자 초과 시 분할."""
    if not content:
        return []
    out = []
    for i in range(0, len(content), MAX_TEXT):
        chunk = content[i : i + MAX_TEXT]
        out.append(_rt(chunk, bold=bold, italic=italic, strike=strike, code=code, link=link))
    return out


_INLINE_RE = re.compile(
    r"(?P<code>`+[^`]+`+)"
    r"|(?P<image>!\[[^\]]*\]\([^)\s]+(?:\s+\"[^\"]*\")?\))"
    r"|(?P<link>\[[^\]]+\]\([^)\s]+(?:\s+\"[^\"]*\")?\))"
    r"|(?P<bold>\*\*.+?\*\*|__.+?__)"
    r"|(?P<italic>\*[^*\s][^*]*?\*|_[^_\s][^_]*?_)"
    r"|(?P<strike>~~.+?~~)"
)


def parse_inline(text: str, bold=False, italic=False, strike=False, link=None) -> list[dict]:
    """inline 마크다운을 Notion rich_text 배열로 변환(중첩 1단계 이상 재귀 지원)."""
    out: list[dict] = []
    pos = 0
    for m in _INLINE_RE.finditer(text):
        if m.start() > pos:
            out.extend(_emit_text(text[pos : m.start()], bold, italic, strike, link))
        kind = m.lastgroup
        tok = m.group()
        if kind == "code":
            out.extend(_emit_text(tok.strip("`"), bold, italic, strike, link, code=True))
        elif kind == "image":
            alt = re.match(r"!\[([^\]]*)\]", tok).group(1)
            out.extend(_emit_text(alt, bold, italic, strike, link))
        elif kind == "link":
            lm = re.match(r"\[([^\]]+)\]\(([^)\s]+)", tok)
            out.extend(parse_inline(lm.group(1), bold, italic, strike, link=lm.group(2)))
        elif kind == "bold":
            out.extend(parse_inline(tok[2:-2], True, italic, strike, link))
        elif kind == "italic":
            out.extend(parse_inline(tok[1:-1], bold, True, strike, link))
        elif kind == "strike":
            out.extend(parse_inline(tok[2:-2], bold, italic, True, link))
        pos = m.end()
    if pos < len(text):
        out.extend(_emit_text(text[pos:], bold, italic, strike, link))
    return out


# ---------- block builders ----------


def _block(btype: str, payload: dict) -> dict:
    return {"object": "block", "type": btype, btype: payload}


def _paragraph(rich):
    return _block("paragraph", {"rich_text": rich})


def _heading(level: int, rich):
    level = min(max(level, 1), 3)
    return _block(f"heading_{level}", {"rich_text": rich})


def _list_item(ordered: bool, rich):
    btype = "numbered_list_item" if ordered else "bulleted_list_item"
    return _block(btype, {"rich_text": rich})


def _code_block(code_text: str, language: str):
    rich = _emit_text(code_text, False, False, False, None)
    return _block("code", {"rich_text": rich, "language": _map_language(language)})


def _quote(rich):
    return _block("quote", {"rich_text": rich})


def _callout(rich, emoji: str, color: str):
    return _block(
        "callout",
        {"rich_text": rich, "icon": {"type": "emoji", "emoji": emoji}, "color": color},
    )


def _divider():
    return _block("divider", {})


def _image(url: str):
    return _block("image", {"type": "external", "external": {"url": url}})


def _image_local(path: str):
    """로컬 이미지 플레이스홀더. 발행 시 publisher가 파일을 업로드해 id를 채운다.

    `_local`은 Notion API로 보내기 전에 publisher가 제거하는 내부 전용 키.
    """
    blk = _block("image", {"type": "file_upload", "file_upload": {"id": None}})
    blk["_local"] = path
    return blk


def _toc():
    return _block("table_of_contents", {})


def _table(rows: list[list[str]], has_header: bool):
    width = max((len(r) for r in rows), default=1)
    children = []
    for r in rows:
        cells = [parse_inline(c) for c in r]
        while len(cells) < width:
            cells.append([])
        children.append({"type": "table_row", "table_row": {"cells": cells}})
    return _block(
        "table",
        {
            "table_width": width,
            "has_column_header": has_header,
            "has_row_header": False,
            "children": children,
        },
    )


# ---------- line predicates ----------

_FENCE_RE = re.compile(r"^(`{3,}|~{3,})\s*([A-Za-z0-9+#.\-]*)\s*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_DIVIDER_RE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
_BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^(\s*)(\d+)\.\s+(.*)$")
_ALERT_RE = re.compile(r"^\s*>\s*\[!(NOTE|TIP|INFO|IMPORTANT|WARNING|CAUTION)\]\s*$", re.I)
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
_IMAGE_ONLY_RE = re.compile(r"^\s*!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)\s*$")
_TOC_RE = re.compile(r"^[ \t]*\[TOC\][ \t]*$", re.M | re.I)
_EXTERNAL_PREFIXES = ("http://", "https://", "data:")


def _strip_toc(md_text: str) -> tuple[str, bool]:
    found = bool(_TOC_RE.search(md_text))
    return _TOC_RE.sub("", md_text), found


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    return bool(re.match(r"^\|?[\s:|-]+\|?$", s)) and "---" in s


def _split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _starts_other_block(line: str) -> bool:
    return bool(
        not line.strip()
        or _FENCE_RE.match(line)
        or _HEADING_RE.match(line)
        or _DIVIDER_RE.match(line)
        or _BULLET_RE.match(line)
        or _NUMBERED_RE.match(line)
        or _QUOTE_RE.match(line.strip() and line or "")  # blockquote/alert
        or _IMAGE_ONLY_RE.match(line)
    )


# ---------- list parsing (nesting by indent) ----------


def _collect_list(lines, i, n, base_indent):
    items: list[dict] = []
    while i < n:
        line = lines[i]
        if not line.strip():
            break
        indent = len(line) - len(line.lstrip())
        bm = _BULLET_RE.match(line)
        nm = _NUMBERED_RE.match(line)
        if not (bm or nm) or indent < base_indent:
            break
        if indent > base_indent:
            if items:
                child_blocks, i = _collect_list(lines, i, n, indent)
                key = items[-1]["type"]
                items[-1][key].setdefault("children", []).extend(child_blocks)
                continue
            base_indent = indent
        ordered = nm is not None
        content = nm.group(3) if ordered else bm.group(2)
        items.append(_list_item(ordered, parse_inline(content)))
        i += 1
    return items, i


# ---------- main ----------


def convert(md_text: str, *, toc: bool = False) -> ConversionResult:
    """마크다운을 Notion 블록 리스트로 변환."""
    md_text, toc_marker = _strip_toc(md_text)
    lines = md_text.splitlines()
    n = len(lines)
    blocks: list[dict] = []
    images: list[LocalImage] = []
    i = 0

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # fenced code
        fm = _FENCE_RE.match(line)
        if fm:
            marker, lang = fm.group(1), fm.group(2)
            char, mlen = marker[0], len(marker)
            body = []
            i += 1
            while i < n:
                s = lines[i].strip()
                if s and set(s) <= {char} and len(s) >= mlen:
                    i += 1
                    break
                body.append(lines[i])
                i += 1
            blocks.append(_code_block("\n".join(body), lang))
            continue

        # GFM alert → callout
        am = _ALERT_RE.match(line)
        if am:
            typ = am.group(1).upper()
            emoji, color = ALERT_CALLOUT.get(typ, ("💬", "gray_background"))
            i += 1
            body = []
            while i < n and _QUOTE_RE.match(lines[i]) and lines[i].strip().startswith(">"):
                body.append(_QUOTE_RE.match(lines[i]).group(1))
                i += 1
            text = "\n".join(body).strip()
            blocks.append(_callout(parse_inline(text), emoji, color))
            continue

        # heading
        hm = _HEADING_RE.match(line)
        if hm:
            blocks.append(_heading(len(hm.group(1)), parse_inline(hm.group(2).strip())))
            i += 1
            continue

        # divider
        if _DIVIDER_RE.match(line):
            blocks.append(_divider())
            i += 1
            continue

        # table (header + separator + rows)
        if "|" in line and i + 1 < n and _is_table_sep(lines[i + 1]):
            header = _split_row(line)
            rows = [header]
            i += 2
            while i < n and lines[i].strip() and "|" in lines[i] and not _is_table_sep(lines[i]):
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append(_table(rows, has_header=True))
            continue

        # image-only line
        im = _IMAGE_ONLY_RE.match(line)
        if im:
            alt, src = im.group(1), im.group(2)
            if src.startswith(_EXTERNAL_PREFIXES):
                blocks.append(_image(src))
            else:
                images.append(LocalImage(filename=PurePosixPath(src).name, path=src))
                blocks.append(_image_local(src))
            i += 1
            continue

        # bullet / numbered list
        if _BULLET_RE.match(line) or _NUMBERED_RE.match(line):
            indent = len(line) - len(line.lstrip())
            items, i = _collect_list(lines, i, n, indent)
            blocks.extend(items)
            continue

        # blockquote (non-alert)
        if _QUOTE_RE.match(line) and line.strip().startswith(">"):
            body = []
            while i < n and lines[i].strip().startswith(">"):
                body.append(_QUOTE_RE.match(lines[i]).group(1))
                i += 1
            blocks.append(_quote(parse_inline("\n".join(body).strip())))
            continue

        # paragraph (accumulate until a blank line or new block starts)
        para = [line]
        i += 1
        while i < n and lines[i].strip():
            nxt = lines[i]
            if (
                _FENCE_RE.match(nxt)
                or _HEADING_RE.match(nxt)
                or _DIVIDER_RE.match(nxt)
                or _BULLET_RE.match(nxt)
                or _NUMBERED_RE.match(nxt)
                or nxt.strip().startswith(">")
                or _IMAGE_ONLY_RE.match(nxt)
                or ("|" in nxt and i + 1 < n and _is_table_sep(lines[i + 1]))
            ):
                break
            para.append(nxt)
            i += 1
        blocks.append(_paragraph(parse_inline("\n".join(para).strip())))

    if toc or toc_marker:
        blocks.insert(0, _toc())

    return ConversionResult(blocks=blocks, images=images)
