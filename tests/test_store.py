"""仓库层纯 dict CRUD 测试：卡片、会话档案、话术片段。"""

from __future__ import annotations

import pytest

from neko_tavern import tavern_model as model
from neko_tavern.tavern_store import StoreError, TavernStore


def _card(name: str) -> dict:
    return model.make_card({"name": name})


def test_repair_accepts_non_dict_as_empty() -> None:
    store = TavernStore(None)
    assert store.dump() == {"active_card_id": None, "cards": [], "snippets": []}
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
    snippets = store.list_snippets()
    assert [s["label"] for s in snippets] == ["全局话术"]

    store.delete_card(second["id"])
    assert store.active_card() is None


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
