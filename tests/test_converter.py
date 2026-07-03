from src.md2notion.converter import (
    ConversionResult,
    LocalImage,
    _map_language,
    convert,
    parse_inline,
)


# ---------- inline ----------


def test_inline_bold_italic_code():
    rt = parse_inline("보통 **굵게** *기울임* `코드`")
    texts = [n["text"]["content"] for n in rt]
    assert "굵게" in texts and "기울임" in texts and "코드" in texts
    bold = next(n for n in rt if n["text"]["content"] == "굵게")
    assert bold["annotations"]["bold"] is True
    code = next(n for n in rt if n["text"]["content"] == "코드")
    assert code["annotations"]["code"] is True


def test_inline_link():
    rt = parse_inline("[문서](https://example.com) 참고")
    link = next(n for n in rt if n["text"]["content"] == "문서")
    assert link["text"]["link"]["url"] == "https://example.com"


def test_inline_chunks_long_text():
    rt = parse_inline("a" * 4500)
    assert [len(n["text"]["content"]) for n in rt] == [2000, 2000, 500]


def test_map_language_alias_and_fallback():
    assert _map_language("py") == "python"
    assert _map_language("sh") == "shell"
    assert _map_language("mermaid") == "mermaid"
    assert _map_language("madeuplang") == "plain text"
    assert _map_language("") == "plain text"


# ---------- blocks ----------


def test_headings_map_to_notion_levels():
    blocks = convert("# h1\n\n## h2\n\n### h3\n\n#### h4\n").blocks
    types = [b["type"] for b in blocks]
    assert types == ["heading_1", "heading_2", "heading_3", "heading_3"]


def test_fenced_code_block_with_language():
    blocks = convert("```python\nx = 1\n```\n").blocks
    assert blocks[0]["type"] == "code"
    assert blocks[0]["code"]["language"] == "python"
    assert blocks[0]["code"]["rich_text"][0]["text"]["content"] == "x = 1"


def test_mermaid_code_block_preserved():
    blocks = convert("```mermaid\nflowchart TB\n  A --> B\n```\n").blocks
    assert blocks[0]["code"]["language"] == "mermaid"


def test_bulleted_and_numbered_list():
    blocks = convert("- a\n- b\n\n1. one\n2. two\n").blocks
    types = [b["type"] for b in blocks]
    assert types == [
        "bulleted_list_item",
        "bulleted_list_item",
        "numbered_list_item",
        "numbered_list_item",
    ]


def test_nested_list_becomes_children():
    blocks = convert("- parent\n  - child\n").blocks
    assert blocks[0]["type"] == "bulleted_list_item"
    children = blocks[0]["bulleted_list_item"]["children"]
    assert children[0]["bulleted_list_item"]["rich_text"][0]["text"]["content"] == "child"


def test_gfm_alert_becomes_callout():
    blocks = convert("> [!WARNING]\n> 조심하세요\n").blocks
    assert blocks[0]["type"] == "callout"
    assert blocks[0]["callout"]["icon"]["emoji"] == "⚠️"
    assert "조심하세요" in blocks[0]["callout"]["rich_text"][0]["text"]["content"]


def test_note_alert_is_info_icon():
    blocks = convert("> [!NOTE]\n> 메모\n").blocks
    assert blocks[0]["callout"]["icon"]["emoji"] == "ℹ️"


def test_plain_blockquote_becomes_quote():
    blocks = convert("> 인용문\n> 이어짐\n").blocks
    assert blocks[0]["type"] == "quote"


def test_divider():
    blocks = convert("위\n\n---\n\n아래\n").blocks
    assert any(b["type"] == "divider" for b in blocks)


def test_table_converts_with_header():
    md = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n"
    blocks = convert(md).blocks
    table = blocks[0]
    assert table["type"] == "table"
    assert table["table"]["table_width"] == 2
    assert table["table"]["has_column_header"] is True
    rows = table["table"]["children"]
    assert len(rows) == 3  # header + 2 body
    assert rows[0]["table_row"]["cells"][0][0]["text"]["content"] == "a"


def test_external_image_becomes_image_block():
    blocks = convert("![alt](https://e.com/x.png)\n").blocks
    assert blocks[0]["type"] == "image"
    assert blocks[0]["image"]["external"]["url"] == "https://e.com/x.png"


def test_local_image_becomes_upload_placeholder():
    result = convert("![diagram](img/d.png)\n")
    assert result.images == [LocalImage(filename="d.png", path="img/d.png")]
    blk = result.blocks[0]
    assert blk["type"] == "image"
    assert blk["image"]["type"] == "file_upload"
    assert blk["image"]["file_upload"]["id"] is None
    assert blk["_local"] == "img/d.png"  # publisher가 업로드 후 채우고 제거


def test_toc_flag_prepends_table_of_contents():
    blocks = convert("# h\n", toc=True).blocks
    assert blocks[0]["type"] == "table_of_contents"


def test_toc_marker_in_text():
    blocks = convert("[TOC]\n\n# h\n").blocks
    assert blocks[0]["type"] == "table_of_contents"


def test_paragraph_accumulates_lines():
    blocks = convert("첫째 줄\n둘째 줄\n\n다른 문단\n").blocks
    paras = [b for b in blocks if b["type"] == "paragraph"]
    assert len(paras) == 2
    assert "첫째 줄\n둘째 줄" == paras[0]["paragraph"]["rich_text"][0]["text"]["content"]


def test_full_document_smoke():
    md = (
        "# 제목\n\n본문 **굵게** 그리고 `inline`.\n\n"
        "```python\nx = 1\n```\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n"
        "> [!NOTE]\n> 메모\n\n"
        "- 항목1\n- 항목2\n\n"
        "![d](https://e.com/d.png)\n"
    )
    result = convert(md, toc=True)
    assert isinstance(result, ConversionResult)
    types = [b["type"] for b in result.blocks]
    assert types[0] == "table_of_contents"
    assert "heading_1" in types
    assert "code" in types
    assert "table" in types
    assert "callout" in types
    assert "image" in types
