"""角色卡导出：内部卡结构 → SillyTavern chara_card_v2 JSON。

仅做字段映射与结构装配；不做提示词注入、不写文件。导出的 JSON 可被
SillyTavern 及兼容前端作为 V2 角色卡导入。世界书条目按 V2 character_book
entries（dict）形态转换，禁用位默认开启（内部库不保留禁用条目）。
"""

from __future__ import annotations

from typing import Any

SPEC = "chara_card_v2"
SPEC_VERSION = "2.0"


def _world_entry_to_v2(entry: dict[str, Any], index: int) -> dict[str, Any]:
    """内部世界书条目 → ST V2 character_book 单条。"""
    keys = entry.get("keys") or []
    content = entry.get("content") or ""
    comment = entry.get("comment") or ""
    return {
        "keys": [str(k) for k in keys] if isinstance(keys, list) else [],
        "content": str(content),
        "comment": str(comment),
        "constant": bool(entry.get("constant", False)),
        "order": int(entry.get("order") or 0),
        "enabled": True,
        "selective": False,
        "position": 0,
        "disable": False,
        "use_regex": False,
        "id": str(entry.get("id") or index),
        "extensions": {},
    }


def _worldbook_to_v2(worldbook: Any) -> dict[str, Any]:
    """内部 worldbook 列表 → V2 character_book（entries 为 dict，键为条目 id）。"""
    entries: dict[str, Any] = {}
    if not isinstance(worldbook, list):
        return {"entries": entries}
    for index, entry in enumerate(worldbook):
        if not isinstance(entry, dict):
            continue
        v2_entry = _world_entry_to_v2(entry, index)
        entries[v2_entry["id"]] = v2_entry
    return {"entries": entries}


def export_card_to_st_v2(card: dict[str, Any]) -> dict[str, Any]:
    """把内部角色卡序列化为 chara_card_v2 兼容 dict。

    输入缺字段时按空串 / 空列表兜底，不抛异常；未知内部字段不进入导出体。
    """
    if not isinstance(card, dict):
        card = {}

    def _text(key: str) -> str:
        value = card.get(key)
        return value if isinstance(value, str) else ""

    greetings = card.get("greetings")
    if not isinstance(greetings, list):
        greetings = []
    tags = card.get("tags")
    if not isinstance(tags, list):
        tags = []

    data: dict[str, Any] = {
        "name": _text("name"),
        "description": _text("description"),
        "personality": _text("personality"),
        "scenario": _text("scenario"),
        "first_mes": _text("first_mes"),
        "mes_example": _text("mes_example"),
        "system_prompt": _text("system_prompt"),
        "post_history_instructions": _text("post_history_instructions"),
        "alternate_greetings": [str(g) for g in greetings if isinstance(g, str)],
        "character_book": _worldbook_to_v2(card.get("worldbook")),
        "tags": [str(t) for t in tags if isinstance(t, str)],
        "creator": _text("creator"),
        "character_version": _text("character_version"),
        "extensions": {},
    }
    return {"spec": SPEC, "spec_version": SPEC_VERSION, "data": data}
