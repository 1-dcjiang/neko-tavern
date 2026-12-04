"""领域模型纯逻辑测试：定界、标签白名单、人设装配、搜索。"""

from __future__ import annotations

from neko_tavern import tavern_model as model


def test_sanitize_text_truncates_and_strips_control_chars() -> None:
    raw = "  hello\x00world\n\tline2  "
    assert model.sanitize_text(raw, 100) == "hello world\nline2"
    assert model.sanitize_text("x" * 100, 10) == "x" * 10


def test_sanitize_text_collapses_whitespace_without_newlines() -> None:
    assert model.sanitize_text("a   b\n c", 100, keep_newlines=False) == "a b c"


def test_normalize_tags_splits_dedupes_and_whitelists() -> None:
    tags = model.normalize_tags(["猫娘", "猫娘", "bad tag!", "饮品", "，饮品", "a-b", "c_d"])
    assert tags == ["猫娘", "饮品", "a-b", "c_d"]


def test_normalize_tags_accepts_string_input() -> None:
    assert model.normalize_tags("猫娘, 饮品；科技") == ["猫娘", "饮品", "科技"]


def test_clamp_affection_bounds_and_invalid() -> None:
    assert model.clamp_affection(150) == 100
    assert model.clamp_affection(-200) == -100
    assert model.clamp_affection(42) == 42
    assert model.clamp_affection("abc") == 0


def test_make_card_maps_known_fields_and_ignores_unknown() -> None:
    card = model.make_card({
        "name": "露娜",
        "description": "月之少女",
        "personality": "温柔",
        "scenario": "学院",
        "first_mes": "晚上好",
        "mes_example": "{{user}}: 你好\n{{char}}: 你好",
        "system_prompt": "保持角色",
        "tags": ["猫", "夜"],
        "greetings": ["开场一", "  ", "开场二"],
        "worldbook": [{"keys": ["月亮"], "content": "月亮代表夜晚", "constant": True}],
        "unknown_field": "应被忽略",
    })
    assert card["name"] == "露娜"
    assert card["description"] == "月之少女"
    assert card["tags"] == ["猫", "夜"]
    assert card["greetings"] == ["开场一", "开场二"]
    assert len(card["worldbook"]) == 1
    assert card["worldbook"][0]["keys"] == ["月亮"]
    assert card["source"] == "local"
    assert "unknown_field" not in card
    assert card["session"]["affection"] == 0


def test_update_card_fields_reports_applied_keys() -> None:
    card = model.make_card({"name": "旧名", "description": "旧描述"})
    applied = model.update_card_fields(card, {
        "name": "新名",
        "personality": "冷静",
        "tags": ["新标签"],
        "unknown": "x",
    })
    assert applied == ["name", "personality", "tags"]
    assert card["name"] == "新名"
    assert card["personality"] == "冷静"
    assert card["tags"] == ["新标签"]


def test_brief_card_counts_notes_and_worldbook() -> None:
    card = model.make_card({"name": "露娜"})
    card["session"]["notes"] = [{"id": "n1"}, {"id": "n2"}]
    card["worldbook"] = [{"id": "w1"}, {"id": "w2"}, {"id": "w3"}]
    brief = model.brief_card(card)
    assert brief["note_count"] == 2
    assert brief["worldbook_count"] == 3
    assert brief["has_greeting"] is False


def test_search_cards_requires_all_query_tokens() -> None:
    cards = [
        model.make_card({"name": "露娜", "tags": ["夜"], "description": "月之少女"}),
        model.make_card({"name": "赛琳娜", "tags": ["昼"], "description": "阳光少女"}),
    ]
    assert [c["name"] for c in model.search_cards(cards, "月 少女")] == ["露娜"]
    assert model.search_cards(cards, "") == cards


def test_assemble_persona_includes_only_constant_worldbook_sorted() -> None:
    card = model.make_card({"name": "露娜", "description": "描述", "personality": "性格", "scenario": "场景"})
    card["worldbook"] = [
        {"id": "w1", "keys": ["月"], "content": "夜之条目", "constant": True, "order": 5},
        {"id": "w2", "keys": ["星"], "content": "触发条目", "constant": False, "order": 1},
        {"id": "w3", "keys": ["日"], "content": "常驻条目", "constant": True, "order": 1},
    ]
    persona = model.assemble_persona(card, include_worldbook=True, include_example=False)
    assert persona["name"] == "露娜"
    assert "夜之条目" in persona["persona_text"]
    assert "常驻条目" in persona["persona_text"]
    assert "触发条目" not in persona["persona_text"]
    # 常驻条目按 order 升序：order=1 在前
    assert persona["persona_text"].index("常驻条目") < persona["persona_text"].index("夜之条目")


def test_assemble_persona_optional_example_and_greeting_fallback() -> None:
    card = model.make_card({"name": "露娜", "mes_example": "示例对话", "greetings": ["备选开场"]})
    without_example = model.assemble_persona(card, include_example=False)
    assert "示例对话" not in without_example["persona_text"]
    with_example = model.assemble_persona(card, include_example=True)
    assert "示例对话" in with_example["persona_text"]
    assert without_example["greeting"] == "备选开场"


def test_assemble_persona_empty_card() -> None:
    persona = model.assemble_persona(None)
    assert persona == {"name": "", "system_prompt": "", "persona_text": "",
                       "worldbook_entries": [], "greeting": ""}


def test_worldbook_order_coerces_unsafe_types_without_raising() -> None:
    # 字符串数字可转；列表 / None / NaN 等非法类型回退默认 0，不抛 ValueError/TypeError
    card = model.make_card({
        "name": "脏卡",
        "worldbook": [
            {"keys": ["a"], "content": "字符串 order", "order": "3"},
            {"keys": ["b"], "content": "列表 order", "order": [1, 2]},
            {"keys": ["c"], "content": "None order", "order": None},
        ],
    })
    orders = [e["order"] for e in card["worldbook"]]
    assert orders == [3, 0, 0]


def test_normalize_tags_handles_non_iterable_without_raising() -> None:
    assert model.normalize_tags(123) == []
    assert model.normalize_tags(None) == []
    # 列表内的数字元素规范化为合法数字标签，不抛 TypeError
    assert model.normalize_tags(["猫", 42]) == ["猫", "42"]


def test_normalize_keys_handles_non_iterable_without_raising() -> None:
    assert model.normalize_keys(123) == []
    assert model.normalize_keys(None) == []
    assert model.normalize_keys("月亮, 星空") == ["月亮", "星空"]
    assert model.normalize_keys(["月", "星", "月"]) == ["月", "星"]


def test_normalize_greetings_wraps_string_and_drops_garbage() -> None:
    assert model.normalize_greetings("单条开场") == ["单条开场"]
    assert model.normalize_greetings(None) == []
    assert model.normalize_greetings(123) == []
    card = model.make_card({"name": "卡", "greetings": "字符串开场白"})
    assert card["greetings"] == ["字符串开场白"]


def test_update_card_rejects_empty_name_keeps_original() -> None:
    card = model.make_card({"name": "原名"})
    applied = model.update_card_fields(card, {"name": "   ", "description": "新描述"})
    assert "name" not in applied
    assert card["name"] == "原名"
    assert card["description"] == "新描述"


def test_tags_accept_other_scripts_and_nfc_normalization() -> None:
    """标签白名单覆盖任意语言字母（日文假名 / 韩文 / 带变音符拉丁字母），分解形式经 NFC 归一后保留。"""
    for tag in ("ツンデレ", "츤데레", "café", "Éclair", "猫娘-01_x"):
        assert model.sanitize_tag(tag) == tag, tag
    # 分解形式（e + 组合重音）与组合形式归一后是同一个标签
    assert model.sanitize_tag("cafe\u0301") == "café"
    # 空格 / 符号 / emoji 仍被拒绝
    for bad in ("has space", "a/b", "tag!", "🐱"):
        assert model.sanitize_tag(bad) == "", bad


def test_tags_keep_combining_marks_in_abugida_scripts() -> None:
    """泰文 / 天城文的元音符号是组合标记（Unicode M*）：``\\w`` 不含它们，旧正则会切断或截短标签。"""
    for tag in ("กีฬา", "ความรัก", "कथा", "मीना"):
        assert model.sanitize_tag(tag) == tag, tag
    assert model.normalize_tags("กีฬา") == ["กีฬา"]
    # 组合重音单独成字仍拒绝不了（M* 放行），但纯标记串没有意义，这里只保证不会崩
    assert isinstance(model.sanitize_tag("\u0301"), str)


def test_normalize_tags_splits_list_items_on_separators() -> None:
    """列表元素内部的中英文逗号 / 分号 / 顿号也会切分，不再整条被白名单丢弃。"""
    assert model.normalize_tags(["猫，傲娇", "夜; 星", "a、b", "猫"]) == ["猫", "傲娇", "夜", "星", "a", "b"]
    assert model.normalize_tags("猫，傲娇") == ["猫", "傲娇"]
    assert model.normalize_keys("月，夜;星") == ["月", "夜", "星"]


def test_normalize_greetings_drops_dirty_elements() -> None:
    """None / 数字 / 空白 / 纯控制字符不再被 str() 成 "None" / "42" 或产出空开场白。"""
    assert model.normalize_greetings([None, 42, "ok", "  ", "\x01\x02"]) == ["ok"]


def test_update_card_fields_skips_unchanged_values() -> None:
    """原值回写不计入 applied、不刷新 updated_at；世界书内容相同（仅 id 不同）视为未改动。"""
    card = model.make_card({
        "name": "汐", "description": "描述", "tags": ["猫"],
        "worldbook": [{"keys": ["月"], "content": "条目", "constant": True, "order": 1}],
    })
    stamp = card["updated_at"]
    applied = model.update_card_fields(card, {
        "name": "汐", "description": "描述", "tags": ["猫"],
        "worldbook": [{"keys": ["月"], "content": "条目", "constant": True, "order": 1}],
    })
    assert applied == []
    assert card["updated_at"] == stamp
    applied = model.update_card_fields(card, {"description": "新描述", "tags": ["猫", "夜"]})
    assert applied == ["description", "tags"]
    assert card["updated_at"] >= stamp


def test_search_cards_tolerates_non_string_query() -> None:
    """模型把 query 传成数字 / 列表时不过滤崩溃。"""
    cards = [model.make_card({"name": "汐", "tags": ["猫"]})]
    assert model.search_cards(cards, 123) == []
    assert model.search_cards(cards, None) == cards
    assert model.search_cards(cards, ["猫"]) == []
