"""领域模型与纯逻辑：角色卡、会话档案、话术片段、人设装配。

本模块不依赖 N.E.K.O SDK，可在无宿主环境下单测。
"""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Iterable
from typing import Any

# ── 长度上限（防超长文本撑爆 store / 提示词）──────────────────────────────
MAX_NAME = 80
MAX_DESCRIPTION = 8000
MAX_PERSONALITY = 2000
MAX_SCENARIO = 4000
MAX_FIRST_MES = 4000
MAX_MES_EXAMPLE = 6000
MAX_SYSTEM_PROMPT = 4000
MAX_POST_HISTORY = 4000
MAX_NOTE_TEXT = 2000
MAX_SNIPPET = 1000
MAX_LABEL = 40
MAX_TAG = 30
MAX_WORLD_CONTENT = 4000
MAX_TAGS = 12
MAX_WORLD_ENTRIES = 200

AFFECTION_MIN = -100
AFFECTION_MAX = 100

_TAG_RE = re.compile(r"[0-9A-Za-z_\-\u4e00-\u9fff]{1,30}")
_WS_RE = re.compile(r"[ \t]+")


def now_ts() -> int:
    return int(time.time())


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def sanitize_text(value: Any, limit: int, keep_newlines: bool = True) -> str:
    """定界外部可控文本：去控制字符、限长；正文保留换行，标签/标签类折叠空白。"""
    text = "" if value is None else str(value)
    text = "".join(ch if ch >= " " or ch in ("\n", "\t") else " " for ch in text)
    if keep_newlines:
        lines = [_WS_RE.sub(" ", line).strip() for line in text.split("\n")]
        text = "\n".join(lines)
    else:
        text = " ".join(text.split())
    return text.strip()[:limit]


def sanitize_tag(value: Any) -> str:
    tag = " ".join(str(value or "").split())[:MAX_TAG]
    return tag if _TAG_RE.fullmatch(tag) else ""


def normalize_tags(values: Any) -> list[str]:
    """标签白名单：中文/字母/数字/下划线/短横线，去重保序，上限 MAX_TAGS。"""
    if isinstance(values, str):
        values = re.split(r"[,，;；]", values)
    elif not isinstance(values, (list, tuple)):
        values = []
    tags: list[str] = []
    for raw in values or []:
        tag = sanitize_tag(raw)
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= MAX_TAGS:
            break
    return tags


def normalize_keys(values: Any) -> list[str]:
    if isinstance(values, str):
        values = re.split(r"[,，;；]", values)
    elif not isinstance(values, (list, tuple)):
        values = []
    keys: list[str] = []
    for raw in values or []:
        key = " ".join(str(raw or "").split())[:MAX_TAG]
        if key and key not in keys:
            keys.append(key)
    return keys[:12]


def clamp_affection(value: Any) -> int:
    try:
        return clamp(int(value), AFFECTION_MIN, AFFECTION_MAX)
    except (TypeError, ValueError, OverflowError):
        return 0


def safe_order(value: Any, default: int = 0) -> int:
    """把世界书排序值归一为安全 int；非数值 / NaN / 越界回退默认值，不抛异常。"""
    try:
        return clamp(int(value), 0, 9999)
    except (TypeError, ValueError, OverflowError):
        return default


def normalize_greetings(values: Any) -> list[str]:
    """开场白列表归一：字符串包成单元素，非列表丢弃；逐条定界，上限 10 条。"""
    if isinstance(values, str):
        values = [values] if values.strip() else []
    elif not isinstance(values, (list, tuple)):
        values = []
    return [
        sanitize_text(g, MAX_FIRST_MES) for g in values if str(g).strip()
    ][:10]


def _empty_session(affection: int = 0) -> dict[str, Any]:
    return {
        "affection": clamp_affection(affection),
        "summary": "",
        "notes": [],
        "updated_at": now_ts(),
    }


def make_note(text: str, tag: str = "", pinned: bool = False) -> dict[str, Any]:
    return {
        "id": new_id(),
        "text": sanitize_text(text, MAX_NOTE_TEXT),
        "tag": sanitize_tag(tag),
        "pinned": bool(pinned),
        "created_at": now_ts(),
    }


def make_world_entry(
    keys: Iterable[Any] | None = None,
    content: str = "",
    comment: str = "",
    constant: bool = False,
    order: int = 0,
) -> dict[str, Any]:
    return {
        "id": new_id(),
        "keys": normalize_keys(keys or []),
        "content": sanitize_text(content, MAX_WORLD_CONTENT),
        "comment": sanitize_text(comment, MAX_LABEL),
        "constant": bool(constant),
        "order": safe_order(order),
    }


def make_snippet(label: str, snippet: str, card_id: str | None = None) -> dict[str, Any]:
    return {
        "id": new_id(),
        "label": sanitize_text(label, MAX_LABEL, keep_newlines=False),
        "snippet": sanitize_text(snippet, MAX_SNIPPET),
        "card_id": card_id or None,
        "created_at": now_ts(),
    }


def make_card(fields: dict[str, Any], source: str = "local", affection: int = 0) -> dict[str, Any]:
    """按白名单字段构造一张角色卡；未知字段忽略。"""
    f = fields or {}
    worldbook: list[dict[str, Any]] = []
    for entry in f.get("worldbook") or []:
        if isinstance(entry, dict):
            worldbook.append(
                make_world_entry(
                    keys=entry.get("keys"),
                    content=entry.get("content", ""),
                    comment=entry.get("comment", ""),
                    constant=bool(entry.get("constant", False)),
                    order=entry.get("order", 0),
                )
            )
    card: dict[str, Any] = {
        "id": new_id(),
        "name": sanitize_text(f.get("name", ""), MAX_NAME, keep_newlines=False),
        "description": sanitize_text(f.get("description", ""), MAX_DESCRIPTION),
        "personality": sanitize_text(f.get("personality", ""), MAX_PERSONALITY),
        "scenario": sanitize_text(f.get("scenario", ""), MAX_SCENARIO),
        "first_mes": sanitize_text(f.get("first_mes", ""), MAX_FIRST_MES),
        "mes_example": sanitize_text(f.get("mes_example", ""), MAX_MES_EXAMPLE),
        "system_prompt": sanitize_text(f.get("system_prompt", ""), MAX_SYSTEM_PROMPT),
        "post_history_instructions": sanitize_text(
            f.get("post_history_instructions", ""), MAX_POST_HISTORY
        ),
        "greetings": normalize_greetings(f.get("greetings")),
        "worldbook": worldbook[:MAX_WORLD_ENTRIES],
        "tags": normalize_tags(f.get("tags")),
        "creator": sanitize_text(f.get("creator", ""), MAX_LABEL, keep_newlines=False),
        "character_version": sanitize_text(
            f.get("character_version", ""), MAX_LABEL, keep_newlines=False
        ),
        "source": source if source in ("local", "st_import") else "local",
        "session": _empty_session(affection),
        "created_at": now_ts(),
        "updated_at": now_ts(),
    }
    return card


def update_card_fields(card: dict[str, Any], fields: dict[str, Any]) -> list[str]:
    """把可编辑字段写回卡片；返回实际被更新的字段名。"""
    f = fields or {}
    applied: list[str] = []
    text_fields = {
        "name": (MAX_NAME, False),
        "description": (MAX_DESCRIPTION, True),
        "personality": (MAX_PERSONALITY, True),
        "scenario": (MAX_SCENARIO, True),
        "first_mes": (MAX_FIRST_MES, True),
        "mes_example": (MAX_MES_EXAMPLE, True),
        "system_prompt": (MAX_SYSTEM_PROMPT, True),
        "post_history_instructions": (MAX_POST_HISTORY, True),
    }
    # 先在本地汇总新值，全部归一成功后再一次性写回卡片；
    # 避免中途抛异常时文本字段已落内存、留下半截修改。
    updates: dict[str, Any] = {}
    for key, (limit, keep_nl) in text_fields.items():
        if key in f:
            cleaned = sanitize_text(f[key], limit, keep_newlines=keep_nl)
            # 角色名不允许被清空：清洗后为空则保留原值，不覆盖。
            if key == "name" and not cleaned:
                continue
            updates[key] = cleaned
            applied.append(key)
    if "tags" in f:
        updates["tags"] = normalize_tags(f["tags"])
        applied.append("tags")
    if "greetings" in f:
        updates["greetings"] = normalize_greetings(f["greetings"])
        applied.append("greetings")
    if "worldbook" in f and isinstance(f["worldbook"], list):
        updates["worldbook"] = [
            make_world_entry(
                keys=e.get("keys"),
                content=e.get("content", ""),
                comment=e.get("comment", ""),
                constant=bool(e.get("constant", False)),
                order=e.get("order", 0),
            )
            for e in f["worldbook"]
            if isinstance(e, dict)
        ][:MAX_WORLD_ENTRIES]
        applied.append("worldbook")
    for key, value in updates.items():
        card[key] = value
    if applied:
        card["updated_at"] = now_ts()
    return applied


def brief_card(card: dict[str, Any]) -> dict[str, Any]:
    sess = card.get("session") or {}
    return {
        "id": card.get("id"),
        "name": card.get("name", ""),
        "tags": card.get("tags", []),
        "source": card.get("source", "local"),
        "creator": card.get("creator", ""),
        "character_version": card.get("character_version", ""),
        "affection": sess.get("affection", 0),
        "note_count": len(sess.get("notes", [])),
        "worldbook_count": len(card.get("worldbook", [])),
        "has_greeting": bool(card.get("first_mes") or card.get("greetings")),
        "updated_at": card.get("updated_at", 0),
    }


def search_cards(cards: list[dict[str, Any]], query: str = "") -> list[dict[str, Any]]:
    q = " ".join((query or "").lower().split())
    if not q:
        return list(cards)
    out: list[dict[str, Any]] = []
    for card in cards:
        hay = " ".join(
            [
                str(card.get("name", "")),
                " ".join(card.get("tags", [])),
                str(card.get("description", "")),
                str(card.get("personality", "")),
                str(card.get("scenario", "")),
            ]
        ).lower()
        if all(part in hay for part in q.split()):
            out.append(card)
    return out


def assemble_persona(
    card: dict[str, Any],
    include_worldbook: bool = True,
    include_example: bool = False,
) -> dict[str, Any]:
    """装配给模型采用的角色人设。

    返回 {name, system_prompt, persona_text, worldbook_entries, greeting}；
    persona_text 按 ST 提示词顺序拼接：描述 → 性格 → 场景 → 常驻世界书 →（可选）示例对话。
    """
    if not card:
        return {"name": "", "system_prompt": "", "persona_text": "",
                "worldbook_entries": [], "greeting": ""}

    blocks: list[str] = []
    for key in ("description", "personality", "scenario"):
        text = str(card.get(key, "") or "").strip()
        if text:
            blocks.append(text)

    worldbook: list[dict[str, Any]] = []
    if include_worldbook:
        entries = sorted(
            (e for e in card.get("worldbook", []) if e.get("constant")),
            key=lambda e: e.get("order", 0),
        )
        for entry in entries:
            content = str(entry.get("content", "") or "").strip()
            if content:
                worldbook.append(entry)
                blocks.append(content)

    if include_example and str(card.get("mes_example", "") or "").strip():
        blocks.append(str(card["mes_example"]).strip())

    persona_text = "\n\n".join(b for b in blocks if b)
    system_prompt = str(card.get("system_prompt", "") or "").strip()
    greeting = str(card.get("first_mes", "") or (card.get("greetings") or [""])[0] or "")

    return {
        "name": str(card.get("name", "") or ""),
        "system_prompt": system_prompt,
        "persona_text": persona_text,
        "worldbook_entries": worldbook,
        "greeting": greeting,
    }
