"""领域模型与纯逻辑：角色卡、会话档案、话术片段、人设装配。

本模块不依赖 N.E.K.O SDK，可在无宿主环境下单测。
"""

from __future__ import annotations

import re
import time
import unicodedata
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

# 标签白名单：任意语言的字母 / 数字 / 组合标记（含中文、日文假名、韩文谚文、泰文、天城文、
# 带变音符的拉丁字母等，即 Unicode 类别 L* / N* / M*）、下划线、短横线；先做 NFC 归一，
# 避免分解形式（e + 组合重音）被误丢。判定走 unicodedata 而不是 ``\w``：Python 的 ``\w``
# 不含组合标记，会把泰文 / 天城文的元音符号剔掉甚至切断标签（"กีฬา" 被切成两段）。
_MARK_CATEGORIES = ("L", "N", "M")
_WS_RE = re.compile(r"[ \t]+")
# 标签 / 触发词分隔符：兼容中英文逗号、分号与顿号
_SPLIT_RE = re.compile(r"[,，;；、]")
MAX_KEYS = 12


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


def _is_tag_char(ch: str) -> bool:
    return ch in "-_" or unicodedata.category(ch)[0] in _MARK_CATEGORIES


def sanitize_tag(value: Any) -> str:
    tag = unicodedata.normalize("NFC", " ".join(str(value or "").split()))[:MAX_TAG]
    return tag if tag and all(_is_tag_char(ch) for ch in tag) else ""


def normalize_tags(values: Any) -> list[str]:
    """标签白名单归一：任意语言字母 / 数字 / 下划线 / 短横线，去重保序，上限 MAX_TAGS。

    字符串与列表元素都按逗号 / 分号 / 顿号切分：面板或模型传入 ``["猫，傲娇"]``
    这类"一个元素里塞多个标签"的输入时，不会整条被白名单丢弃。
    """
    tags: list[str] = []
    for raw in _split_values(values):
        tag = sanitize_tag(raw)
        if tag and tag not in tags:
            tags.append(tag)
        if len(tags) >= MAX_TAGS:
            break
    return tags


def _split_values(values: Any) -> list[Any]:
    """把字符串 / 列表形态的多值输入统一拆成扁平的原始项列表；非可迭代值回退为空。"""
    if isinstance(values, str):
        items: list[Any] = _SPLIT_RE.split(values)
    elif isinstance(values, (list, tuple)):
        items = []
        for item in values:
            items.extend(_SPLIT_RE.split(item) if isinstance(item, str) else [item])
    else:
        items = []
    return [item for item in items if item is not None]


def normalize_keys(values: Any) -> list[str]:
    keys: list[str] = []
    for raw in _split_values(values):
        key = " ".join(str(raw or "").split())[:MAX_TAG]
        if key and key not in keys:
            keys.append(key)
    return keys[:MAX_KEYS]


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
    """开场白列表归一：字符串包成单元素，非列表丢弃；逐条定界，上限 10 条。

    只保留非空字符串：``None`` / 数字等脏元素直接丢弃，而不是被 ``str()`` 成
    "None" / "42" 或产出空字符串开场白。
    """
    if isinstance(values, str):
        values = [values] if values.strip() else []
    elif not isinstance(values, (list, tuple)):
        values = []
    greetings: list[str] = []
    for raw in values:
        if not isinstance(raw, str) or not raw.strip():
            continue
        text = sanitize_text(raw, MAX_FIRST_MES)
        if text:
            greetings.append(text)
    return greetings[:10]


def repair_world_entry(entry: dict[str, Any]) -> dict[str, Any]:
    """归一单条世界书条目的字段类型（加载路径用，不改写已有 id、不截断正文）。

    写入路径经 ``make_world_entry`` 已经归一；但持久化状态被手改或由旧版本写入时，
    ``order`` 可能是字符串 / NaN、``keys`` 可能不是列表、``constant`` 可能是字符串，
    会在人设装配与剧场包装配的排序 / 过滤处抛 TypeError。
    """
    entry["keys"] = normalize_keys(entry.get("keys"))
    entry["content"] = entry["content"] if isinstance(entry.get("content"), str) else ""
    entry["comment"] = entry["comment"] if isinstance(entry.get("comment"), str) else ""
    raw_constant = entry.get("constant", False)
    if isinstance(raw_constant, str):
        entry["constant"] = raw_constant.strip().lower() in {"1", "true", "yes", "on"}
    else:
        entry["constant"] = bool(raw_constant)
    entry["order"] = safe_order(entry.get("order", 0))
    entry_id = entry.get("id")
    if not isinstance(entry_id, str) or not entry_id.strip():
        entry_id = new_id()
    entry["id"] = entry_id
    return entry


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
        "source": source if source in ("local", "st_import", "theater_import") else "local",
        "session": _empty_session(affection),
        "created_at": now_ts(),
        "updated_at": now_ts(),
    }
    return card


# 导入保真度检查用：字段 → (上限, 是否保留换行)。与 make_card 同源，避免两处上限不一致。
_IMPORT_TEXT_LIMITS: dict[str, tuple[int, bool]] = {
    "name": (MAX_NAME, False),
    "description": (MAX_DESCRIPTION, True),
    "personality": (MAX_PERSONALITY, True),
    "scenario": (MAX_SCENARIO, True),
    "first_mes": (MAX_FIRST_MES, True),
    "mes_example": (MAX_MES_EXAMPLE, True),
    "system_prompt": (MAX_SYSTEM_PROMPT, True),
    "post_history_instructions": (MAX_POST_HISTORY, True),
}

_IMPORT_FIELD_LABELS = {
    "name": "角色名",
    "description": "描述",
    "personality": "性格",
    "scenario": "场景",
    "first_mes": "开场白",
    "mes_example": "示例对话",
    "system_prompt": "系统提示",
    "post_history_instructions": "历史后置指令",
}


def import_loss_warnings(fields: dict[str, Any], card: dict[str, Any]) -> list[str]:
    """对比导入原文与落库结果，列出被静默丢弃的内容（只报告，不改写）。

    ``make_card`` 会按上限截断文本、丢弃超出的世界书条目；调用方据此把「导入成功但内容变短」
    如实告诉用户，而不是让用户以为整份设定都在卡里。
    """
    f = fields or {}
    warnings: list[str] = []
    for key, (limit, keep_newlines) in _IMPORT_TEXT_LIMITS.items():
        value = f.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        cleaned = sanitize_text(value, 10**9, keep_newlines=keep_newlines)
        if len(cleaned) > limit:
            label = _IMPORT_FIELD_LABELS.get(key, key)
            warnings.append(f"{label}原文 {len(cleaned)} 字符，超出上限 {limit} 字符，已截断保存")
    raw_book = f.get("worldbook")
    entries = [entry for entry in raw_book if isinstance(entry, dict)] if isinstance(raw_book, list) else []
    if len(entries) > MAX_WORLD_ENTRIES:
        warnings.append(
            f"世界书原文 {len(entries)} 条，超出上限 {MAX_WORLD_ENTRIES} 条，"
            f"已丢弃末尾 {len(entries) - MAX_WORLD_ENTRIES} 条"
        )
    stored_book = card.get("worldbook") if isinstance(card, dict) else None
    if isinstance(stored_book, list) and isinstance(raw_book, list) and len(stored_book) < len(entries):
        # 条目本身结构可用但落库后仍变少（上限之外的原因）：同样如实报数。
        already = any("世界书原文" in item for item in warnings)
        if not already:
            warnings.append(f"世界书落库 {len(stored_book)} 条，原文可用条目 {len(entries)} 条")
    return warnings


def update_card_fields(card: dict[str, Any], fields: dict[str, Any]) -> list[str]:
    """把可编辑字段写回卡片；返回实际被更新的字段名。"""
    f = fields or {}
    text_fields = {
        "name": (MAX_NAME, False),
        "description": (MAX_DESCRIPTION, True),
        "personality": (MAX_PERSONALITY, True),
        "scenario": (MAX_SCENARIO, True),
        "first_mes": (MAX_FIRST_MES, True),
        "mes_example": (MAX_MES_EXAMPLE, True),
        "system_prompt": (MAX_SYSTEM_PROMPT, True),
        "post_history_instructions": (MAX_POST_HISTORY, True),
        "creator": (MAX_LABEL, False),
    }
    # 先在本地汇总新值，全部归一成功后再一次性写回卡片；
    # 避免中途抛异常时文本字段已落内存、留下半截修改。
    # 清洗后与原值相同的字段不计入 applied、不刷新 updated_at：
    # 面板原样保存表单或模型重复回写时，不应让列表排序 / 草稿失效判断误以为卡片被改过。
    updates: dict[str, Any] = {}
    for key, (limit, keep_nl) in text_fields.items():
        if key in f:
            cleaned = sanitize_text(f[key], limit, keep_newlines=keep_nl)
            # 角色名不允许被清空：清洗后为空则保留原值，不覆盖。
            if key == "name" and not cleaned:
                continue
            if cleaned != card.get(key):
                updates[key] = cleaned
    if "tags" in f:
        new_tags = normalize_tags(f["tags"])
        if new_tags != list(card.get("tags") or []):
            updates["tags"] = new_tags
    if "greetings" in f:
        new_greetings = normalize_greetings(f["greetings"])
        if new_greetings != list(card.get("greetings") or []):
            updates["greetings"] = new_greetings
    if "worldbook" in f and isinstance(f["worldbook"], list):
        new_worldbook = [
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
        # 世界书条目每次重建都会生成新 id，比较时只看内容签名。
        if _worldbook_signature(new_worldbook) != _worldbook_signature(card.get("worldbook")):
            updates["worldbook"] = new_worldbook
    applied = list(updates)
    for key, value in updates.items():
        card[key] = value
    if applied:
        card["updated_at"] = now_ts()
    return applied


def _worldbook_signature(entries: Any) -> list[tuple[Any, ...]]:
    """世界书内容签名：忽略条目 id，只比较归一后的业务字段。"""
    signature: list[tuple[Any, ...]] = []
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        signature.append((
            tuple(normalize_keys(entry.get("keys"))),
            entry.get("content") if isinstance(entry.get("content"), str) else "",
            entry.get("comment") if isinstance(entry.get("comment"), str) else "",
            bool(entry.get("constant")),
            safe_order(entry.get("order", 0)),
        ))
    return signature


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


def search_cards(cards: list[dict[str, Any]], query: Any = "") -> list[dict[str, Any]]:
    # query 可能由模型传入数字 / 列表等非字符串，统一转成字符串再过滤，不在 .lower() 处崩溃。
    q = " ".join(str("" if query is None else query).lower().split())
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
            key=lambda e: safe_order(e.get("order", 0)),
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
