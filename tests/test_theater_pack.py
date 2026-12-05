"""剧场剧本包转换纯逻辑测试：ST 卡 → Numeric v2.2 契约结构断言。"""

from __future__ import annotations

import pytest

from neko_tavern import tavern_model as model
from neko_tavern import theater_pack as pack


def _card() -> dict:
    return model.make_card({
        "name": "星野汐",
        "description": "旧星盘吊坠，旧纸张与麦茶味道的少女。",
        "personality": "安静、细心，略带一点固执。",
        "scenario": "夏夜的旧书店街角。",
        "first_mes": "风铃轻响，她抬头看向来客。",
        "greetings": ["招呼语"],
        "creator": "测试作者",
        "worldbook": [
            {"keys": ["麦茶"], "content": "麦茶总是温的。", "constant": True, "order": 1},
        ],
    })


def _required_top_level(package: dict) -> None:
    assert package["schema"] == pack.STORY_SCHEMA
    assert package["meta"]["contract_version"] == pack.CONTRACT_VERSION
    for field in ("story_id", "title", "author", "revision", "language"):
        assert package["meta"][field], f"meta.{field} 必填"
    assert isinstance(package["characters"], dict)
    assert package["start_node_id"] == "start"


def _intro_ok(package: dict, name: str = "星野汐") -> None:
    intro = package["intro"]
    for field in ("background", "player_identity", "catgirl_identity"):
        assert intro[field], f"intro.{field} 必填"
    assert intro["catgirl_identity"].startswith(f"{name}，")


def _binding_ok(package: dict) -> None:
    binding = package["catgirl_binding"]
    assert binding["source"] == "runtime.current_catgirl"
    assert binding["role_overlay"]


def _metric_ok(package: dict) -> None:
    metrics = package["metric_schema"]
    assert set(metrics) == {pack.AFFECTION_ID}
    affection = metrics[pack.AFFECTION_ID]
    assert affection["min"] == 0 and affection["max"] == 100
    assert affection["initial"] == 50
    assert affection["visibility"] == "hidden"
    assert affection["per_turn_limit"] == {"increase": pack._TURN_LIMIT, "decrease": pack._TURN_LIMIT}
    bands = affection["bands"]
    assert bands[0]["min"] == 0 and bands[-1]["max"] == 100
    # bands 连续覆盖整个数值范围
    for lo, hi in zip(bands, bands[1:], strict=False):
        assert lo["max"] + 1 == hi["min"]
    assert package["initial_state"]["metrics"][pack.AFFECTION_ID] == 50
    assert package["initial_state"]["player_address_known"] is False


def _graph_ok(package: dict) -> None:
    nodes = {n["id"]: n for n in package["nodes"]}
    assert set(nodes) == {"start", "ending_warm", "ending_cool"}
    # 起始节点
    start = nodes["start"]
    assert start["type"] == "start"
    assert 1 <= start["min_turns"] <= 20
    assert start["recommended_turns"] >= start["min_turns"]
    # 终局节点无出边、带 ending_id
    for nid in ("ending_warm", "ending_cool"):
        node = nodes[nid]
        assert node["type"] == "ending"
        assert node["terminal"] is True
        assert node["route_gates"] == []
        assert node["ending_id"]
    # 结局登记齐全且被终局节点引用
    ending_ids = {e["id"] for e in package["endings"]}
    assert ending_ids == {"warm", "cool"}
    for ending in package["endings"]:
        assert ending["terminal"] is True
        assert ending["title"] and ending["summary"]
    referenced = {nodes[n]["ending_id"] for n in ("ending_warm", "ending_cool")}
    assert referenced == ending_ids
    # 路线条件引用好感度，阈值分流
    gates = start["route_gates"]
    assert {g["target_node_id"] for g in gates} == {"ending_warm", "ending_cool"}
    for gate in gates:
        cond = gate["conditions"]["all"][0]
        assert cond["type"] == "metric_compare"
        assert cond["metric"] == pack.AFFECTION_ID
        assert isinstance(gate["priority"], int)
        assert gate["transition_contract"]["reason"]
    # 不可含旧协议遗留字段
    for node in package["nodes"]:
        for legacy in ("choices", "edges", "available_interaction_ids"):
            assert legacy not in node


def test_build_package_satisfies_v22_contract() -> None:
    package = pack.build_numeric_package(_card())
    _required_top_level(package)
    _intro_ok(package)
    _binding_ok(package)
    _metric_ok(package)
    _graph_ok(package)


def test_package_maps_card_content() -> None:
    package = pack.build_numeric_package(_card())
    assert package["meta"]["title"] == "星野汐"
    assert package["meta"]["author"] == "测试作者"
    # 场景与常驻世界书进入背景
    assert "旧书店" in package["intro"]["background"]
    assert "麦茶" in package["intro"]["background"]
    # 开场白进入起始幕开场场景
    assert "风铃" in package["nodes"][0]["story_beat"]["summary"]


def test_identity_names_do_not_collide() -> None:
    package = pack.build_numeric_package(_card())
    intro = package["intro"]
    # 玩家身份首段为“玩家”，与猫娘角色名（星野汐）不同，避免后端判名冲突
    assert intro["player_identity"].startswith("玩家，")
    assert intro["player_identity"].split("，", 1)[0] != intro["catgirl_identity"].split("，", 1)[0]


def test_snippets_merge_into_background() -> None:
    card = _card()
    package = pack.build_numeric_package(card, snippets=[
        {"label": "口癖", "snippet": "她说话尾音会轻轻上扬。"},
    ])
    assert "口癖" not in package["intro"]["background"]  # 标签不入背景
    assert "尾音" in package["intro"]["background"]


def test_empty_card_falls_back_without_error() -> None:
    package = pack.build_numeric_package(model.make_card({"name": "空"}))
    _required_top_level(package)
    _intro_ok(package, "空")
    _metric_ok(package)
    _graph_ok(package)


def test_build_rejects_non_object() -> None:
    with pytest.raises(ValueError):
        pack.build_numeric_package("not-a-card")  # type: ignore[arg-type]


def test_long_material_respects_field_byte_budget() -> None:
    """超长角色素材经截断后，所有受 384 token 约束的字段都不超字节预算。"""
    long_text = "汐" * 600  # 每字 3 字节，远超 320 字节预算
    card = model.make_card({
        "name": "星野汐",
        "description": long_text,
        "personality": long_text,
        "scenario": long_text,
        "first_mes": long_text,
        "worldbook": [
            {"keys": ["k"], "content": long_text, "constant": True, "order": 1},
        ],
    })
    package = pack.build_numeric_package(card, snippets=[{"label": "口癖", "snippet": long_text}])

    def _bytes(text: str) -> int:
        return len(str(text).encode("utf-8", "ignore"))

    intro = package["intro"]
    assert _bytes(intro["background"]) <= pack._FIELD_MAX_BYTES
    assert _bytes(intro["catgirl_identity"]) <= pack._FIELD_MAX_BYTES
    assert _bytes(package["catgirl_binding"]["role_overlay"]) <= pack._FIELD_MAX_BYTES
    summary = package["nodes"][0]["story_beat"]["summary"]
    assert _bytes(summary) <= pack._FIELD_MAX_BYTES
    # 截断后仍保留角色名前缀与非空兜底
    assert intro["catgirl_identity"].startswith("星野汐，")
    assert intro["background"] and summary


def test_summarize_story_reads_display_and_intro() -> None:
    story = {
        "story_id": "tv_x",
        "title": "样例",
        "author": "a",
        "memory_only": True,
        "intro": {"background": "bg", "catgirl_identity": "旧", "player_identity": "旧玩家"},
        "display_intro": {"background": "bg2", "catgirl_identity": "投影名，旧", "player_identity": "你"},
    }
    summary = pack.summarize_story(story)
    assert summary["story_id"] == "tv_x"
    assert summary["memory_only"] is True
    assert summary["catgirl_identity"] == "投影名，旧"
    assert summary["background"] == "bg2"


def test_background_budget_not_monopolized_by_long_scenario() -> None:
    """场景超长时最多占一半预算，常驻世界书与话术仍能进入背景，且总字节不超预算。"""
    card = model.make_card({
        "name": "星野汐",
        "scenario": "夜" * 400,
        "worldbook": [
            {"keys": ["麦茶"], "content": "麦茶总是温的。" + "茶" * 60, "constant": True, "order": 1},
        ],
    })
    package = pack.build_numeric_package(
        card, snippets=[{"label": "口癖", "snippet": "尾音上扬。" + "音" * 60}],
    )
    background = package["intro"]["background"]
    assert background.startswith("夜")
    assert "麦茶总是温的" in background
    assert "尾音上扬。" in background
    assert len(background.encode("utf-8")) <= pack._FIELD_MAX_BYTES


def test_story_to_card_fields_mapping() -> None:
    summary = {
        "story_id": "tv_x",
        "title": "星野汐",
        "author": "1-dcjiang",
        "background": "暴雨夜旧书店。",
        "catgirl_identity": "YUI小猫娘，外冷内热。",
        "player_identity": "你，迷路的客人。",
    }
    fields = pack.story_to_card_fields(summary)
    assert fields["name"] == "星野汐"
    assert fields["description"] == "暴雨夜旧书店。"
    assert fields["personality"] == "YUI小猫娘，外冷内热。"
    assert fields["scenario"] == "你，迷路的客人。"
    assert fields["creator"] == "1-dcjiang"
    assert fields["tags"] == ["剧场导入"]


def test_story_to_card_fields_non_dict_empty() -> None:
    assert pack.story_to_card_fields(None) == {}
    assert pack.story_to_card_fields("not-a-dict") == {}


def test_background_short_blocks_donate_leftover_budget() -> None:
    """短块用不完的份额流向后续块：最后一块能用到剩余预算，而不是被均分上限卡死。"""
    card = model.make_card({
        "name": "星野汐",
        "worldbook": [{"keys": ["a"], "content": "短条目", "constant": True, "order": 1}],
    })
    package = pack.build_numeric_package(card, snippets=[{"label": "长", "snippet": "长" * 200}])
    short, _, long = package["intro"]["background"].partition("\n\n")
    assert short == "短条目"
    # 320 - 9（短条目）- 2（分隔符）= 309 字节 → 103 个汉字
    assert long == "长" * 103
