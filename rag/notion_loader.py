"""Notion API loader — fetches all pages from a Notion database as LoadedDocuments."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterator

import httpx
from notion_client import Client

from .loaders import LoadedDocument

_NOTION_VERSION = "2022-06-28"
_BASE_URL = "https://api.notion.com/v1"


def _slug(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text[:60].strip("-") or "untitled"


def _property_to_text(value: dict) -> str:
    t = value.get("type", "")
    if t == "title":
        return "".join(rt["plain_text"] for rt in value["title"])
    if t == "rich_text":
        return "".join(rt["plain_text"] for rt in value["rich_text"])
    if t == "select":
        s = value.get("select")
        return s["name"] if s else ""
    if t == "multi_select":
        return ", ".join(o["name"] for o in value.get("multi_select", []))
    if t == "date":
        d = value.get("date")
        if not d:
            return ""
        return d["start"] + (f" → {d['end']}" if d.get("end") else "")
    if t == "number":
        n = value.get("number")
        return str(n) if n is not None else ""
    if t == "checkbox":
        return "Yes" if value.get("checkbox") else "No"
    if t == "url":
        return value.get("url") or ""
    if t == "email":
        return value.get("email") or ""
    if t == "phone_number":
        return value.get("phone_number") or ""
    if t == "people":
        return ", ".join(p.get("name", "") for p in value.get("people", []))
    if t == "status":
        s = value.get("status")
        return s["name"] if s else ""
    return ""


def _page_title(page: dict) -> str:
    for prop in page["properties"].values():
        if prop.get("type") == "title":
            return "".join(rt["plain_text"] for rt in prop["title"])
    return page["id"]


def _blocks_to_text(client: Client, page_id: str) -> str:
    lines = []
    cursor = None
    while True:
        kwargs: dict = {"block_id": page_id, "page_size": 100}
        if cursor:
            kwargs["start_cursor"] = cursor
        resp = client.blocks.children.list(**kwargs)
        for block in resp["results"]:
            t = block.get("type", "")
            content = block.get(t, {})
            rich = content.get("rich_text", [])
            text = "".join(rt["plain_text"] for rt in rich)
            if text:
                lines.append(text)
        if not resp.get("has_more"):
            break
        cursor = resp["next_cursor"]
    return "\n".join(lines)


def load_notion_database(
    database_id: str | None = None,
    api_key: str | None = None,
    fetch_page_content: bool = True,
) -> Iterator[LoadedDocument]:
    """Fetch all pages from a Notion database, yielding one LoadedDocument per page."""
    api_key = api_key or os.environ.get("NOTION_API_KEY")
    if not api_key:
        raise RuntimeError("NOTION_API_KEY is not set. Add it to .env.")

    database_id = database_id or os.environ.get("NOTION_DATABASE_ID")
    if not database_id:
        raise RuntimeError("NOTION_DATABASE_ID is not set. Add it to .env.")

    database_id = database_id.replace("-", "")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Notion-Version": _NOTION_VERSION,
        "Content-Type": "application/json",
    }
    # notion-client is used only for block fetching (blocks.children.list works fine)
    notion = Client(auth=api_key)

    cursor = None
    while True:
        body: dict = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        response = httpx.post(
            f"{_BASE_URL}/databases/{database_id}/query",
            headers=headers,
            json=body,
            timeout=30,
        ).raise_for_status().json()

        for page in response["results"]:
            title = _page_title(page)

            lines = [f"Title: {title}"]
            for prop_name, prop_value in page["properties"].items():
                if prop_value.get("type") == "title":
                    continue
                text = _property_to_text(prop_value)
                if text:
                    lines.append(f"{prop_name}: {text}")

            if fetch_page_content:
                body = _blocks_to_text(notion, page["id"])
                if body:
                    lines.append("")
                    lines.append(body)

            yield LoadedDocument(
                source=Path(f"notion_{_slug(title)}.notion"),
                text="\n".join(lines),
                sheet=title,
            )

        if not response.get("has_more"):
            break
        cursor = response["next_cursor"]
