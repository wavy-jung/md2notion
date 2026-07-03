import pytest

from src.md2notion.publisher import publish


class FakeClient:
    def __init__(self, title_prop="title"):
        self.created = None
        self.appended = []      # (block_id, blocks)
        self.cleared = []       # page_id
        self.title_updated = None
        self.uploaded = []      # file_path
        self._title_prop = title_prop

    def upload_file(self, file_path):
        self.uploaded.append(file_path)
        return f"fileid-{len(self.uploaded)}"

    def create_page(self, title, parent_id=None, database_id=None, children=None):
        self.created = {
            "title": title,
            "parent_id": parent_id,
            "database_id": database_id,
            "children": children or [],
        }
        return {"id": "new1", "url": "https://www.notion.so/new1"}

    def update_page_title(self, page_id, title):
        self.title_updated = {"page_id": page_id, "title": title}
        return {"id": page_id}

    def clear_children(self, page_id):
        self.cleared.append(page_id)
        return 0

    def append_children(self, block_id, blocks):
        self.appended.append((block_id, blocks))

    def retrieve_page(self, page_id):
        return {"id": page_id, "url": f"https://www.notion.so/{page_id}"}

    def page_url(self, page):
        return page.get("url", "")


def _write(tmp_path, text, name="doc.md"):
    p = tmp_path / name
    p.write_text(text)
    return str(p)


def test_publish_creates_under_parent(tmp_path):
    md = "---\nparent_id: 'par1'\ntitle: 새 페이지\n---\n# 새 페이지\n내용\n"
    client = FakeClient()
    publish(_write(tmp_path, md), client=client)
    assert client.created["title"] == "새 페이지"
    assert client.created["parent_id"] == "par1"


def test_publish_with_page_id_updates_in_place(tmp_path):
    md = "---\npage_id: '777'\n---\n# 제목\n내용\n"
    client = FakeClient()
    publish(_write(tmp_path, md), client=client)
    assert client.created is None
    assert client.cleared == ["777"]
    assert client.title_updated["page_id"] == "777"
    assert client.appended[0][0] == "777"


def test_publish_requires_target(tmp_path):
    md = "# 제목\n내용\n"
    client = FakeClient()
    with pytest.raises(SystemExit):
        publish(_write(tmp_path, md), client=client)


def test_cli_title_overrides_frontmatter(tmp_path):
    md = "---\nparent_id: p\ntitle: FM제목\n---\n내용\n"
    client = FakeClient()
    publish(_write(tmp_path, md), title="CLI제목", client=client)
    assert client.created["title"] == "CLI제목"


def test_create_appends_overflow_beyond_100(tmp_path):
    # 120개 문단 → create에 100개, append로 20개
    body = "\n\n".join(f"문단 {i}" for i in range(120))
    md = "---\nparent_id: p\ntitle: 큰문서\n---\n" + body + "\n"
    client = FakeClient()
    publish(_write(tmp_path, md), client=client)
    assert len(client.created["children"]) == 100
    assert client.appended and len(client.appended[0][1]) == 20


def test_dry_run_does_not_call_client(tmp_path, capsys):
    md = "---\npage_id: '1'\n---\n# t\n내용\n"
    client = FakeClient()
    publish(_write(tmp_path, md), client=client, dry_run=True)
    assert client.created is None and client.appended == [] and client.cleared == []
    out = capsys.readouterr().out
    assert "[dry-run]" in out and "내용" in out


def test_local_image_uploaded_and_id_filled(tmp_path):
    (tmp_path / "img").mkdir()
    (tmp_path / "img" / "d.png").write_bytes(b"\x89PNG")
    md = "---\nparent_id: p\ntitle: t\n---\n![d](img/d.png)\n"
    client = FakeClient()
    publish(_write(tmp_path, md), client=client)
    assert client.uploaded == [str(tmp_path / "img" / "d.png")]
    img_block = client.created["children"][0]
    assert img_block["image"]["file_upload"]["id"] == "fileid-1"
    assert "_local" not in img_block  # 내부 키 제거 확인


def test_missing_local_image_raises(tmp_path):
    md = "---\nparent_id: p\ntitle: t\n---\n![d](img/missing.png)\n"
    client = FakeClient()
    with pytest.raises(SystemExit):
        publish(_write(tmp_path, md), client=client)
