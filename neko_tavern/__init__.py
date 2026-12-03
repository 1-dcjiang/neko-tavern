"""neko_tavern — N.E.K.O 角色卡与会话档案管理插件（酒馆角色库方向）。

边界：本插件不另起模型后端、不独立聊天；对话仍走 N.E.K.O 宿主通道，
插件负责角色卡 / 世界书条目 / 快捷话术的持久化管理，以及当前角色人设装配。
"""

from __future__ import annotations

import os
from typing import Any

from plugin.sdk.plugin import (
    Err,
    NekoPluginBase,
    Ok,
    SdkError,
    lifecycle,
    neko_plugin,
    plugin_entry,
    ui,
)

from . import card_importer
from . import tavern_model as model
from .tavern_store import StoreError, TavernStore

PLUGIN_ID = "neko_tavern"

DEFAULT_SETTINGS: dict[str, Any] = {
    "enabled": True,
    "confirm_destructive": True,
    "include_worldbook_in_persona": True,
    "include_example_in_persona": False,
    "max_cards": 200,
    "max_notes_per_card": 500,
    "max_snippets": 300,
}

_SETTING_RANGES: dict[str, tuple[int, int]] = {
    "max_cards": (1, 1000),
    "max_notes_per_card": (1, 5000),
    "max_snippets": (1, 5000),
}


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "是", "开启"}
    return bool(value)


@neko_plugin
class NekoTavernPlugin(NekoPluginBase):
    """角色卡 / 会话档案 / 话术片段管理，附当前角色人设装配。"""

    def __init__(self, ctx):
        super().__init__(ctx)
        self._settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._store = TavernStore()
        self._ready = False

    # ── 生命周期 ──────────────────────────────────────────────────────────

    @lifecycle(id="startup")
    async def on_startup(self, **_):
        await self._load_settings()
        await self._load_state()
        self._ready = True
        self.report_status({"ready": True, "cards": len(self._store.list_cards())})
        return Ok({"status": "ready", "cards": len(self._store.list_cards())})

    @lifecycle(id="shutdown")
    async def on_shutdown(self, **_):
        self._ready = False
        return Ok({"status": "shutdown"})

    @lifecycle(id="config_change")
    async def on_config_change(self, **_):
        await self._load_settings()
        return Ok({"status": "config_updated"})

    # ── 配置与持久化 ──────────────────────────────────────────────────────

    async def _load_settings(self) -> None:
        merged = dict(DEFAULT_SETTINGS)
        try:
            cfg = await self.config.dump(timeout=5.0)
            raw = (cfg or {}).get("settings") or {}
        except Exception as exc:  # noqa: BLE001 - 宿主配置读取失败要回退默认值
            self.logger.warning("读取配置失败，使用默认值: %s", exc)
            self._settings = merged
            return
        if not isinstance(raw, dict):
            self._settings = merged
            return
        for key, default in DEFAULT_SETTINGS.items():
            if key not in raw:
                continue
            try:
                if isinstance(default, bool):
                    value = _as_bool(raw[key], default)
                else:
                    value = int(raw[key])
            except (TypeError, ValueError, OverflowError):
                self.logger.warning("配置 %s 类型不合法，保留默认值", key)
                continue
            if key in _SETTING_RANGES:
                low, high = _SETTING_RANGES[key]
                if not low <= value <= high:
                    self.logger.warning("配置 %s 超出范围 %d~%d，保留默认值", key, low, high)
                    continue
            merged[key] = value
        self._settings = merged

    async def _load_state(self) -> None:
        try:
            state = await self.store.get("state")
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("读取持久化状态失败，按空库启动: %s", exc)
            state = None
        self._store = TavernStore(state)

    async def _persist(self) -> None:
        await self.store.set("state", self._store.dump())

    def _t(self, key: str, default: str, **kwargs: Any) -> str:
        try:
            return self.i18n.t(key, default=default, **kwargs)
        except Exception:  # noqa: BLE001 - i18n 缺失回退默认
            return default

    def _check_enabled(self) -> str | None:
        if not self._settings.get("enabled", True):
            return "插件已在设置中关闭，操作未执行"
        return None

    @staticmethod
    def _destructive_blocked(confirmed: bool) -> bool:
        return not confirmed

    # ── 内部共享操作 ─────────────────────────────────────────────────────

    def _get_active_id(self, card_id: str) -> str:
        if card_id:
            return card_id
        active = self._store.active_card()
        if active is None:
            raise StoreError("未指定角色卡，且当前没有激活的角色卡")
        return active["id"]

    async def _create_card(self, fields: dict[str, Any]) -> dict[str, Any]:
        name = model.sanitize_text(fields.get("name", ""), model.MAX_NAME, False)
        if not name:
            raise StoreError("角色名不能为空")
        card = model.make_card(fields, source="local")
        return self._store.add_card(card, self._settings["max_cards"])

    async def _import_card(self, card_json: str, file_path: str) -> dict[str, Any]:
        if file_path:
            if not os.path.isabs(file_path):
                raise StoreError("file_path 必须是绝对路径；请先定位角色卡文件完整路径")
            if not os.path.isfile(file_path):
                raise StoreError(f"角色卡文件不存在：{file_path}")
            with open(file_path, "rb") as fh:
                source: Any = fh.read()
        else:
            source = card_json
        parsed = card_importer.parse_st_card(source)
        card = model.make_card(parsed["card"], source="st_import")
        created = self._store.add_card(card, self._settings["max_cards"])
        return {"card": model.brief_card(created), "meta": parsed["meta"]}

    # ── AI 入口：角色卡 ──────────────────────────────────────────────────

    @plugin_entry(
        id="list_cards",
        name="列出角色卡",
        description=(
            "列出本插件保存的角色卡（名称、标签、好感度、备注数、世界书条目数）。"
            "用户想查看已建角色、切换角色前浏览时调用；query 可按名称/标签/描述过滤。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "可选过滤词，匹配名称/标签/描述"},
            },
        },
        llm_result_fields=["cards", "active_card_id", "count"],
    )
    async def list_cards(self, query: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        cards = model.search_cards(self._store.list_cards(), query)
        return Ok({
            "cards": [model.brief_card(c) for c in cards],
            "active_card_id": self._store.dump().get("active_card_id"),
            "count": len(cards),
        })

    @plugin_entry(
        id="get_card",
        name="读取角色卡",
        description=(
            "读取一张角色卡的完整字段（描述/性格/场景/开场白/示例对话/世界书条目/话术等）。"
            "不传 card_id 时返回当前激活角色卡。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "角色卡 id，留空取当前激活角色"},
            },
        },
    )
    async def get_card(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        target = self._get_active_id(card_id)
        card = self._store.get_card(target)
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="create_card",
        name="新建角色卡",
        description=(
            "新建一张角色卡。name 必填；其余为可选设定字段。"
            "⚠️ 只保存到本插件私有库，不会改写宿主本体人格；worldbook 为世界书条目列表，"
            "每条含 keys(触发词)、content(条目内容)、comment(备注)、constant(是否常驻)、order(排序)。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "角色名，必填"},
                "description": {"type": "string", "description": "角色描述/核心设定"},
                "personality": {"type": "string", "description": "性格概述"},
                "scenario": {"type": "string", "description": "场景/世界观设定"},
                "first_mes": {"type": "string", "description": "开场白/第一条消息"},
                "mes_example": {"type": "string", "description": "示例对话，{{user}}/{{char}} 形式"},
                "system_prompt": {"type": "string", "description": "附加系统提示"},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "标签"},
            },
            "required": ["name"],
        },
        llm_result_fields=["card", "brief"],
    )
    async def create_card(self, name: str = "", description: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        fields = {"name": name, "description": description}
        for key in ("personality", "scenario", "first_mes", "mes_example",
                    "system_prompt", "tags"):
            if key in _:
                fields[key] = _[key]
        try:
            card = await self._create_card(fields)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="update_card",
        name="更新角色卡",
        description="更新指定角色卡的可编辑字段；只写入传入的字段，未传字段保持不变。",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
                "name": {"type": "string"},
                "description": {"type": "string"},
                "personality": {"type": "string"},
                "scenario": {"type": "string"},
                "first_mes": {"type": "string"},
                "mes_example": {"type": "string"},
                "system_prompt": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["card_id"],
        },
    )
    async def update_card(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        fields = {k: v for k, v in _.items() if k != "card_id"}
        try:
            card = self._store.update_card(card_id, fields)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="delete_card",
        name="删除角色卡",
        description=(
            "删除指定角色卡及其会话档案、挂在该卡上的话术。"
            "⚠️ 不可撤销；开启了“破坏性操作确认”时必须 confirmed=true 才执行。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
                "confirmed": {"type": "boolean", "description": "确认删除，默认 false"},
            },
            "required": ["card_id"],
        },
    )
    async def delete_card(self, card_id: str = "", confirmed: bool = False, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        if self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("删除不可撤销：请确认后传 confirmed=true 再执行"))
        try:
            self._store.delete_card(card_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"deleted": card_id})

    @plugin_entry(
        id="activate_card",
        name="激活角色卡",
        description="把指定角色卡设为当前激活角色；后续人设装配与会话档案都挂到这张卡上。",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
            },
            "required": ["card_id"],
        },
    )
    async def activate_card(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            card = self._store.activate(card_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"active_card_id": card["id"], "brief": model.brief_card(card)})

    @plugin_entry(
        id="import_st_card",
        name="导入酒馆角色卡",
        description=(
            "导入 SillyTavern 角色卡：接受 JSON 文本或 .json/.png 角色卡文件的绝对路径。"
            "支持 V1 扁平卡与 V2/V3 data 包裹卡（含内嵌世界书）；不兼容字段跳过并在 meta.skipped_fields 列出。"
            "⚠️ file_path 必须是绝对路径。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "card_json": {"type": "string", "description": "角色卡 JSON 文本，与 file_path 二选一"},
                "file_path": {"type": "string", "description": "角色卡文件绝对路径（.json/.png）"},
            },
        },
        llm_result_fields=["card", "meta"],
    )
    async def import_st_card(self, card_json: str = "", file_path: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            result = await self._import_card(card_json, file_path)
            await self._persist()
        except (StoreError, card_importer.CardImportError) as exc:
            return Err(SdkError(str(exc)))
        return Ok(result)

    @plugin_entry(
        id="export_cards",
        name="导出角色卡",
        description="导出全部角色卡（含会话档案与世界书）为 JSON 数据，供备份或迁移。",
        input_schema={"type": "object", "properties": {}},
    )
    async def export_cards(self, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        return Ok({
            "cards": self._store.list_cards(),
            "snippets": self._store.list_snippets(),
            "count": len(self._store.list_cards()),
        })

    @plugin_entry(
        id="get_active_persona",
        name="取当前角色人设",
        description=(
            "装配当前激活角色的人设（描述/性格/场景/常驻世界书/可选示例对话/系统提示）。"
            "开始角色扮演、或用户要求代入当前角色时调用；返回 persona_text 供模型采用角色口吻。"
            "没有激活角色时返回空人设，不要编造角色设定。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "include_example": {"type": "boolean", "description": "是否把示例对话纳入人设，默认取设置"},
            },
        },
        llm_result_fields=["name", "persona_text", "system_prompt", "greeting"],
    )
    async def get_active_persona(self, include_example: bool | None = None, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        card = self._store.active_card()
        if card is None:
            return Ok({"name": "", "persona_text": "", "system_prompt": "",
                       "greeting": "", "worldbook_entries": []})
        include_ex = self._settings["include_example_in_persona"]
        if include_example is not None:
            include_ex = bool(include_example)
        persona = model.assemble_persona(
            card,
            include_worldbook=self._settings["include_worldbook_in_persona"],
            include_example=include_ex,
        )
        return Ok(persona)

    # ── AI 入口：会话档案 ─────────────────────────────────────────────────

    @plugin_entry(
        id="add_session_note",
        name="记录角色档案备注",
        description=(
            "往指定角色（默认当前激活角色）的会话档案写一条备注：偏好、关系进展、约定、伏笔等。"
            "pinned=true 表示长期保留；tag 为可选归类。"
        ),
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "备注内容，保留原话"},
                "tag": {"type": "string", "description": "可选标签"},
                "pinned": {"type": "boolean", "description": "是否长期保留"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["text"],
        },
    )
    async def add_session_note(self, text: str = "", tag: str = "",
                              pinned: bool = False, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            target = self._get_active_id(card_id)
            note = model.make_note(text, tag, pinned)
            self._store.add_note(target, note, self._settings["max_notes_per_card"])
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"note": note})

    @plugin_entry(
        id="list_session_notes",
        name="读取角色会话档案",
        description="读取指定角色（默认当前角色）的会话档案：好感度、摘要、备注列表。",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
        },
    )
    async def list_session_notes(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            target = self._get_active_id(card_id)
            card = self._store.get_card(target)
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        sess = card.get("session") or {}
        return Ok({"card_id": target, "session": sess, "brief": model.brief_card(card)})

    @plugin_entry(
        id="delete_session_note",
        name="删除档案备注",
        description="删除指定角色的一条档案备注；开启破坏性确认时需 confirmed=true。",
        input_schema={
            "type": "object",
            "properties": {
                "note_id": {"type": "string", "description": "备注 id"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
                "confirmed": {"type": "boolean", "description": "确认删除"},
            },
            "required": ["note_id"],
        },
    )
    async def delete_session_note(self, note_id: str = "", card_id: str = "",
                                  confirmed: bool = False, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        if self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("删除不可撤销：请确认后传 confirmed=true 再执行"))
        try:
            target = self._get_active_id(card_id)
            self._store.delete_note(target, note_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"deleted": note_id})

    @plugin_entry(
        id="set_affection",
        name="更新角色好感度",
        description="记录指定角色（默认当前角色）的好感度，范围 -100~100。",
        input_schema={
            "type": "object",
            "properties": {
                "value": {"type": "integer", "description": "好感度 -100~100"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["value"],
        },
    )
    async def set_affection(self, value: int = 0, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            target = self._get_active_id(card_id)
            sess = self._store.set_affection(target, value)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"session": sess})

    # ── AI 入口：话术片段 ─────────────────────────────────────────────────

    @plugin_entry(
        id="list_snippets",
        name="列出话术片段",
        description="列出快捷话术片段；可按角色卡过滤，不传返回全部。",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "只看挂在该角色卡上的话术，留空返回全部"},
            },
        },
    )
    async def list_snippets(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        snippets = self._store.list_snippets(card_id or None)
        return Ok({"snippets": snippets, "count": len(snippets)})

    @plugin_entry(
        id="create_snippet",
        name="新建话术片段",
        description="保存一条快捷话术；可挂到指定角色卡，也可作为全局话术。",
        input_schema={
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "话术标签/简称"},
                "snippet": {"type": "string", "description": "话术正文"},
                "card_id": {"type": "string", "description": "绑定的角色卡 id，留空为全局话术"},
            },
            "required": ["label", "snippet"],
        },
    )
    async def create_snippet(self, label: str = "", snippet: str = "",
                             card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        if not model.sanitize_text(label, model.MAX_LABEL, False):
            return Err(SdkError("话术标签不能为空"))
        try:
            item = model.make_snippet(label, snippet, card_id or None)
            self._store.add_snippet(item, self._settings["max_snippets"])
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"snippet": item})

    @plugin_entry(
        id="delete_snippet",
        name="删除话术片段",
        description="删除一条快捷话术；开启破坏性确认时需 confirmed=true。",
        input_schema={
            "type": "object",
            "properties": {
                "snippet_id": {"type": "string", "description": "话术 id"},
                "confirmed": {"type": "boolean", "description": "确认删除"},
            },
            "required": ["snippet_id"],
        },
    )
    async def delete_snippet(self, snippet_id: str = "", confirmed: bool = False, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        if self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("删除不可撤销：请确认后传 confirmed=true 再执行"))
        try:
            self._store.delete_snippet(snippet_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"deleted": snippet_id})

    # ── UI 面板 ───────────────────────────────────────────────────────────

    @ui.context(id="dashboard")
    async def dashboard_context(self):
        active = self._store.active_card()
        return {
            "config": dict(self._settings),
            "active_card_id": self._store.dump().get("active_card_id"),
            "cards": [model.brief_card(c) for c in self._store.list_cards()],
            "active": active,
            "snippets": self._store.list_snippets(),
            "status": {"ready": self._ready, "enabled": self._settings.get("enabled", True)},
        }

    @ui.action(id="save_card", label="保存角色卡", tone="primary", refresh_context=True)
    async def save_card(self, card: dict[str, Any] | None = None, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        if not isinstance(card, dict):
            return Err(SdkError("card 必须是对象"))
        try:
            card_id = card.get("card_id") or card.get("id") or ""
            if card_id:
                updated = self._store.update_card(card_id, card)
                result = {"card": updated, "brief": model.brief_card(updated)}
            else:
                created = await self._create_card(card)
                result = {"card": created, "brief": model.brief_card(created)}
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok(result)

    @ui.action(id="import_card", label="导入酒馆卡", refresh_context=True)
    async def import_card(self, card_json: str = "", file_path: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            result = await self._import_card(card_json, file_path)
            await self._persist()
        except (StoreError, card_importer.CardImportError) as exc:
            return Err(SdkError(str(exc)))
        return Ok(result)

    @ui.action(id="save_settings", label="保存设置", tone="primary", refresh_context=True)
    async def save_settings(self, config: dict[str, Any] | None = None, **_):
        if not isinstance(config, dict):
            return Err(SdkError("config 必须是对象"))
        updates: dict[str, Any] = {}
        for key, default in DEFAULT_SETTINGS.items():
            if key not in config:
                continue
            try:
                if isinstance(default, bool):
                    value = _as_bool(config[key], default)
                else:
                    value = int(config[key])
            except (TypeError, ValueError, OverflowError):
                continue
            if key in _SETTING_RANGES:
                low, high = _SETTING_RANGES[key]
                if not low <= value <= high:
                    self.logger.warning("配置 %s 超出范围 %d~%d，忽略该值", key, low, high)
                    continue
            updates[key] = value
        try:
            await self.config.update({"settings": updates})
        except Exception as exc:  # noqa: BLE001
            return Err(SdkError(f"写回设置失败: {exc}"))
        self._settings.update(updates)
        return Ok({"config": dict(self._settings)})

    # ── UI action 薄包装：复用 AI 入口逻辑，供面板按钮调用 ─────────────────────

    @ui.action(id="activate_card_ui", label="设为当前", refresh_context=True)
    async def activate_card_ui(self, card_id: str = "", **_):
        return await self.activate_card(card_id=card_id)

    @ui.action(id="delete_card_ui", label="删除卡片", tone="danger", refresh_context=True)
    async def delete_card_ui(self, card_id: str = "", confirmed: bool = True, **_):
        return await self.delete_card(card_id=card_id, confirmed=confirmed)

    @ui.action(id="add_note_ui", label="加入备注", refresh_context=True)
    async def add_note_ui(self, text: str = "", tag: str = "",
                          pinned: bool = False, card_id: str = "", **_):
        return await self.add_session_note(
            text=text, tag=tag, pinned=pinned, card_id=card_id)

    @ui.action(id="delete_note_ui", label="删除备注", tone="danger", refresh_context=True)
    async def delete_note_ui(self, note_id: str = "", card_id: str = "",
                             confirmed: bool = True, **_):
        return await self.delete_session_note(
            note_id=note_id, card_id=card_id, confirmed=confirmed)

    @ui.action(id="set_affection_ui", label="更新好感度", refresh_context=True)
    async def set_affection_ui(self, value: int = 0, card_id: str = "", **_):
        return await self.set_affection(value=value, card_id=card_id)

    @ui.action(id="save_snippet_ui", label="保存话术", refresh_context=True)
    async def save_snippet_ui(self, label: str = "", snippet: str = "",
                               card_id: str = "", **_):
        return await self.create_snippet(label=label, snippet=snippet, card_id=card_id)

    @ui.action(id="delete_snippet_ui", label="删除话术", tone="danger", refresh_context=True)
    async def delete_snippet_ui(self, snippet_id: str = "", confirmed: bool = True, **_):
        return await self.delete_snippet(snippet_id=snippet_id, confirmed=confirmed)
