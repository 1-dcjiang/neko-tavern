"""角色卡导出序列化测试：内部卡 → SillyTavern chara_card_v2 JSON。"""

from __future__ import annotations

from neko_tavern import card_exporter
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


def test_export_worldbook_to_entries_dict() -> None:
    v2 = card_exporter.export_card_to_st_v2(_card())
    entries = v2["data"]["character_book"]["entries"]
    assert isinstance(entries, dict)
    assert len(entries) == 1
    entry = next(iter(entries.values()))
    assert entry["keys"] == ["麦茶"]
    assert entry["content"] == "麦茶总是温的。"
    assert entry["constant"] is True
    assert entry["order"] == 1
    assert entry["enabled"] is True
    assert entry["disable"] is False


def test_export_empty_card_does_not_raise() -> None:
    v2 = card_exporter.export_card_to_st_v2({})
    data = v2["data"]
    assert data["name"] == ""
    assert data["tags"] == []
    assert data["alternate_greetings"] == []
    assert data["character_book"] == {"entries": {}}


def test_export_unknown_fields_are_dropped() -> None:
    card = _card()
    card["session"] = {"affection": 50, "notes": []}
    card["id"] = "abc123"
    v2 = card_exporter.export_card_to_st_v2(card)
    assert "session" not in v2["data"]
    assert "id" not in v2["data"]
