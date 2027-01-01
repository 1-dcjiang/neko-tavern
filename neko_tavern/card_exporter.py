"""角色卡导出：内部卡结构 → SillyTavern chara_card_v2 JSON。

仅做字段映射与结构装配；不做提示词注入、不写文件。导出的 JSON 可被
SillyTavern 及兼容前端作为 V2 角色卡导入。世界书条目按 V2 character_book
entries（数组）形态转换：每条带 ``insertion_order`` 与 ``extensions``、位置取
``before_char``，与 ST ``convertCharacterBook`` 的读法一致；禁用位默认开启
（内部库不保留禁用条目）。
"""

from __future__ import annotations

from typing import Any

SPEC = "chara_card_v2"
SPEC_VERSION = "2.0"


def _entry_order(entry: dict[str, Any]) -> int:
    """内部 order → V2 insertion_order；脏值按 0 处理，导出不因一条坏数据整体失败。"""
    try:
        return int(entry.get("order") or 0)
    except (TypeError, ValueError):
        return 0


def _world_entry_to_v2(entry: dict[str, Any], index: int) -> dict[str, Any]:
    """内部世界书条目 → ST V2 character_book 单条。

    ST 的 ``convertCharacterBook`` 直接对 ``entries`` 调 ``forEach``、按
    ``insertion_order`` 取顺序、``position`` 取 ``before_char`` / ``after_char``；
    早期版本导出成 dict + ``order`` + 数字 position，SillyTavern 一导入就抛错。
    """
    keys = entry.get("keys") or []
    content = entry.get("content") or ""
    comment = entry.get("comment") or ""
    return {
        "keys": [str(k) for k in keys] if isinstance(keys, list) else [],
        "content": str(content),
        "extensions": {},
        "enabled": True,
        "insertion_order": _entry_order(entry),
        "name": str(comment),
        "comment": str(comment),
        "selective": False,
        "secondary_keys": [],
        "constant": bool(entry.get("constant", False)),
        "position": "before_char",
        "id": index,
    }


def _worldbook_to_v2(worldbook: Any) -> dict[str, Any]:
    """内部 worldbook 列表 → V2 character_book（entries 为数组，id 取条目下标）。"""
    entries: list[dict[str, Any]] = []
    if not isinstance(worldbook, list):
        return {"entries": entries, "extensions": {}}
    for index, entry in enumerate(worldbook):
        if not isinstance(entry, dict):
            continue
        entries.append(_world_entry_to_v2(entry, index))
    return {"entries": entries, "extensions": {}}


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
