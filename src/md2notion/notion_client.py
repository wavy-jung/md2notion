"""Notion API 접근 모듈.

Integration Token으로 Notion REST API(https://api.notion.com/v1)를 호출한다.
표준 라이브러리 urllib만 사용(외부 의존성 없음).

Usage::

    from src.md2notion.notion_client import NotionClient

    c = NotionClient()
    page = c.create_page(title="제목", parent_id="<page_id>", children=blocks)
    c.append_children(page["id"], more_blocks)

인증: `.env`의 `NOTION_API_TOKEN`(secret_xxx 형식 integration token).
Notion-Version 헤더 필수(기본 2022-06-28).
"""

from __future__ import annotations

import json
import mimetypes
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import requests

DEFAULT_BASE_URL = "https://api.notion.com/v1"
# 파일 업로드(File Upload API)와 file_upload 블록 참조를 지원하는 버전.
# 구버전(2022-06-28)은 외부 URL 이미지만 가능하다.
DEFAULT_NOTION_VERSION = "2025-09-03"
_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"

# Notion API 요청당 최대 블록 수
MAX_CHILDREN = 100


def _load_env_file(path: Path = _ENV_PATH) -> dict[str, str]:
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


class NotionError(RuntimeError):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"Notion API error {status} for {url}: {body[:500]}")
        self.status = status
        self.body = body
        self.url = url


class NotionClient:
    """Notion REST API 얇은 래퍼."""

    def __init__(
        self,
        token: str | None = None,
        base_url: str | None = None,
        notion_version: str | None = None,
        timeout: int = 30,
    ):
        env = _load_env_file()
        self.token = token or os.environ.get("NOTION_API_TOKEN") or env.get("NOTION_API_TOKEN")
        if not self.token:
            raise EnvironmentError(
                "NOTION_API_TOKEN이 없습니다. .env나 환경변수에 설정하세요."
            )
        self.base_url = (
            base_url or os.environ.get("NOTION_BASE_URL") or env.get("NOTION_BASE_URL") or DEFAULT_BASE_URL
        ).rstrip("/")
        self.notion_version = (
            notion_version
            or os.environ.get("NOTION_VERSION")
            or env.get("NOTION_VERSION")
            or DEFAULT_NOTION_VERSION
        )
        self.timeout = timeout

    # ---------- low-level HTTP ----------

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": self.notion_version,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise NotionError(e.code, e.read().decode("utf-8", errors="replace"), url) from None
        except urllib.error.URLError as e:
            raise NotionError(0, f"URL error: {e.reason}", url) from None
        except TimeoutError as e:
            raise NotionError(0, f"timeout after {self.timeout}s: {e}", url) from None
        if not raw:
            return {}
        return json.loads(raw)

    # ---------- helpers ----------

    @staticmethod
    def _title_rich_text(title: str) -> list[dict]:
        return [{"type": "text", "text": {"content": title}}]

    def _database_title_prop(self, database_id: str) -> str:
        """데이터베이스의 title 타입 속성 이름을 조회(없으면 'Name')."""
        db = self._request("GET", f"/databases/{database_id}")
        for name, prop in (db.get("properties") or {}).items():
            if prop.get("type") == "title":
                return name
        return "Name"

    # ---------- read ----------

    def retrieve_page(self, page_id: str) -> dict[str, Any]:
        return self._request("GET", f"/pages/{page_id}")

    def list_children(self, block_id: str, page_size: int = 100) -> list[dict[str, Any]]:
        """블록(페이지)의 직속 자식 블록 전체(페이지네이션 처리)."""
        out: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {"page_size": page_size}
            if cursor:
                params["start_cursor"] = cursor
            res = self._request("GET", f"/blocks/{block_id}/children", params=params)
            out.extend(res.get("results", []))
            if not res.get("has_more"):
                break
            cursor = res.get("next_cursor")
        return out

    # ---------- write ----------

    def create_page(
        self,
        title: str,
        parent_id: str | None = None,
        database_id: str | None = None,
        children: list[dict] | None = None,
    ) -> dict[str, Any]:
        """페이지 생성. parent는 page_id 또는 database_id 중 하나.

        children은 최대 100개까지만 넣고, 초과분은 create 후 append_children로.
        """
        if database_id:
            parent = {"database_id": database_id}
            prop_name = self._database_title_prop(database_id)
        elif parent_id:
            parent = {"page_id": parent_id}
            prop_name = "title"
        else:
            raise ValueError("parent_id 또는 database_id가 필요합니다.")

        payload: dict[str, Any] = {
            "parent": parent,
            "properties": {prop_name: {"title": self._title_rich_text(title)}},
        }
        if children:
            payload["children"] = children[:MAX_CHILDREN]
        return self._request("POST", "/pages", body=payload)

    def update_page_title(self, page_id: str, title: str) -> dict[str, Any]:
        """페이지 title 속성 갱신. title 속성 이름은 페이지 부모에 따라 다를 수 있어 조회."""
        page = self.retrieve_page(page_id)
        prop_name = "title"
        for name, prop in (page.get("properties") or {}).items():
            if prop.get("type") == "title":
                prop_name = name
                break
        payload = {"properties": {prop_name: {"title": self._title_rich_text(title)}}}
        return self._request("PATCH", f"/pages/{page_id}", body=payload)

    def append_children(self, block_id: str, blocks: list[dict]) -> None:
        """자식 블록 추가. 100개 초과 시 자동 분할해 순차 append."""
        for start in range(0, len(blocks), MAX_CHILDREN):
            chunk = blocks[start : start + MAX_CHILDREN]
            if chunk:
                self._request("PATCH", f"/blocks/{block_id}/children", body={"children": chunk})

    def delete_block(self, block_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/blocks/{block_id}")

    # ---------- file upload (로컬 이미지/파일) ----------

    def create_file_upload(self, filename: str, content_type: str) -> dict[str, Any]:
        """1단계: File Upload 객체 생성. id를 반환."""
        return self._request(
            "POST", "/file_uploads", body={"filename": filename, "content_type": content_type}
        )

    def send_file_upload(self, upload_id: str, file_path: str, content_type: str | None = None) -> dict[str, Any]:
        """2단계: 실제 파일 내용을 multipart로 전송(`file` 필드). requests 사용."""
        url = f"{self.base_url}/file_uploads/{upload_id}/send"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Notion-Version": self.notion_version,
        }
        name = os.path.basename(file_path)
        ctype = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        with open(file_path, "rb") as fh:
            resp = requests.post(
                url,
                headers=headers,
                files={"file": (name, fh, ctype)},
                timeout=self.timeout,
            )
        if resp.status_code >= 400:
            raise NotionError(resp.status_code, resp.text, url)
        return resp.json()

    def upload_file(self, file_path: str) -> str:
        """로컬 파일을 업로드하고 file_upload id를 반환(생성 + 전송 2단계).

        업로드 후 1시간 내에 블록/페이지에 연결해야 하며, 미연결 시 archive된다.
        """
        name = os.path.basename(file_path)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        created = self.create_file_upload(name, ctype)
        self.send_file_upload(created["id"], file_path, ctype)
        return created["id"]

    def clear_children(self, block_id: str) -> int:
        """페이지의 기존 자식 블록을 모두 삭제(본문 초기화). 삭제 수 반환."""
        children = self.list_children(block_id)
        for child in children:
            self.delete_block(child["id"])
        return len(children)

    def page_url(self, page: dict[str, Any]) -> str:
        return page.get("url") or f"https://www.notion.so/{str(page.get('id', '')).replace('-', '')}"


# ---------- CLI (빠른 조회용) ----------


def _cli(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Quick Notion page reader")
    parser.add_argument("page_id", help="Notion page id")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--children", action="store_true", help="자식 블록 타입 나열")
    mode.add_argument("--json", action="store_true", help="페이지 전체 JSON")
    args = parser.parse_args(argv)

    c = NotionClient()
    page = c.retrieve_page(args.page_id)

    if args.json:
        json.dump(page, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return 0
    if args.children:
        for b in c.list_children(args.page_id):
            print(f"{b.get('type')}\t{b.get('id')}")
        return 0

    print(f"URL:   {c.page_url(page)}")
    print(f"ID:    {page.get('id')}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
