"""仓库层纯 dict CRUD 测试：卡片、会话档案、话术片段。"""

from __future__ import annotations

import pytest

from neko_tavern import tavern_model as model
from neko_tavern.tavern_store import StoreError, TavernStore


def _card(name: str) -> dict:
    return model.make_card({"name": name})


def test_repair_accepts_non_dict_as_empty() -> None:
    store = TavernStore(None)
    assert store.dump() == {
        "active_card_id": None, "cards": [], "snippets": [], "theater_links": {},
    }
    assert TavernStore("not-a-dict").dump()["cards"] == []


def test_first_card_becomes_active() -> None:
    store = TavernStore()
    first = store.add_card(_card("露娜"), 10)
    assert store.active_card()["id"] == first["id"]
    second = store.add_card(_card("赛琳娜"), 10)
    assert store.active_card()["id"] == first["id"]
    assert [c["name"] for c in store.list_cards()] == ["露娜", "赛琳娜"]
    assert store.get_card(second["id"])["name"] == "赛琳娜"


def test_add_card_respects_max_limit() -> None:
    store = TavernStore()
    store.add_card(_card("一"), 1)
    with pytest.raises(StoreError, match="上限"):
        store.add_card(_card("二"), 1)


def test_get_card_missing_raises() -> None:
    store = TavernStore()
    with pytest.raises(StoreError, match="不存在"):
        store.get_card("nope")


def test_activate_sets_active() -> None:
    store = TavernStore()
    first = store.add_card(_card("一"), 10)
    second = store.add_card(_card("二"), 10)
    store.activate(second["id"])
    assert store.active_card()["id"] == second["id"]
    store.activate(first["id"])
    assert store.active_card()["id"] == first["id"]


def test_update_card_writes_fields() -> None:
    store = TavernStore()
    card = store.add_card(_card("旧名"), 10)
    store.update_card(card["id"], {"personality": "冷静"})
    assert store.get_card(card["id"])["personality"] == "冷静"


def test_delete_card_reassigns_active_and_unbinds_snippets() -> None:
    store = TavernStore()
    first = store.add_card(_card("一"), 10)
    second = store.add_card(_card("二"), 10)
    store.add_snippet(model.make_snippet("话术A", "正文A", first["id"]), 10)
    store.add_snippet(model.make_snippet("全局话术", "全局"), 10)

    store.delete_card(first["id"])
    assert store.active_card()["id"] == second["id"]
    # 挂在被删卡片上的话术降级为全局话术，内容不丢失
    snippets = store.list_snippets()
    assert [s["label"] for s in snippets] == ["话术A", "全局话术"]
    assert all(s["card_id"] is None for s in snippets)

    store.delete_card(second["id"])
    assert store.active_card() is None


def test_repair_drops_corrupt_entries_and_stale_references() -> None:
    raw = {
        "active_card_id": "ghost",
        "cards": [
            {"id": "a", "name": "A", "session": "bad"},
            "not a dict",
            {"id": "a", "name": "duplicate id"},
            {"name": "no id"},
        ],
        "snippets": [
            {"id": "s1", "label": "绑定到不存在卡片", "snippet": "x", "card_id": "ghost"},
            {"id": "s2", "label": "ok", "snippet": "y"},
            "junk",
        ],
    }
    store = TavernStore(raw)
    cards = store.list_cards()
    assert [c["id"] for c in cards] == ["a"]
    assert isinstance(cards[0]["session"], dict)
    assert cards[0]["session"]["notes"] == []
    # 失效激活引用清空，而不是指向不存在的卡片
    assert store.active_card_id() is None
    assert store.active_card() is None
    snippets = store.list_snippets()
    assert [s["id"] for s in snippets] == ["s1", "s2"]
    assert snippets[0]["card_id"] is None


def test_notes_add_delete_and_limit() -> None:
    store = TavernStore()
    card = store.add_card(_card("露娜"), 10)
    for i in range(5):
        store.add_note(card["id"], model.make_note(f"备注{i}"), 5)
    with pytest.raises(StoreError, match="上限"):
        store.add_note(card["id"], model.make_note("超量备注"), 5)

    notes = store.get_card(card["id"])["session"]["notes"]
    assert len(notes) == 5
    target_id = notes[0]["id"]
    store.delete_note(card["id"], target_id)
    assert len(store.get_card(card["id"])["session"]["notes"]) == 4
    with pytest.raises(StoreError, match="备注不存在"):
        store.delete_note(card["id"], target_id)


def test_affection_clamped_and_summary_saved() -> None:
    store = TavernStore()
    card = store.add_card(_card("露娜"), 10)
    sess = store.set_affection(card["id"], 250)
    assert sess["affection"] == 100
    sess = store.set_summary(card["id"], "关系逐渐拉近")
    assert sess["summary"] == "关系逐渐拉近"


def test_snippets_filter_bind_and_limit() -> None:
    store = TavernStore()
    card = store.add_card(_card("露娜"), 10)
    bound = model.make_snippet("专属话术", "正文", card["id"])
    global_snip = model.make_snippet("全局", "正文")
    store.add_snippet(bound, 10)
    store.add_snippet(global_snip, 10)

    assert [s["id"] for s in store.list_snippets(card["id"])] == [bound["id"]]
    assert len(store.list_snippets(None)) == 2

    with pytest.raises(StoreError, match="上限"):
        for i in range(11):
            store.add_snippet(model.make_snippet(f"s{i}", "x"), 10)

    store.delete_snippet(bound["id"])
    with pytest.raises(StoreError, match="话术片段不存在"):
        store.delete_snippet(bound["id"])


def test_theater_links_upsert_and_repair() -> None:
    store = TavernStore()
    card = store.add_card(_card("汐"), 10)
    link = store.upsert_theater_link(card["id"], "tv_x", "星野汐")
    assert link["story_id"] == "tv_x"
    assert store.theater_link(card["id"])["title"] == "星野汐"
    links = store.theater_links()[card["id"]]
    assert links[0]["story_id"] == "tv_x"

    # 删除卡片时同步清理其剧场映射
    store.delete_card(card["id"])
    assert store.theater_link(card["id"]) is None

    # 损坏的 theater_links 容错为空 dict，不影响卡组
    repaired = TavernStore({"cards": [], "snippets": [], "theater_links": "broken"})
    assert repaired.theater_links() == {}


def test_repair_filters_non_dict_notes() -> None:
    raw = {
        "cards": [
            {
                "id": "n1",
                "name": "汐",
                "session": {
                    "affection": 10,
                    "summary": "",
                    "notes": [{"id": "ok", "text": "正常备注"}, "junk", 42, None],
                },
            }
        ],
        "snippets": [],
    }
    store = TavernStore(raw)
    notes = store.get_card("n1")["session"]["notes"]
    assert [n["id"] for n in notes] == ["ok"]
    assert notes[0]["text"] == "正常备注"
    # 过滤后删除正常备注不应因非 dict 元素崩溃
    store.delete_note("n1", "ok")
    assert store.get_card("n1")["session"]["notes"] == []


def test_repair_normalizes_note_fields_and_summary_type() -> None:
    """备注缺 id / text 非字符串 / tag 非法、summary 被手改成数字：加载时归一成可渲染、可删除的形状。"""
    raw = {
        "cards": [
            {
                "id": "n1",
                "name": "汐",
                "session": {
                    "affection": 0,
                    "summary": 123,
                    "notes": [
                        {"text": "缺 id"},
                        {"id": "n2", "text": ["列表"], "tag": "bad tag!", "pinned": "yes", "created_at": "x"},
                        "junk",
                    ],
                },
            }
        ],
        "snippets": [],
    }
    store = TavernStore(raw)
    session = store.get_card("n1")["session"]
    assert session["summary"] == ""
    notes = session["notes"]
    assert len(notes) == 2
    assert notes[0]["id"] and notes[0]["text"] == "缺 id"
    assert notes[1]["id"] == "n2" and notes[1]["text"] == "['列表']"
    assert notes[1]["tag"] == "" and notes[1]["pinned"] is True
    assert isinstance(notes[1]["created_at"], int)
    store.delete_note("n1", notes[0]["id"])
    assert [n["id"] for n in store.get_card("n1")["session"]["notes"]] == ["n2"]


def test_repair_filters_non_scalar_list_elements() -> None:
    """旧存档 / 手改数据里 tags、greetings、worldbook 的脏元素在修复阶段被过滤。"""
    raw = {
        "cards": [
            {
                "id": "w1",
                "name": "汐",
                "tags": ["猫", 42, None, "夜"],
                "greetings": ["开场一", 7, None],
                "worldbook": [{"keys": ["月"], "content": "常驻"}, "junk", 33],
            }
        ],
        "snippets": [],
    }
    store = TavernStore(raw)
    card = store.get_card("w1")
    assert card["tags"] == ["猫", "夜"]
    assert card["greetings"] == ["开场一"]
    assert [e["keys"] for e in card["worldbook"]] == [["月"]]
    # 过滤后装配人设 / 搜索不应抛 AttributeError / TypeError
    persona = model.assemble_persona(card, include_worldbook=True)
    assert persona["name"] == "汐"
    assert model.search_cards(store.list_cards(), "汐")[0]["id"] == "w1"


def test_load_normalizes_worldbook_entry_fields() -> None:
    """加载路径归一世界书条目内部字段：order / keys / constant 为脏值时不再让排序 / 装配崩溃。"""
    store = TavernStore({
        "active_card_id": "c1",
        "cards": [{
            "id": "c1", "name": "汐",
            "worldbook": [
                {"id": "w1", "keys": "月,夜", "content": "后排的条目", "constant": "true", "order": "5"},
                {"id": "w2", "keys": None, "content": "靠前的条目", "constant": True, "order": 1},
                {"id": "w3", "keys": ["x"], "content": 7, "constant": False, "order": "NaN"},
            ],
        }],
        "snippets": [], "theater_links": {},
    })
    card = store.get_card("c1")
    entries = {e["id"]: e for e in card["worldbook"]}
    assert entries["w1"]["order"] == 5 and isinstance(entries["w1"]["order"], int)
    assert entries["w1"]["keys"] == ["月", "夜"]
    assert entries["w1"]["constant"] is True
    assert entries["w2"]["keys"] == []
    assert entries["w3"]["order"] == 0 and entries["w3"]["content"] == ""
    # 常驻条目按 order 排序装配，混合类型 order 不再抛 TypeError
    persona = model.assemble_persona(card, include_worldbook=True)
    assert persona["persona_text"].index("靠前的条目") < persona["persona_text"].index("后排的条目")


def test_load_drops_corrupt_theater_links_values() -> None:
    """theater_links 的值不是对象 / 缺 story_id / 指向不存在的卡时丢弃，面板上下文不再崩溃。"""
    store = TavernStore({
        "active_card_id": "c1",
        "cards": [{"id": "c1", "name": "汐"}, {"id": "c2", "name": "露娜"}],
        "snippets": [],
        "theater_links": {
            "c1": "garbage",
            "c2": {"story_id": "tv_c2", "title": 5, "updated_at": "x"},
            "c3": {"story_id": "tv_ghost"},
            "c4": {"title": "没有 story_id"},
        },
    })
    assert store.theater_link("c1") is None
    links = store.theater_links()
    assert set(links) == {"c2"}
    assert links["c2"][0]["card_id"] == "c2"
    assert links["c2"][0]["story_id"] == "tv_c2"
    assert links["c2"][0]["title"] == "5"
    assert isinstance(links["c2"][0]["updated_at"], int)


def test_each_card_keeps_every_theater_story() -> None:
    """一张卡先后挂两个剧本：两条映射都在，直达链接用最近送入的那条。"""
    store = TavernStore()
    card = store.add_card(_card("汐"), 10)
    store.upsert_theater_link(card["id"], "tv_a", "第一篇")
    store.upsert_theater_link(card["id"], "tv_b", "第二篇")
    rows = store.theater_links()[card["id"]]
    assert [row["story_id"] for row in rows] == ["tv_a", "tv_b"]
    assert store.theater_link(card["id"])["story_id"] == "tv_b"

    # 重复送入同一剧本只刷新那一条，不追加、不顶掉别的
    store.upsert_theater_link(card["id"], "tv_a", "第一篇（改）")
    rows = store.theater_links()[card["id"]]
    assert [row["story_id"] for row in rows] == ["tv_a", "tv_b"]
    assert rows[0]["title"] == "第一篇（改）"

    # 只清一条时另一条仍在；不给 story_id 才整卡清空
    store.clear_theater_link(card["id"], "tv_b")
    assert [row["story_id"] for row in store.theater_links()[card["id"]]] == ["tv_a"]
    store.clear_theater_link(card["id"])
    assert store.theater_link(card["id"]) is None


def test_legacy_single_link_migrates_to_list() -> None:
    """旧数据里 theater_links 的值是单条 dict：读取时就地迁移成单元素列表。"""
    store = TavernStore({
        "active_card_id": "c1",
        "cards": [{"id": "c1", "name": "汐"}],
        "snippets": [],
        "theater_links": {"c1": {"story_id": "tv_old", "title": "旧剧本"}},
    })
    assert [row["story_id"] for row in store.theater_links()["c1"]] == ["tv_old"]
    assert store.iter_theater_links()[0]["card_id"] == "c1"
    assert store.theater_link("c1")["story_id"] == "tv_old"
