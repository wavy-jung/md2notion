from src.md2notion.frontmatter import split_frontmatter


def test_no_frontmatter_returns_empty_meta():
    meta, body = split_frontmatter("# 제목\n내용\n")
    assert meta == {}
    assert body == "# 제목\n내용\n"


def test_parses_frontmatter():
    text = "---\npage_id: '123'\ntitle: T\ntoc: true\n---\n본문\n"
    meta, body = split_frontmatter(text)
    assert meta["page_id"] == "123"
    assert meta["title"] == "T"
    assert meta["toc"] is True
    assert body == "본문\n"


def test_unterminated_frontmatter_is_ignored():
    text = "---\npage_id: 1\n본문 없음\n"
    meta, body = split_frontmatter(text)
    assert meta == {}
    assert body == text


def test_non_mapping_frontmatter_ignored():
    text = "---\n- a\n- b\n---\n본문\n"
    meta, body = split_frontmatter(text)
    assert meta == {}
    assert body == "본문\n"
