"""角色卡导出序列化测试：内部卡 → SillyTavern chara_card_v2 JSON。"""

from __future__ import annotations

from neko_tavern import card_exporter, card_importer
from neko_tavern import tavern_model as model


def _card() -> dict:
    return model.make_card({
        "name": "露娜",
        "description": "月之少女",
        "personality": "温柔",
        "scenario": "学院",
        "first_mes": "晚上好",
        "mes_example": "示例对话",
        "system_prompt": "系统提示",
        "post_history_instructions": "历史指令",
        "greetings": ["招呼语"],
        "tags": ["猫", "夜"],
        "creator": "测试作者",
        "character_version": "1.0",
        "worldbook": [
            {"keys": ["麦茶"], "content": "麦茶总是温的。", "constant": True, "order": 1},
        ],
    })


def test_export_top_level_spec() -> None:
    v2 = card_exporter.export_card_to_st_v2(_card())
    assert v2["spec"] == "chara_card_v2"
    assert v2["spec_version"] == "2.0"
    data = v2["data"]
    assert data["name"] == "露娜"
    assert data["description"] == "月之少女"
    assert data["personality"] == "温柔"
    assert data["scenario"] == "学院"
    assert data["first_mes"] == "晚上好"
    assert data["mes_example"] == "示例对话"
    assert data["system_prompt"] == "系统提示"
    assert data["post_history_instructions"] == "历史指令"
    assert data["alternate_greetings"] == ["招呼语"]
    assert data["tags"] == ["猫", "夜"]
    assert data["creator"] == "测试作者"
    assert data["character_version"] == "1.0"


def test_export_worldbook_entries_are_array_with_insertion_order() -> None:
    """ST 的 convertCharacterBook 直接对 character_book.entries 调 forEach：
    必须是数组，顺序读 insertion_order，位置读 position 的 before_char / after_char。"""
    v2 = card_exporter.export_card_to_st_v2(_card())
    book = v2["data"]["character_book"]
    assert isinstance(book["entries"], list)
    assert book["extensions"] == {}
    assert len(book["entries"]) == 1
    entry = book["entries"][0]
    assert entry["keys"] == ["麦茶"]
    assert entry["content"] == "麦茶总是温的。"
    assert entry["constant"] is True
    assert entry["insertion_order"] == 1
    assert entry["enabled"] is True
    assert entry["position"] == "before_char"
    assert entry["extensions"] == {}
    assert entry["secondary_keys"] == []
    # V2 规范外的历史字段不再出现在导出体里（ST 侧按 enabled/insertion_order 读）。
    assert "order" not in entry
    assert "disable" not in entry


def test_exported_entry_keeps_required_v2_fields() -> None:
    entry = card_exporter.export_card_to_st_v2(_card())["data"]["character_book"]["entries"][0]
    required = {"keys", "content", "extensions", "enabled", "insertion_order"}
    assert required <= set(entry)
    assert isinstance(entry["insertion_order"], int)
    assert isinstance(entry["keys"], list)


def test_export_worldbook_round_trips_through_importer() -> None:
    """导出体必须能被自家导入器原样吃回去：数组 entries + insertion_order 回填 order。"""
    parsed = card_importer.parse_st_card(card_exporter.export_card_to_st_v2(_card()))
    worldbook = parsed["card"]["worldbook"]
    assert len(worldbook) == 1
    assert worldbook[0]["keys"] == ["麦茶"]
    assert worldbook[0]["content"] == "麦茶总是温的。"
    assert worldbook[0]["order"] == 1
    assert parsed["meta"]["worldbook_entries"] == 1


def test_export_empty_card_does_not_raise() -> None:
    v2 = card_exporter.export_card_to_st_v2({})
    data = v2["data"]
    assert data["name"] == ""
    assert data["tags"] == []
    assert data["alternate_greetings"] == []
    assert data["character_book"] == {"entries": [], "extensions": {}}


def test_export_unknown_fields_are_dropped() -> None:
    card = _card()
    card["session"] = {"affection": 50, "notes": []}
    card["id"] = "abc123"
    v2 = card_exporter.export_card_to_st_v2(card)
    assert "session" not in v2["data"]
    assert "id" not in v2["data"]
