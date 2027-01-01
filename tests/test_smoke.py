"""插件层烟测：假 SDK 下生命周期、入口链路、面板动作、设置与破坏性确认。"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import tomllib
from pathlib import Path

from neko_tavern import NekoTavernPlugin, card_importer, model, theater_client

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


class _StoreResult:
    """镜像真实 SDK 的 Result 形态：``is_ok()`` 方法 + ``value`` / ``error``。

    真实 ``store.get/set`` 返回的是它而不是原值；假 SDK 若直接返回原值，
    会把"把 Result 当原值用"这类数据丢失 bug 完全遮住。
    """

    def __init__(self, value=None, error=None):
        self.value = value
        self.error = error

    def is_ok(self) -> bool:
        return self.error is None


class FakeStore:
    def __init__(self, data: dict | None = None, fail_reads=False, fail_writes=False):
        self.data: dict = dict(data or {})
        self.fail_reads = fail_reads
        self.fail_writes = fail_writes
        self.enabled = True

    async def get(self, key, default=None):
        if self.fail_reads:
            return _StoreResult(error="store read failed")
        return _StoreResult(value=self.data.get(key, default))

    async def set(self, key, value):
        if self.fail_writes:
            return _StoreResult(error="store write failed")
        self.data[key] = value
        return _StoreResult(value=None)

    async def dump(self):
        return dict(self.data)


def _make_plugin(store: FakeStore | None = None) -> NekoTavernPlugin:
    plugin = NekoTavernPlugin(ctx=None)
    plugin.config = FakeConfig()
    plugin.store = store if store is not None else FakeStore()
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


def test_hosted_tsx_panel_id_context_decorator_aligned() -> None:
    """hosted-tsx 面板：清单 id、清单 context、@ui.context(id) 三者必须同名。

    本机实测解耦成不同名时，面板加载路由按 `panel:<context>` 查找 surface 返回
    404，context 数据不下发、面板动作无法绑定，会话档案按钮点击无响应。
    """
    manifest = tomllib.loads(
        (ROOT / "neko_tavern" / "plugin.toml").read_text(encoding="utf-8")
    )
    init_text = (ROOT / "neko_tavern" / "__init__.py").read_text(encoding="utf-8")
    ctx_ids = re.findall(r'@ui\.context\(id="([^"]+)"\)', init_text)
    assert ctx_ids, "缺少 @ui.context 装饰器"
    for panel in manifest["plugin"]["ui"]["panel"]:
        if panel.get("mode") != "hosted-tsx":
            continue
        assert panel["id"] == panel["context"], (
            f"hosted-tsx 面板 id={panel['id']} 与 context={panel['context']} 不一致"
        )
        assert panel["context"] in ctx_ids, (
            f"清单 context={panel['context']} 未被任何 @ui.context(id=...) 引用"
        )


def test_plugin_exposes_all_entries() -> None:
    for name in (
        "list_cards", "get_card", "create_card", "update_card", "delete_card",
        "activate_card", "import_st_card", "export_cards", "get_active_persona",
        "add_session_note", "list_session_notes", "delete_session_note",
        "set_affection", "set_session_summary", "list_snippets", "create_snippet", "delete_snippet",
        "dashboard_context", "save_card", "import_card", "save_settings", "set_summary_ui",
        "import_theater_story", "export_card",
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
    assert ctx["theater_url"].startswith("http://127.0.0.1:48911/theater")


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


def test_set_session_summary_entry_and_ui_action() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜"))
    card_id = created.value["card"]["id"]

    empty = _run(plugin.set_session_summary(summary="   "))
    assert empty.ok is False
    assert "不能为空" in empty.error.message

    saved = _run(plugin.set_session_summary(summary="初遇于学院，互有好感。"))
    assert saved.ok is True
    assert saved.value["session"]["summary"].startswith("初遇于学院")

    via_ui = _run(plugin.set_summary_ui(summary="第二阶段：并肩作战。"))
    assert via_ui.ok is True
    sess = _run(plugin.list_session_notes(card_id=card_id))
    assert sess.value["session"]["summary"] == "第二阶段：并肩作战。"


def test_entry_id_guards_and_soft_errors() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    # 缺 id 直接返回可读错误，而不是抛异常或“不存在：”
    assert "必须指定card_id" in _run(plugin.update_card(name="x")).error.message
    assert "必须指定card_id" in _run(plugin.delete_card(confirmed=True)).error.message
    assert "必须指定note_id" in _run(plugin.delete_session_note()).error.message
    assert "必须指定snippet_id" in _run(plugin.delete_snippet()).error.message
    # 没有激活角色时 get_card 返回 Err 而不是抛出
    no_active = _run(plugin.get_card())
    assert no_active.ok is False
    # 导入缺参数
    assert "至少提供一个" in _run(plugin.import_st_card()).error.message
    # 话术绑定到不存在的卡片
    bad_bind = _run(plugin.create_snippet(label="a", snippet="b", card_id="nope"))
    assert bad_bind.ok is False
    assert "不存在" in bad_bind.error.message


def test_panel_save_card_new_activates_and_update_keeps_active() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    first = _run(plugin.save_card(card={"name": "露娜"}))
    first_id = first.value["card"]["id"]
    assert plugin._store.active_card_id() == first_id

    second = _run(plugin.save_card(card={"name": "赛琳娜"}))
    second_id = second.value["card"]["id"]
    # 面板新建后自动设为当前角色
    assert plugin._store.active_card_id() == second_id

    # 编辑旧卡不会抢回激活状态
    updated = _run(plugin.save_card(card={"card_id": first_id, "name": "露娜改", "description": "改"}))
    assert updated.ok is True
    assert updated.value["card"]["name"] == "露娜改"
    assert plugin._store.active_card_id() == second_id


def test_panel_import_card_activates_imported() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _run(plugin.create_card(name="原有角色"))
    imported = _run(plugin.import_card(card_json=json.dumps(V1_CARD, ensure_ascii=False)))
    assert imported.ok is True
    assert plugin._store.active_card()["name"] == "露娜"
    meta = imported.value["meta"]
    assert meta["worldbook_disabled"] == 0


# ── 持久化契约回归：store.get/set 返回 Result，不能当原值用 ──────────────────

def test_state_survives_restart_through_result_store() -> None:
    """深审问题①：Result 被当原值 → 重启后读成空库。重启后必须能读回旧卡。"""
    store = FakeStore()
    first = _make_plugin(store)
    _run(first.on_startup())
    created = _run(first.create_card(name="露娜", description="月之少女"))
    assert created.ok is True
    _run(first.set_affection(value=42))
    assert store.data["state"]["cards"][0]["name"] == "露娜"

    # 模拟重启：同一个 store，新插件实例
    rebooted = _make_plugin(store)
    startup = _run(rebooted.on_startup())
    assert startup.ok is True
    assert startup.value["cards"] == 1
    cards = _run(rebooted.list_cards())
    assert cards.value["count"] == 1
    assert cards.value["cards"][0]["name"] == "露娜"
    assert cards.value["cards"][0]["affection"] == 42
    assert rebooted._persist_error is None


def test_failed_state_load_blocks_writes_instead_of_clobbering() -> None:
    """深审问题①：读失败时若按空库启动，下一次写入会覆盖旧存档。必须拒绝写入。"""
    old_state = {"active_card_id": "c_old", "cards": [{"id": "c_old", "name": "旧卡"}], "snippets": []}
    store = FakeStore(data={"state": old_state}, fail_reads=True)
    plugin = _make_plugin(store)
    _run(plugin.on_startup())

    assert plugin._persist_error is not None
    blocked = _run(plugin.create_card(name="新卡"))
    assert blocked.ok is False
    assert "覆盖" in blocked.error.message
    # 旧存档原样保留，没有被空库覆盖
    assert store.data["state"] == old_state
    # 读入口仍可用：用户至少还能导出
    assert _run(plugin.list_cards()).ok is True
    assert _run(plugin.export_cards()).ok is True


def test_corrupt_state_shape_blocks_writes() -> None:
    store = FakeStore(data={"state": ["not", "a", "dict"]})
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    assert plugin._persist_error is not None
    assert _run(plugin.activate_card(card_id="x")).ok is False
    assert store.data["state"] == ["not", "a", "dict"]


def test_failed_write_surfaces_error() -> None:
    store = FakeStore(fail_writes=True)
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    result = _run(plugin.create_card(name="露娜"))
    assert result.ok is False
    assert "写入持久化存储失败" in result.error.message


def test_missing_store_blocks_writes() -> None:
    plugin = _make_plugin()
    plugin.store = None
    _run(plugin.on_startup())
    assert plugin._persist_error is not None
    assert _run(plugin.create_card(name="露娜")).ok is False


def test_every_ui_action_is_a_registered_entry() -> None:
    """深审问题②：@ui.action 方法必须叠 @plugin_entry，否则宿主不注册、面板按钮无入口。"""
    import ast

    source = (ROOT / "neko_tavern" / "__init__.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    problems = []
    seen_ids = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        kinds = {}
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            if isinstance(dec.func, ast.Attribute) and dec.func.attr in ("action", "context"):
                kinds[dec.func.attr] = dec
            elif isinstance(dec.func, ast.Name) and dec.func.id == "plugin_entry":
                kinds["plugin_entry"] = dec
        if "action" in kinds and "plugin_entry" not in kinds:
            problems.append(f"{node.name}: @ui.action 缺少 @plugin_entry")
        if "plugin_entry" in kinds:
            pid = None
            for kw in kinds["plugin_entry"].keywords:
                if kw.arg == "id" and isinstance(kw.value, ast.Constant):
                    pid = kw.value.value
            if pid in seen_ids:
                problems.append(f"{node.name}: 入口 id 重复 {pid}")
            seen_ids.add(pid)
    assert not problems, problems
    assert seen_ids >= {"save_card", "import_card", "save_settings", "activate_card_ui"}


# 只读/人设入口：模型在角色扮演中应能主动调用，双挂 @llm_tool + @plugin_entry
_READONLY_LLM_TOOLS = {
    "list_cards": "tavern_list_cards",
    "get_card": "tavern_get_card",
    "get_active_persona": "tavern_active_persona",
    "list_session_notes": "tavern_session_notes",
    "list_snippets": "tavern_list_snippets",
}

# 写操作：只暴露给面板/插件间调用，不注册进工具注册表供模型主动写
_WRITE_ONLY_ENTRIES = {
    "create_card", "update_card", "delete_card", "activate_card", "import_st_card",
    "add_session_note", "delete_session_note", "set_affection", "set_session_summary",
    "create_snippet", "delete_snippet",
    "send_to_theater", "theater_stories", "remember_theater_summary",
}


def test_readonly_entries_are_registered_as_llm_tools() -> None:
    """只读/人设入口必须双挂 @llm_tool，使模型开场或角色扮演时可主动取用。"""
    import ast

    source = (ROOT / "neko_tavern" / "__init__.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    llm_names: dict[str, str] = {}
    write_entries_with_tool: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        tool_name = None
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            if isinstance(dec.func, ast.Name) and dec.func.id == "llm_tool":
                for kw in dec.keywords:
                    if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                        tool_name = kw.value.value
        if tool_name is not None:
            llm_names[node.name] = tool_name
            if node.name in _WRITE_ONLY_ENTRIES:
                write_entries_with_tool.append(node.name)

    for method, expected_name in _READONLY_LLM_TOOLS.items():
        assert llm_names.get(method) == expected_name, f"{method} 未正确双挂 llm_tool"

    # 工具名唯一且带插件前缀，避免与其他插件撞名
    assert len(set(llm_names.values())) == len(llm_names)
    assert all(n.startswith("tavern_") for n in llm_names.values())
    # 写操作不得暴露给模型主动调用
    assert not write_entries_with_tool, f"写操作误挂 llm_tool: {write_entries_with_tool}"


class FakeTheater:
    """替身剧场客户端：记录导入调用，可预置已有剧本 / 导入异常 / 删除拒绝 / 异常返回体。"""

    def __init__(self, stories=None, import_error=None, import_package=None,
                 delete_result=None, list_payload=None):
        self._stories = list(stories or [])
        self._import_error = import_error
        self._import_package = import_package
        self._delete_result = delete_result
        self._list_payload = list_payload
        self._cast_payload = {"ok": True, "enabled": False, "character_id": "", "characters": []}
        self._cast_error: Exception | None = None
        self._cast_write_result: dict | None = None
        self._cast_write_error: Exception | None = None
        self.cast_writes: list[tuple[bool, str]] = []
        self.story_reads: list[str] = []
        self.memory_reads: list[str] = []
        self.base_url = "http://127.0.0.1:48911"
        self.import_calls = 0
        self.delete_calls = 0

    def list_stories(self, character_id: str = ""):
        self.story_reads.append(character_id)
        if self._list_payload is not None:
            return self._list_payload
        return {"ok": True, "stories": list(self._stories), "character_id": character_id,
                "current_character": not character_id}

    def list_memory_stories(self, character_id: str = ""):
        self.memory_reads.append(character_id)
        return {"ok": True, "stories": [], "character_id": character_id}

    def cast_options(self):
        if self._cast_error is not None:
            raise self._cast_error
        return self._cast_payload

    def set_cast_options(self, enabled: bool, character_id: str = ""):
        self.cast_writes.append((bool(enabled), str(character_id)))
        if self._cast_write_error is not None:
            raise self._cast_write_error
        if self._cast_write_result is not None:
            return dict(self._cast_write_result)
        # 镜像真实后端：关闭开关时把所选角色清空。
        return {
            "ok": True,
            "enabled": bool(enabled),
            "character_id": str(character_id) if enabled else "",
        }

    def import_package(self, package):
        self.import_calls += 1
        if self._import_error:
            raise self._import_error
        return self._import_package

    def delete_package(self, story_id):
        self.delete_calls += 1
        if self._delete_result is not None:
            # 镜像真实后端：业务拒绝以 200 + {"ok": false, "reason"} 表达，不抛异常、不删剧本
            return dict(self._delete_result)
        self._stories = [s for s in self._stories if s["story_id"] != story_id]
        return {"ok": True}


def _activate_card(plugin: NekoTavernPlugin, name: str) -> str:
    created = _run(plugin.create_card(name=name, description="月之少女"))
    card_id = created.value["card"]["id"]
    _run(plugin.activate_card(card_id=card_id))
    return card_id


def test_send_to_theater_reuses_existing_story() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    plugin._theater = FakeTheater(stories=[{"story_id": story_id, "title": "露娜"}])
    res = _run(plugin.send_to_theater())

    assert res.ok is True
    assert res.value["reused"] is True
    assert plugin._theater.import_calls == 0
    assert plugin._store.theater_link(card_id)["story_id"] == story_id


def test_send_to_theater_imports_new_story() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    plugin._theater = FakeTheater(
        stories=[],
        import_package={"ok": True, "package": {"story_id": story_id, "title": "露娜"}},
    )
    res = _run(plugin.send_to_theater())

    assert res.ok is True
    assert res.value["reused"] is False
    assert plugin._theater.import_calls == 1
    assert plugin._store.theater_link(card_id)["story_id"] == story_id


def test_send_to_theater_targets_explicit_card_not_active() -> None:
    """传入 card_id 时应把所选卡送入剧场，而不是回退到当前激活角色。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    active_id = _activate_card(plugin, "当前角色")
    other_id = _run(plugin.create_card(name="备选角色", description="另一位")).value["card"]["id"]
    other_story = f"tv_{other_id}"[:128]

    plugin._theater = FakeTheater(
        stories=[],
        import_package={"ok": True, "package": {"story_id": other_story, "title": "备选角色"}},
    )
    res = _run(plugin.send_to_theater(card_id=other_id))

    assert res.ok is True
    assert plugin._store.theater_link(other_id)["story_id"] == other_story
    assert plugin._store.theater_link(active_id) is None


def test_send_to_theater_rejects_unknown_card_id() -> None:
    """card_id 指向不存在的卡时返回错误，不触发导入。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _activate_card(plugin, "当前角色")
    plugin._theater = FakeTheater(stories=[])

    res = _run(plugin.send_to_theater(card_id="ghost"))

    assert res.ok is False
    assert plugin._theater.import_calls == 0


def test_send_to_theater_exists_race_falls_back_to_list() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    err = theater_client.TheaterClientError("HTTP 409：numeric_story_exists：剧场请求被拒绝")
    fake = FakeTheater(stories=[], import_error=err)
    original_list = fake.list_stories

    def list_after_import():
        if fake.import_calls > 0:
            fake._stories = [{"story_id": story_id, "title": "露娜"}]
        return original_list()

    fake.list_stories = list_after_import
    plugin._theater = fake

    res = _run(plugin.send_to_theater())
    assert res.ok is True
    assert res.value["reused"] is True
    assert plugin._store.theater_link(card_id)["story_id"] == story_id


def test_send_to_theater_surfaces_non_exists_error() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _activate_card(plugin, "露娜")

    err = theater_client.TheaterClientError("HTTP 502：numeric_v2_actor_failed：剧场请求被拒绝")
    plugin._theater = FakeTheater(stories=[], import_error=err)

    res = _run(plugin.send_to_theater())
    assert res.ok is False
    assert "numeric_v2_actor_failed" in res.error.message


def test_open_theater_action_registers_same_tab_url() -> None:
    """直达动作以 url + same_tab 注册：由本体前端在当前窗口打开剧场页。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    actions = plugin.list_actions
    assert len(actions) == 1
    act = actions[0]
    assert act["id"] == "open_theater"
    assert act["kind"] == "url"
    assert act["open_in"] == "same_tab"
    assert act["target"] == "http://127.0.0.1:48911/theater"


def test_open_theater_action_target_carries_story_id() -> None:
    """送入剧本后，直达动作目标带上对应 story_id，直接进该剧本。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    plugin._theater = FakeTheater(stories=[{"story_id": story_id, "title": "露娜"}])
    res = _run(plugin.send_to_theater())
    assert res.ok is True

    act = plugin.list_actions[0]
    assert act["target"] == f"http://127.0.0.1:48911/theater?story_id={story_id}"


def test_send_to_theater_force_reimports_after_delete() -> None:
    """force=True：已有剧本先删除，再按最新角色卡重新导入，不同步旧剧本。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    fake = FakeTheater(
        stories=[{"story_id": story_id, "title": "露娜"}],
        import_package={"ok": True, "package": {"story_id": story_id, "title": "露娜"}},
    )
    plugin._theater = fake
    res = _run(plugin.send_to_theater(force=True, confirmed=True))

    assert res.ok is True
    assert res.value["reused"] is False
    assert fake.delete_calls == 1
    assert fake.import_calls == 1


def test_send_to_theater_force_requires_confirmation() -> None:
    """force 重新送入属于破坏性操作：开启确认闸口时未传 confirmed=true 直接拒绝。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _activate_card(plugin, "露娜")

    plugin._theater = FakeTheater(stories=[])
    res = _run(plugin.send_to_theater(force=True))

    assert res.ok is False
    assert "confirmed" in res.error.message


def test_send_to_theater_force_import_failure_clears_stale_link() -> None:
    """旧剧本已删、新剧本导入失败：清掉指向已删剧本的陈旧映射，直达链接不落空。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]

    err = theater_client.TheaterClientError("HTTP 502：导入编译被拒")
    fake = FakeTheater(stories=[{"story_id": story_id, "title": "露娜"}], import_error=err)
    plugin._theater = fake

    res = _run(plugin.send_to_theater(force=True, confirmed=True))
    assert res.ok is False
    assert "导入编译被拒" in res.error.message
    # 陈旧映射已清理，不再指向已删除的剧本
    assert plugin._store.theater_link(card_id) is None
    assert fake.delete_calls == 1


def test_remember_theater_summary_appends_instead_of_overwriting() -> None:
    """剧场关系摘要追加到现有手写摘要后，不整段覆盖。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜"))
    card_id = created.value["card"]["id"]

    _run(plugin.set_session_summary(summary="初遇于学院，互有好感。", card_id=card_id))
    saved = _run(plugin.remember_theater_summary(card_id=card_id, summary="第二阶段：并肩作战。"))
    assert saved.ok is True
    sess = _run(plugin.list_session_notes(card_id=card_id))
    summary = sess.value["session"]["summary"]
    assert "初遇于学院，互有好感。" in summary
    assert "第二阶段：并肩作战。" in summary


def test_failed_write_rolls_back_memory_to_last_persisted() -> None:
    """写盘失败后内存回滚到上一次成功落盘快照，失败改动不被下一次成功写入带落盘。"""
    store = FakeStore(fail_writes=True)
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    result = _run(plugin.create_card(name="露娜"))
    assert result.ok is False
    # 内存已回滚：失败的新建没有残留在内存库
    assert _run(plugin.list_cards()).value["count"] == 0


def test_failed_update_rolls_back_memory_to_persisted_snapshot() -> None:
    """更新写盘失败同样回滚到上一次落盘快照：失败改动不落内存、不被下次成功写入带落盘。"""
    store = FakeStore()
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜", description="旧描述"))
    card_id = created.value["card"]["id"]

    # 之后的写盘全部失败
    store.fail_writes = True
    result = _run(plugin.update_card(card_id=card_id, description="新描述"))
    assert result.ok is False

    # 内存已回滚：失败的更新没有残留，卡片仍是落盘时的旧描述
    assert plugin._store.get_card(card_id)["description"] == "旧描述"


def test_delete_ui_wrappers_require_confirmation_by_default() -> None:
    """面板薄包装与 AI 入口共用确认闸口：不传 confirmed 不会绕过破坏性确认。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    note = _run(plugin.add_session_note(text="备注", card_id=card_id)).value["note"]
    snippet = _run(plugin.create_snippet(label="口癖", snippet="尾音")).value["snippet"]

    assert _run(plugin.delete_card_ui(card_id=card_id)).ok is False
    assert _run(plugin.delete_note_ui(note_id=note["id"], card_id=card_id)).ok is False
    assert _run(plugin.delete_snippet_ui(snippet_id=snippet["id"])).ok is False
    assert any(c["id"] == card_id for c in plugin._store.list_cards())
    assert len(plugin._store.get_card(card_id)["session"]["notes"]) == 1
    assert len(plugin._store.list_snippets()) == 1
    # 面板显式传 confirmed=true 时正常执行
    assert _run(plugin.delete_snippet_ui(snippet_id=snippet["id"], confirmed=True)).ok is True


def test_create_card_accepts_post_history_instructions() -> None:
    """create 与 update 的可写字段一致：post_history_instructions 可在新建时写入。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜", post_history_instructions="保持口吻"))
    assert created.ok is True
    assert created.value["card"]["post_history_instructions"] == "保持口吻"


def test_activate_card_refreshes_open_theater_action() -> None:
    """切卡后列表动作「进入小剧场」重新注册，不再指向上一张卡的剧本。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]
    plugin._theater = FakeTheater(stories=[{"story_id": story_id, "title": "露娜"}])
    assert _run(plugin.send_to_theater()).ok is True
    assert plugin.list_actions[0]["target"].endswith(f"story_id={story_id}")

    other = _run(plugin.create_card(name="赛琳娜")).value["card"]["id"]
    assert _run(plugin.activate_card(card_id=other)).ok is True
    assert plugin.list_actions[0]["target"] == "http://127.0.0.1:48911/theater"


def test_send_to_theater_failure_persists_cleared_link() -> None:
    """送入失败清理陈旧映射后立即落盘，不等到下一次成功写盘。"""
    store = FakeStore()
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]
    fake = FakeTheater(
        stories=[{"story_id": story_id, "title": "露娜"}],
        import_error=theater_client.TheaterClientError("HTTP 502：导入编译被拒"),
    )
    plugin._theater = fake
    assert _run(plugin.send_to_theater(force=True, confirmed=True)).ok is False
    assert card_id not in (store.data["state"].get("theater_links") or {})


def test_dashboard_context_survives_corrupt_theater_links() -> None:
    """持久化里的 theater_links 值被手改成字符串：面板上下文仍能加载，不再整体不可用。"""
    store = FakeStore({"state": {
        "active_card_id": "c1",
        "cards": [{"id": "c1", "name": "汐"}],
        "snippets": [],
        "theater_links": {"c1": "garbage"},
    }})
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    ctx = _run(plugin.dashboard_context())
    assert ctx["theater_links"] == []
    assert ctx["theater_url"] == "http://127.0.0.1:48911/theater"


def test_theater_stories_tolerates_non_dict_payload() -> None:
    """剧场返回体不是对象 / stories 不是列表 / 行不是对象时按空处理，不在 .get 处崩溃。"""

    class WeirdTheater(FakeTheater):
        def list_stories(self, character_id: str = ""):
            return ["not", "a", "dict"]

        def list_memory_stories(self, character_id: str = ""):
            return {"stories": ["x", {"story_id": "tv_ok", "title": "有效行"}]}

    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = WeirdTheater()
    res = _run(plugin.theater_stories())
    assert res.ok is True
    assert [s["story_id"] for s in res.value["stories"]] == ["tv_ok"]
    assert res.value["character_id"] == ""


def test_remember_theater_summary_is_idempotent_for_same_text() -> None:
    """同一段摘要重复保存（面板双击 / 重复调用）不会堆出重复行。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜"))
    card_id = created.value["card"]["id"]
    _run(plugin.set_session_summary(summary="初遇。", card_id=card_id))
    for _ in range(2):
        assert _run(plugin.remember_theater_summary(card_id=card_id, summary="并肩作战。")).ok is True
    summary = plugin._store.get_card(card_id)["session"]["summary"]
    assert summary.count("并肩作战。") == 1


def test_remember_theater_summary_is_idempotent_for_multiline_text() -> None:
    """多行摘要按整块比对：同一段多行文本重复保存不追加，不同文本仍按段追加。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜"))
    card_id = created.value["card"]["id"]
    text = "初遇：雨天借伞\n好感 +5"
    for _ in range(2):
        assert _run(plugin.remember_theater_summary(card_id=card_id, summary=text)).ok is True
    assert plugin._store.get_card(card_id)["session"]["summary"] == text
    assert _run(plugin.remember_theater_summary(card_id=card_id, summary="后续：一起看海")).ok is True
    assert plugin._store.get_card(card_id)["session"]["summary"] == f"{text}\n后续：一起看海"


def test_card_creation_entrypoints_reregister_theater_action() -> None:
    """create_card / save_card（新建）/ import_card 落盘后都重新注册「进入小剧场」直达动作。

    首张卡创建时仓库会自动把它设为当前角色；直达动作按当前角色的剧场映射推导 URL，
    不重新注册就会停留在注册时的旧目标。
    """
    calls: list[int] = []

    def _fresh() -> NekoTavernPlugin:
        plugin = _make_plugin()
        _run(plugin.on_startup())
        calls.clear()
        plugin._register_theater_action = lambda: calls.append(1)  # type: ignore[method-assign]
        return plugin

    plugin = _fresh()
    assert _run(plugin.create_card(name="汐")).ok is True
    assert calls == [1]

    plugin = _fresh()
    assert _run(plugin.save_card(card={"name": "露娜"})).ok is True
    assert calls == [1]

    plugin = _fresh()
    assert _run(plugin.import_card(card_json='{"name":"星野"}')).ok is True
    assert calls == [1]


def test_send_to_theater_force_surfaces_delete_rejection() -> None:
    """剧场删除以 200 + ok=false 表达业务拒绝：必须判读并报错，不能继续导入把拒绝误报成导入失败。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]
    fake = FakeTheater(
        stories=[{"story_id": story_id, "title": "露娜"}],
        delete_result={"ok": False, "reason": "story is running"},
    )
    plugin._theater = fake
    res = _run(plugin.send_to_theater(force=True, confirmed=True))
    assert res.ok is False
    assert "删除旧剧场剧本失败" in res.error.message
    assert "story is running" in res.error.message
    assert fake.import_calls == 0


def test_send_to_theater_tolerates_malformed_stories_payload() -> None:
    """list_stories 返回数组 / stories 非列表 / 行非对象：按「未找到」继续导入，不在 .get 处崩溃。"""
    for payload in ([{"story_id": "x"}], {"stories": "oops"}, {"stories": ["row", 42]}):
        plugin = _make_plugin()
        _run(plugin.on_startup())
        _activate_card(plugin, "露娜")
        plugin._theater = FakeTheater(
            list_payload=payload,
            import_package={"ok": True, "package": {"story_id": "tv_new", "title": "露娜"}},
        )
        res = _run(plugin.send_to_theater())
        assert res.ok is True, payload
        assert res.value["story"] == {"story_id": "tv_new", "title": "露娜"}
        assert plugin._theater.import_calls == 1


def test_send_to_theater_rejects_non_object_import_result() -> None:
    """import_package 返回数组 / ok=false / package 非对象：按导入失败或空剧本处理，不在 .get 处崩溃。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    _activate_card(plugin, "露娜")
    plugin._theater = FakeTheater(import_package=[1, 2])
    res = _run(plugin.send_to_theater())
    assert res.ok is False
    assert "导入小剧场失败" in res.error.message

    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    plugin._theater = FakeTheater(import_package={"ok": True, "package": "not-a-dict"})
    res = _run(plugin.send_to_theater())
    assert res.ok is True
    assert res.value["link"]["story_id"] == f"tv_{card_id}"[:128]


def test_send_to_theater_clears_stale_link_even_when_persist_fails() -> None:
    """写盘失败会把内存回滚到上次落盘快照：清理必须在回滚后的内存上重做，并在下次成功写盘时落盘。"""
    store = FakeStore()
    plugin = _make_plugin(store)
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_id = f"tv_{card_id}"[:128]
    plugin._theater = FakeTheater(
        import_package={"ok": True, "package": {"story_id": story_id, "title": "露娜"}},
    )
    assert _run(plugin.send_to_theater()).ok is True
    assert card_id in plugin._store.theater_links()

    plugin._theater = FakeTheater(
        stories=[{"story_id": story_id, "title": "露娜"}],
        import_error=theater_client.TheaterClientError("HTTP 502：导入编译被拒"),
    )
    store.fail_writes = True
    assert _run(plugin.send_to_theater(force=True, confirmed=True)).ok is False
    # 回滚不能让指向已删剧本的映射在内存里复活：直达动作也不该再指向旧剧本
    assert card_id not in plugin._store.theater_links()
    assert plugin.list_actions[0]["target"] == "http://127.0.0.1:48911/theater"

    store.fail_writes = False
    assert _run(plugin.set_affection(value=5)).ok is True
    assert card_id not in (store.data["state"].get("theater_links") or {})


def test_import_card_parses_off_the_event_loop() -> None:
    """PNG / JSON 解析是纯 CPU 工作，必须在线程池执行，避免大图卡住事件循环。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    seen: list[bool] = []
    original = card_importer.parse_st_card

    def _spy(source):
        seen.append(threading.current_thread() is threading.main_thread())
        return original(source)

    card_importer.parse_st_card = _spy  # type: ignore[assignment]
    try:
        assert _run(plugin.import_card(card_json='{"name":"星野"}')).ok is True
    finally:
        card_importer.parse_st_card = original  # type: ignore[assignment]
    assert seen == [False]


_THEATER_ROW = {
    "story_id": "tv_f64ea1b30d56455f",
    "title": "星野汐",
    "author": "1-dcjiang",
    "intro": {
        "background": "暴雨夜旧书店。",
        "catgirl_identity": "YUI小猫娘，外冷内热。",
        "player_identity": "你，迷路的客人。",
    },
}


def test_import_theater_story_creates_and_updates_idempotently() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = FakeTheater(stories=[_THEATER_ROW])

    res = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))
    assert res.ok is True
    assert res.value["reused"] is False
    cards = plugin._store.list_cards()
    assert len(cards) == 1
    card = cards[0]
    assert card["name"] == "星野汐"
    assert card["description"] == "暴雨夜旧书店。"
    assert card["personality"] == "YUI小猫娘，外冷内热。"
    assert card["scenario"] == "你，迷路的客人。"
    assert card["creator"] == "1-dcjiang"
    assert card["source"] == "theater_import"
    link = plugin._store.theater_link(card["id"])
    assert link["story_id"] == "tv_f64ea1b30d56455f"

    # 重复导入：覆盖更新已有卡，不产生重复卡；已有手动标签保留，不被来源标签重置。
    existing = plugin._store.get_card(card["id"])
    existing["tags"] = ["猫", "剧场导入"]

    res2 = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))
    assert res2.ok is True
    assert res2.value["reused"] is True
    assert len(plugin._store.list_cards()) == 1
    assert plugin._store.get_card(card["id"])["tags"] == ["猫", "剧场导入"]


def test_import_theater_story_keeps_user_card_and_creates_a_new_one() -> None:
    """送入与反导入共用 theater_links：命中的用户自建卡不能被剧本的截断字段覆盖。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = FakeTheater(stories=[_THEATER_ROW])
    created = _run(plugin.create_card(name="星野汐", description="我自己写的完整设定", personality="手写性格"))
    user_id = created.value["card"]["id"]
    plugin._store.upsert_theater_link(user_id, "tv_f64ea1b30d56455f", "星野汐")

    res = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))

    assert res.ok is True
    assert res.value["reused"] is False
    assert res.value["card_id"] != user_id
    assert "保持原样" in res.value["note"]
    original = plugin._store.get_card(user_id)
    assert original["name"] == "星野汐"
    assert original["description"] == "我自己写的完整设定"
    assert original["personality"] == "手写性格"
    assert original["source"] == "local"
    # 另建的新卡接管映射，重复导入只覆盖它
    new_card = plugin._store.get_card(res.value["card_id"])
    assert new_card["source"] == "theater_import"
    assert plugin._store.theater_link(new_card["id"])["story_id"] == "tv_f64ea1b30d56455f"
    again = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))
    assert again.ok is True
    assert again.value["reused"] is True
    assert again.value["card_id"] == new_card["id"]
    assert plugin._store.get_card(user_id)["description"] == "我自己写的完整设定"


def test_import_theater_story_refuses_memory_only_story() -> None:
    """只剩记忆摘要的剧本身份字段全为空：不能把描述 / 性格 / 场景写成空串。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = FakeTheater(stories=[dict(_THEATER_ROW, memory_only=True, intro={})])

    res = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))

    assert res.ok is False
    assert "记忆摘要" in str(res.error)
    assert plugin._store.list_cards() == []


def test_import_theater_story_reads_with_requested_character() -> None:
    """按角色 B 读出的剧本，导入时也要按 B 查，否则会落到当前角色上。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater(stories=[_THEATER_ROW])
    plugin._theater = fake

    res = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f", character_id=" character_2 "))

    assert res.ok is True
    assert fake.story_reads == ["character_2"]
    assert fake.memory_reads == ["character_2"]


def test_import_theater_story_missing_row_errors() -> None:
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = FakeTheater(stories=[])
    res = _run(plugin.import_theater_story(story_id="tv_ghost"))
    assert res.ok is False


def test_export_card_returns_st_v2_json(tmp_path: Path) -> None:
    plugin = _make_plugin()
    plugin._export_dir = lambda: tmp_path  # type: ignore[method-assign]
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name="露娜", description="月之少女", personality="温柔", tags=["猫"]))
    card_id = created.value["card"]["id"]

    res = _run(plugin.export_card(card_id=card_id))
    assert res.ok is True
    v2 = res.value["card_json"]
    assert v2["spec"] == "chara_card_v2"
    assert v2["spec_version"] == "2.0"
    data = v2["data"]
    assert data["name"] == "露娜"
    assert data["description"] == "月之少女"
    assert data["personality"] == "温柔"
    assert data["tags"] == ["猫"]
    assert "entries" in data["character_book"]

    # 落盘到插件导出目录，回传目录/文件名供面板打开定位。
    file_name = res.value["file_name"]
    dir_path = Path(res.value["dir_path"])
    file_path = Path(res.value["file_path"])
    assert dir_path == tmp_path
    assert file_path == tmp_path / file_name
    assert file_path.is_file()
    on_disk = json.loads(file_path.read_text(encoding="utf-8"))
    assert on_disk == v2


def test_export_card_filename_sanitized_for_illegal_chars(tmp_path: Path) -> None:
    plugin = _make_plugin()
    plugin._export_dir = lambda: tmp_path  # type: ignore[method-assign]
    _run(plugin.on_startup())
    created = _run(plugin.create_card(name='a/b\\c:d*e?f"g|h', description="x"))
    card_id = created.value["card"]["id"]
    res = _run(plugin.export_card(card_id=card_id))
    assert res.ok is True
    file_name = res.value["file_name"]
    assert "/" not in file_name and "\\" not in file_name
    assert ":" not in file_name and "*" not in file_name
    assert "?" not in file_name and '"' not in file_name and "|" not in file_name
    assert file_name.endswith(".json")


def test_theater_cast_options_reports_switch_and_candidates() -> None:
    """登台开关与候选名单原样透出，供面板显示「跟随当前角色 / 指定角色」。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    fake._cast_payload = {
        "ok": True,
        "enabled": True,
        "character_id": "character_2",
        "characters": [{"character_id": "character_2", "name": "小满"}, {"bad": "row"}],
    }
    plugin._theater = fake

    res = _run(plugin.theater_cast_options())

    assert res.ok is True
    assert res.value["supported"] is True
    assert res.value["enabled"] is True
    assert res.value["character_id"] == "character_2"
    assert res.value["characters"] == [{"character_id": "character_2", "name": "小满"}]


def test_theater_cast_options_reports_unsupported_on_old_host() -> None:
    """旧版宿主没有登台接口（404）时如实报不支持，不当作失败、也不猜开关状态。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    fake._cast_error = theater_client.TheaterClientError("HTTP 404：剧场请求被拒绝", 404)
    plugin._theater = fake

    res = _run(plugin.theater_cast_options())

    assert res.ok is True
    assert res.value == {
        "supported": False, "enabled": False, "character_id": "", "characters": [],
    }


def test_theater_cast_options_maps_unknown_reason() -> None:
    """后端 ok=false 时用 reason 当错误文案；读失败则给出可读提示。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    fake._cast_payload = {"ok": False, "reason": "numeric_cast_options_unavailable"}
    plugin._theater = fake
    failed = _run(plugin.theater_cast_options())
    assert failed.ok is False
    assert "名单" in str(failed.error)

    fake._cast_error = theater_client.TheaterClientError(
        "HTTP 500：numeric_cast_state_unavailable：剧场请求被拒绝", 500
    )
    hinted = _run(plugin.theater_cast_options())
    assert hinted.ok is False
    assert "登台开关" in str(hinted.error)


def test_theater_stories_reads_a_selected_character() -> None:
    """按角色读剧本时把 character_id 透给两个接口，并回传 current_character。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater(stories=[{"story_id": "tv_a", "title": "露娜"}])
    plugin._theater = fake

    default_read = _run(plugin.theater_stories())
    assert default_read.ok is True
    assert default_read.value["current_character"] is True
    assert fake.story_reads == [""] and fake.memory_reads == [""]

    cast_read = _run(plugin.theater_stories(character_id="character_2"))
    assert cast_read.ok is True
    assert cast_read.value["current_character"] is False
    assert fake.story_reads == ["", "character_2"]
    assert fake.memory_reads == ["", "character_2"]


def test_theater_stories_hints_when_the_role_has_no_stage_access() -> None:
    """未开启登台开关时宿主回 409：提示去剧场页开启并选中角色，而不是抛原始 reason。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    error = theater_client.TheaterClientError(
        "HTTP 409：catgirl_changed_requires_new_session：剧场请求被拒绝", 409
    )

    def _raise(character_id: str = ""):
        raise error

    fake.list_stories = _raise
    plugin._theater = fake

    res = _run(plugin.theater_stories(character_id="character_2"))

    assert res.ok is False
    assert "指定已安装角色登台" in str(res.error)


def test_theater_set_cast_writes_switch_and_selected_character() -> None:
    """开启登台时把 enabled + 选中角色写进宿主，并以宿主回执为准回报。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    plugin._theater = fake

    res = _run(plugin.theater_set_cast(enabled=True, character_id=" character_2 "))

    assert res.ok is True
    assert res.value == {
        "supported": True, "changed": True, "enabled": True, "character_id": "character_2",
    }
    assert fake.cast_writes == [(True, "character_2")]


def test_theater_set_cast_enables_without_character_for_empty_roster() -> None:
    """开关关闭时宿主返回的名单恒为空：必须允许「开启但不带角色」，否则面板永远开不了开关。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    plugin._theater = fake

    res = _run(plugin.theater_set_cast(enabled=True, character_id="   "))

    assert res.ok is True
    assert res.value["enabled"] is True
    assert res.value["character_id"] == ""
    assert fake.cast_writes == [(True, "")]


def test_theater_set_cast_closing_sends_no_character() -> None:
    """关闭登台时按宿主语义清空所选角色，即使调用方仍传了 id。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    plugin._theater = fake

    res = _run(plugin.theater_set_cast(enabled=False, character_id="character_2"))

    assert res.ok is True
    assert res.value["enabled"] is False
    assert res.value["character_id"] == ""
    assert fake.cast_writes == [(False, "")]


def test_theater_set_cast_reports_unsupported_on_old_host() -> None:
    """旧版宿主没有写接口（404）时报「不支持」，不当作保存失败。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    fake._cast_write_error = theater_client.TheaterClientError("HTTP 404：剧场请求被拒绝", 404)
    plugin._theater = fake

    res = _run(plugin.theater_set_cast(enabled=True, character_id="character_2"))

    assert res.ok is True
    assert res.value == {
        "supported": False, "changed": False, "enabled": False, "character_id": "",
    }


def test_theater_set_cast_maps_write_reason() -> None:
    """宿主拒绝写入时把 reason 翻成可操作提示；未识别 reason 原样透出。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    fake = FakeTheater()
    fake._cast_write_result = {"ok": False, "reason": "numeric_cast_options_invalid"}
    plugin._theater = fake

    res = _run(plugin.theater_set_cast(enabled=True, character_id="character_2"))

    assert res.ok is False
    assert "候选" in str(res.error)

    fake._cast_write_result = {"ok": False, "reason": "some_future_reason"}
    raw = _run(plugin.theater_set_cast(enabled=True, character_id="character_2"))
    assert raw.ok is False
    assert "some_future_reason" in str(raw.error)


def test_theater_stories_reports_unknown_host_fields_as_null() -> None:
    """旧宿主返回体没有 current_character / memory_available：如实透出 null，不伪造成 False。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    payload = {"ok": True, "stories": [{"story_id": "tv_a", "title": "露娜"}], "character_id": ""}
    fake = FakeTheater(stories=[{"story_id": "tv_a", "title": "露娜"}], list_payload=payload)
    fake.list_memory_stories = lambda character_id="": {
        "ok": True, "stories": [], "character_id": character_id, "memory_available": False,
    }
    plugin._theater = fake

    read = _run(plugin.theater_stories())
    assert read.ok is True
    assert read.value["current_character"] is None
    assert read.value["memory_available"] is False


def test_send_to_theater_keeps_every_story_mapping_per_card() -> None:
    """同一张卡先后送入两个剧本：第一条映射不被顶掉，直达链接指向最新那条。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    card_id = _activate_card(plugin, "露娜")
    story_a = f"tv_{card_id}"[:128]

    plugin._theater = FakeTheater(
        stories=[], import_package={"ok": True, "package": {"story_id": story_a, "title": "露娜"}}
    )
    assert _run(plugin.send_to_theater()).ok is True

    plugin._theater = FakeTheater(
        stories=[], import_package={"ok": True, "package": {"story_id": "tv_second", "title": "露娜二"}}
    )
    assert _run(plugin.send_to_theater()).ok is True

    rows = plugin._store.theater_links()[card_id]
    assert [row["story_id"] for row in rows] == [story_a, "tv_second"]
    assert plugin._store.theater_link(card_id)["story_id"] == "tv_second"
    assert plugin._theater_target_path(card_id) == "/theater?story_id=tv_second"


def test_import_reports_truncation_and_worldbook_dropped() -> None:
    """导入时被截断的描述与超出上限的世界书条目要如实报出，条数按真正入库数量报。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    raw = {
        "spec": "chara_card_v2",
        "data": {
            "name": "露娜",
            "description": "描" * (model.MAX_DESCRIPTION + 50),
            "character_book": {
                "entries": [
                    {"keys": ["月"], "content": f"第{index}条"}
                    for index in range(model.MAX_WORLD_ENTRIES + 5)
                ]
            },
        },
    }
    imported = _run(plugin.import_card(card_json=json.dumps(raw, ensure_ascii=False)))
    assert imported.ok is True
    meta = imported.value["meta"]
    assert meta["worldbook_entries"] == model.MAX_WORLD_ENTRIES
    joined = " | ".join(meta["warnings"])
    assert "描述" in joined and "已截断" in joined
    assert "世界书原文" in joined


def test_import_keeps_quiet_when_nothing_is_lost() -> None:
    """原文没超限时不得报「已截断」，否则每次导入都刷假警告。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    imported = _run(plugin.import_st_card(card_json=json.dumps(V1_CARD, ensure_ascii=False)))
    assert imported.ok is True
    joined = " | ".join(imported.value["meta"]["warnings"])
    assert "已截断" not in joined
    assert "世界书原文" not in joined


def test_import_theater_story_refuses_own_outbound_story() -> None:
    """反导入卡再送入剧场后，导入它自己那条剧本会把完整设定覆盖成截断版：必须拒绝。"""
    plugin = _make_plugin()
    _run(plugin.on_startup())
    plugin._theater = FakeTheater(stories=[_THEATER_ROW])
    created = _run(plugin.import_theater_story(story_id="tv_f64ea1b30d56455f"))
    card_id = created.value["card_id"]

    long_description = "这是我自己补完的完整设定。" * 40
    plugin._store.update_card(
        card_id, {"description": long_description, "personality": "我手写的性格"}
    )
    before = plugin._store.get_card(card_id)
    assert len(before["description"]) > 100

    # 送入后宿主里出现这张卡自己那条剧本，标题与身份都取自本卡（送入同时写入剧场映射）
    own_story = f"tv_{card_id}"[:128]
    plugin._store.upsert_theater_link(card_id, own_story, "星野汐")
    plugin._theater = FakeTheater(stories=[dict(_THEATER_ROW, story_id=own_story)])
    res = _run(plugin.import_theater_story(story_id=own_story))

    assert res.ok is False
    assert "重新送入" in str(res.error)
    after = plugin._store.get_card(card_id)
    assert after["description"] == before["description"]
    assert after["personality"] == before["personality"]


def test_story_id_for_card_matches_send_path() -> None:
    """发送与反导入共用同一个派生口径，避免两边各写一份截断规则、早晚漂掉。"""
    from neko_tavern import theater_pack

    card_id = "0f3a1c9d8b7e4655a1b2c3d4e5f60718"
    assert theater_pack.story_id_for_card(card_id) == f"tv_{card_id}"[:128]
    assert theater_pack.story_id_for_card(" " + card_id + " ") == f"tv_{card_id}"[:128]
    assert len(theater_pack.story_id_for_card("x" * 200)) == 128
