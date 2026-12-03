"""插件层烟测：假 SDK 下生命周期、入口链路、面板动作、设置与破坏性确认。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from neko_tavern import NekoTavernPlugin

ROOT = Path(__file__).resolve().parents[1]

V1_CARD = {
    "name": "露娜",
    "description": "月之少女",
    "personality": "温柔",
    "scenario": "学院",
    "first_mes": "晚上好",
    "mes_example": "示例对话",
    "tags": ["猫", "夜"],
}


class FakeLogger:
    def info(self, *_a, **_k): pass
    def warning(self, *_a, **_k): pass
    def error(self, *_a, **_k): pass
    def debug(self, *_a, **_k): pass


class FakeI18n:
    def t(self, key, default="", **_kw):
        return default if default else key


class FakeConfig:
    def __init__(self):
        self.data: dict = {"settings": {}}

    async def dump(self, timeout=None):
        return dict(self.data)

    async def update(self, payload, timeout=None):
        self.data.update(payload)
        return dict(self.data)


class FakeStore:
    def __init__(self):
        self.data: dict = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value):
        self.data[key] = value

    async def dump(self):
        return dict(self.data)


def _make_plugin() -> NekoTavernPlugin:
    plugin = NekoTavernPlugin(ctx=None)
    plugin.config = FakeConfig()
    plugin.store = FakeStore()
    plugin.logger = FakeLogger()
    plugin.i18n = FakeI18n()
    plugin.report_status = lambda _payload: None
    return plugin


def _run(coro):
    return asyncio.run(coro)


def test_manifest_declares_id_and_entry() -> None:
    text = (ROOT / "neko_tavern" / "plugin.toml").read_text(encoding="utf-8")
    assert 'id = "neko_tavern"' in text
    assert 'entry = "plugin.plugins.neko_tavern:NekoTavernPlugin"' in text


def test_plugin_exposes_all_entries() -> None:
    for name in (
        "list_cards", "get_card", "create_card", "update_card", "delete_card",
        "activate_card", "import_st_card", "export_cards", "get_active_persona",
        "add_session_note", "list_session_notes", "delete_session_note",
        "set_affection", "list_snippets", "create_snippet", "delete_snippet",
        "dashboard_context", "save_card", "import_card", "save_settings",
    ):
        assert hasattr(NekoTavernPlugin, name), name


def test_startup_loads_defaults_and_empty_library() -> None:
    plugin = _make_plugin()
    result = _run(plugin.on_startup())
    assert result.ok is True
    assert plugin._ready is True
    listed = _run(plugin.list_cards())
    assert listed.ok is True
    assert listed.value["count"] == 0


def test_create_activate_persona_round_trip() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())

    created = _run(plugin.create_card(
        name="露娜", description="月之少女", personality="温柔",
        scenario="学院", first_mes="晚上好"))
    assert created.ok is True
    card_id = created.value["card"]["id"]

    listed = _run(plugin.list_cards(query="露娜"))
    assert listed.ok is True and listed.value["count"] == 1

    activated = _run(plugin.activate_card(card_id=card_id))
    assert activated.ok is True

    persona = _run(plugin.get_active_persona())
    assert persona.ok is True
    assert "月之少女" in persona.value["persona_text"]
    assert persona.value["greeting"] == "晚上好"

    fetched = _run(plugin.get_card())
    assert fetched.ok is True
    assert fetched.value["card"]["id"] == card_id


def test_session_notes_affection_and_confirm_gate() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜", description="月之少女"))
    card_id = created.value["card"]["id"]
    _run(plugin.activate_card(card_id=card_id))

    note = _run(plugin.add_session_note(text="喜欢猫", tag="偏好"))
    assert note.ok is True
    note_id = note.value["note"]["id"]

    sess = _run(plugin.list_session_notes())
    assert sess.ok is True
    assert sess.value["session"]["notes"][0]["text"] == "喜欢猫"

    affection = _run(plugin.set_affection(value=250))
    assert affection.ok is True
    assert affection.value["session"]["affection"] == 100

    # 开启破坏性确认时，未确认删除应被拦下
    blocked = _run(plugin.delete_session_note(note_id=note_id, confirmed=False))
    assert blocked.ok is False
    accepted = _run(plugin.delete_session_note(note_id=note_id, confirmed=True))
    assert accepted.ok is True


def test_snippets_bind_to_card_and_global() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜"))
    card_id = created.value["card"]["id"]

    bound = _run(plugin.create_snippet(label="专属", snippet="抱抱", card_id=card_id))
    assert bound.ok is True
    global_snip = _run(plugin.create_snippet(label="全局", snippet="打招呼"))
    assert global_snip.ok is True

    listed = _run(plugin.list_snippets(card_id=card_id))
    assert listed.ok is True and listed.value["count"] == 1

    deleted = _run(plugin.delete_snippet(snippet_id=bound.value["snippet"]["id"], confirmed=True))
    assert deleted.ok is True


def test_import_st_card_from_json_text() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    imported = _run(plugin.import_st_card(card_json=json.dumps(V1_CARD, ensure_ascii=False)))
    assert imported.ok is True
    assert imported.value["card"]["name"] == "露娜"
    assert imported.value["meta"]["source"] == "st_import"


def test_disabled_plugin_blocks_entries() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._settings["enabled"] = False
    result = _run(plugin.list_cards())
    assert result.ok is False
    assert "关闭" in result.error.message


def test_save_settings_persists_and_clamps() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    saved = _run(plugin.save_settings(config={
        "enabled": False,
        "confirm_destructive": False,
        "max_cards": 5,
    }))
    assert saved.ok is True
    assert plugin._settings["enabled"] is False
    assert plugin._settings["confirm_destructive"] is False
    assert plugin._settings["max_cards"] == 5
    # 配置已写回宿主配置存储
    assert plugin.config.data["settings"]["max_cards"] == 5


def test_save_settings_rejects_out_of_range() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    saved = _run(plugin.save_settings(config={"max_cards": 99999, "max_snippets": 0}))
    assert saved.ok is True
    # 越界项被忽略，未写回宿主配置
    assert "max_cards" not in plugin.config.data["settings"]
    assert "max_snippets" not in plugin.config.data["settings"]
    assert plugin._settings["max_cards"] == 200


def test_dashboard_context_shape() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _run(plugin.create_card(name="露娜", description="月之少女"))
    ctx = _run(plugin.dashboard_context())
    assert set(ctx.keys()) >= {"config", "active_card_id", "cards", "active", "snippets", "status"}
    assert ctx["status"]["ready"] is True
    assert len(ctx["cards"]) == 1


def test_save_card_ui_action_create_and_update() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())

    created = _run(plugin.save_card(card={"name": "露娜", "description": "初始描述"}))
    assert created.ok is True
    card_id = created.value["card"]["id"]

    updated = _run(plugin.save_card(card={
        "card_id": card_id, "name": "露娜改", "personality": "冷静",
    }))
    assert updated.ok is True
    assert updated.value["card"]["name"] == "露娜改"
    assert updated.value["card"]["personality"] == "冷静"


def test_export_cards_round_trip() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _run(plugin.create_card(name="露娜"))
    exported = _run(plugin.export_cards())
    assert exported.ok is True
    assert exported.value["count"] == 1
    assert len(exported.value["cards"]) == 1
