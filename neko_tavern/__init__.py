"""neko_tavern — N.E.K.O 角色卡与会话档案管理插件（酒馆角色库方向）。

边界：本插件不另起模型后端、不独立聊天；对话仍走 N.E.K.O 宿主通道，
插件负责角色卡 / 世界书条目 / 快捷话术的持久化管理，以及当前角色人设装配。

记忆隔离：角色扮演产生的人设、档案备注、好感度、关系摘要、话术等全部存放在
本插件私有存储（``self._store`` / 插件私有 store.db），按角色卡独立存档；
不读写宿主本体记忆（不调用本体记忆召回/写入接口），也不主动把角色人设推送进
宿主上下文，避免酒馆角色信息污染本体陪伴记忆。模型需要角色设定时，通过
``@llm_tool`` 入口从本插件私有库按需取用。
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
from pathlib import Path
from typing import Any

from plugin.sdk.plugin import (
    Err,
    NekoPluginBase,
    Ok,
    SdkError,
    lifecycle,
    llm_tool,
    neko_plugin,
    plugin_entry,
    tr,
    ui,
)

from . import card_exporter, card_importer, theater_client, theater_pack
from . import tavern_model as model
from .tavern_store import StoreError, TavernStore

PLUGIN_ID = "neko_tavern"

# 单个角色卡文件（JSON / PNG）允许读取的最大字节数，防止误传超大文件撑爆内存
MAX_IMPORT_BYTES = 20 * 1024 * 1024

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


def _story_rows(payload: Any) -> list[dict[str, Any]]:
    """从剧场 stories 返回体取出行列表：非对象 / stories 非列表 / 行非对象一律忽略，不在 .get 处崩溃。"""
    if not isinstance(payload, dict):
        return []
    rows = payload.get("stories")
    return [row for row in (rows if isinstance(rows, list) else []) if isinstance(row, dict)]


# 宿主剧场拒绝理由 → 面向用户的提示：只翻译「用户能自己解决」的几条，
# 其余 reason 原样透出，避免把未知拒绝翻译成误导性的猜测。
_THEATER_REASON_HINTS: dict[str, str] = {
    "catgirl_changed_requires_new_session": (
        "该角色还没有登台权限：请在本体小剧场页面开启「指定已安装角色登台」并选中这个角色后重试"
    ),
    "theater_cast_character_unavailable": "所选角色已不在已安装角色列表里，请在剧场页重新选择登台角色",
    "numeric_cast_state_unavailable": "读取剧场登台开关失败，请稍后重试",
    "numeric_cast_options_unavailable": "读取剧场登台角色名单失败，请稍后重试",
    "numeric_cast_options_invalid": (
        "所选角色已不在可登台名单里（可能刚被删除或改名），请刷新候选后重新选择"
    ),
    "numeric_cast_options_save_failed": "保存登台设置失败：剧场数据目录不可写，请检查本体剧场目录权限",
    "csrf_validation_failed": "宿主拒绝了这次写入（CSRF 校验未通过），请重试；反复失败请重载插件",
}


def _theater_failure(exc: Exception) -> str:
    """把剧场 reason 映射成人能读的提示；未命中的 reason 原样返回。"""
    message = str(exc)
    for reason, hint in _THEATER_REASON_HINTS.items():
        if reason in message:
            return hint
    return message


def _safe_export_filename(name: str, card_id: str) -> str:
    """把角色卡名清洗成跨平台合法文件名；非法字符替换为下划线，空名回落到 character-<id>。

    末尾保留卡片 id 前 6 位，避免不同卡片同名时互相覆盖导出文件。
    """
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip())
    cleaned = cleaned.strip(" .")[:80]
    suffix = str(card_id or "")[:6] or "card"
    return f"{cleaned or 'character'}-{suffix}.json"


@neko_plugin
class NekoTavernPlugin(NekoPluginBase):
    """角色卡 / 会话档案 / 话术片段管理，附当前角色人设装配。"""

    def __init__(self, ctx):
        super().__init__(ctx)
        self._settings: dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._store = TavernStore()
        self._ready = False
        # 剧场后端客户端：只调用宿主 theater-numeric 既有接口，独立会话/隔离由原生引擎保证
        self._theater = theater_client.TheaterClient()
        # 非 None 表示持久化状态未能可信地读到，此时禁止一切写入，防止用空库覆盖旧存档
        self._persist_error: str | None = "插件尚未完成启动初始化"
        # 上一次成功落盘的状态快照；写盘失败时回滚内存，避免失败改动被下一次成功写入带落盘
        self._last_persisted: dict[str, Any] | None = None

    # ── 生命周期 ──────────────────────────────────────────────────────────

    @lifecycle(id="startup")
    async def on_startup(self, **_):
        await self._load_settings()
        await self._load_state()
        self._ready = True
        self._register_theater_action()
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
        self._settings = self._merge_settings(raw, merged)

    def _merge_settings(self, raw: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
        """按默认值类型解析配置项并钳制范围；非法值保留默认。"""
        merged = dict(base)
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
        return merged

    @staticmethod
    def _result(value: Any) -> tuple[bool, Any]:
        """把 SDK 的 Result（``is_ok()`` + ``value``）或原值统一成 (是否成功, 值)。

        真实 SDK 的 ``store.get/set`` 返回 Result 对象而非原值；直接当原值用会把
        Ok 包裹误判成"空库"，下一次写入就会覆盖旧存档。
        """
        is_ok = getattr(value, "is_ok", None)
        if callable(is_ok):
            return bool(is_ok()), getattr(value, "value", None)
        ok = getattr(value, "ok", None)
        if isinstance(ok, bool):
            return ok, getattr(value, "value", None)
        return True, value

    @staticmethod
    def _result_error(value: Any) -> str:
        error = getattr(value, "error", None)
        return str(error) if error else "未知错误"

    async def _load_state(self) -> None:
        self._persist_error = None
        store = getattr(self, "store", None)
        if store is None:
            self._store = TavernStore()
            self._persist_error = "宿主未提供持久化存储（plugin.store 未启用）"
            self.logger.error("%s；已禁止写入", self._persist_error)
            return
        try:
            outcome = await store.get("state", None)
        except Exception as exc:  # noqa: BLE001 - 读取失败必须落到"禁止写入"而不是空库
            self._store = TavernStore()
            self._persist_error = f"读取持久化状态失败：{type(exc).__name__}: {exc}"
            self.logger.error("%s；已禁止写入，避免用空库覆盖旧存档", self._persist_error)
            return
        ok, raw = self._result(outcome)
        if not ok:
            self._store = TavernStore()
            self._persist_error = f"读取持久化状态失败：{self._result_error(outcome)}"
            self.logger.error("%s；已禁止写入，避免用空库覆盖旧存档", self._persist_error)
            return
        if raw is not None and not isinstance(raw, dict):
            self._store = TavernStore()
            self._persist_error = f"持久化状态格式异常（期望对象，实际 {type(raw).__name__}）"
            self.logger.error("%s；已禁止写入，拒绝用空库覆盖", self._persist_error)
            return
        self._store = TavernStore(raw)
        self._last_persisted = copy.deepcopy(self._store.dump())

    async def _persist(self) -> None:
        if self._persist_error:
            raise StoreError(f"{self._persist_error}；本次修改未写入磁盘")
        snapshot = copy.deepcopy(self._store.dump())
        try:
            outcome = await self.store.set("state", snapshot)
        except Exception as exc:  # noqa: BLE001
            self._rollback_persisted()
            raise StoreError(f"写入持久化存储失败：{type(exc).__name__}: {exc}") from exc
        ok, _ = self._result(outcome)
        if not ok:
            self._rollback_persisted()
            raise StoreError(f"写入持久化存储失败：{self._result_error(outcome)}")
        self._last_persisted = snapshot

    def _rollback_persisted(self) -> None:
        """写盘失败后把内存回滚到上一次成功落盘的快照，保持内存与磁盘一致。"""
        if self._last_persisted is not None:
            self._store = TavernStore(copy.deepcopy(self._last_persisted))

    def _check_enabled(self) -> str | None:
        if not self._settings.get("enabled", True):
            return "插件已在设置中关闭，操作未执行"
        return None

    def _check_writable(self) -> str | None:
        """写操作前置校验：插件已启用，且持久化状态可信可写。"""
        blocked = self._check_enabled()
        if blocked:
            return blocked
        if self._persist_error:
            return (
                f"{self._persist_error}。为避免覆盖旧存档，所有写入已暂停；"
                "请排查插件日志后重载插件"
            )
        return None

    def _export_dir(self) -> Path:
        """导出 JSON 落盘目录（插件私有数据目录下的 ``exports/``）。测试可覆写以隔离磁盘。"""
        return self.data_path("exports")

    @staticmethod
    def _require_id(value: Any, label: str) -> str | None:
        if not isinstance(value, str) or not value.strip():
            return f"必须指定{label}"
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

    async def _import_card(self, card_json: Any, file_path: str) -> dict[str, Any]:
        def _read_file(path: str) -> bytes:
            if not os.path.isabs(path):
                raise StoreError("file_path 必须是绝对路径；请先定位角色卡文件完整路径")
            if not os.path.isfile(path):
                raise StoreError(f"角色卡文件不存在：{path}")
            size = os.path.getsize(path)
            if size > MAX_IMPORT_BYTES:
                raise StoreError(
                    f"角色卡文件过大（{size} 字节），上限 {MAX_IMPORT_BYTES} 字节"
                )
            with open(path, "rb") as fh:
                return fh.read()

        if file_path:
            source: Any = await asyncio.to_thread(_read_file, file_path)
        elif isinstance(card_json, dict):
            source = card_json
        elif isinstance(card_json, str) and card_json.strip():
            source = card_json
        else:
            raise StoreError("card_json 与 file_path 需至少提供一个")
        try:
            # 解析（PNG 块扫描 / base64 / JSON）与建卡是纯 CPU 工作，大图会卡住事件循环，
            # 与文件读取一样放进线程池；仓库写入仍在事件循环内完成。
            def _parse() -> tuple[dict[str, Any], dict[str, Any]]:
                parsed_local = card_importer.parse_st_card(source)
                return parsed_local, model.make_card(parsed_local["card"], source="st_import")

            parsed, card = await asyncio.to_thread(_parse)
            created = self._store.add_card(card, self._settings["max_cards"])
        except (ValueError, TypeError) as exc:
            raise StoreError(f"角色卡字段类型异常：{exc}") from exc
        meta = dict(parsed["meta"])
        # 建卡会按上限截断文本、丢弃超出的世界书条目：按落库结果如实报告，
        # 别让「导入成功」掩盖内容变少，也别让 worldbook_entries 报截断前的条数。
        meta["warnings"] = list(meta.get("warnings") or []) + model.import_loss_warnings(
            parsed["card"], created
        )
        meta["worldbook_entries"] = len(created.get("worldbook") or [])
        return {"card": model.brief_card(created), "meta": meta}

    # ── AI 入口：角色卡 ──────────────────────────────────────────────────

    @llm_tool(
        name="tavern_list_cards",
        description=tr(
            "entry.list_cards.description",
            default=(
                "列出本插件保存的角色卡（名称、标签、好感度、备注数、世界书条目数）。"
                "用户想查看已建角色、切换角色前浏览时调用；query 可按名称/标签/描述过滤。"
            ),
        ),
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "可选过滤词，匹配名称/标签/描述"},
            },
        },
    )
    @plugin_entry(
        id="list_cards",
        name=tr("entry.list_cards.name", default="列出角色卡"),
        description=tr(
            "entry.list_cards.description",
            default=(
                "列出本插件保存的角色卡（名称、标签、好感度、备注数、世界书条目数）。"
                "用户想查看已建角色、切换角色前浏览时调用；query 可按名称/标签/描述过滤。"
            ),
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
            "active_card_id": self._store.active_card_id(),
            "count": len(cards),
        })

    @llm_tool(
        name="tavern_get_card",
        description=tr(
            "entry.get_card.description",
            default=(
                "读取一张角色卡的完整字段（描述/性格/场景/开场白/示例对话/世界书条目/话术等）。"
                "不传 card_id 时返回当前激活角色卡。"
            ),
        ),
        parameters={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "角色卡 id，留空取当前激活角色"},
            },
        },
    )
    @plugin_entry(
        id="get_card",
        name=tr("entry.get_card.name", default="读取角色卡"),
        description=tr(
            "entry.get_card.description",
            default=(
                "读取一张角色卡的完整字段（描述/性格/场景/开场白/示例对话/世界书条目/话术等）。"
                "不传 card_id 时返回当前激活角色卡。"
            ),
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
        try:
            target = self._get_active_id(card_id)
            card = self._store.get_card(target)
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="create_card",
        name=tr("entry.create_card.name", default="新建角色卡"),
        description=tr(
            "entry.create_card.description",
            default=(
                "新建一张角色卡。name 必填；其余为可选设定字段。"
                "⚠️ 只保存到本插件私有库，不会改写宿主本体人格；worldbook 为世界书条目列表，"
                "每条含 keys(触发词)、content(条目内容)、comment(备注)、constant(是否常驻)、order(排序)。"
            ),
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
                "post_history_instructions": {
                    "type": "string", "description": "附加系统提示（置于对话历史之后）",
                },
                "tags": {"type": "array", "items": {"type": "string"}, "description": "标签"},
                "greetings": {"type": "array", "items": {"type": "string"}, "description": "多条开场白"},
                "worldbook": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "keys": {"type": "array", "items": {"type": "string"}},
                            "content": {"type": "string"},
                            "comment": {"type": "string"},
                            "constant": {"type": "boolean"},
                            "order": {"type": "integer"},
                        },
                    },
                    "description": "世界书条目列表",
                },
            },
            "required": ["name"],
        },
        llm_result_fields=["card", "brief"],
    )
    async def create_card(self, name: str = "", description: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        fields: dict[str, Any] = {"name": name, "description": description}
        # 与 update_card 的可写字段保持一致：create 也允许直接写入 post_history_instructions
        for key in ("personality", "scenario", "first_mes", "mes_example",
                    "system_prompt", "post_history_instructions", "tags", "greetings", "worldbook"):
            if key in _:
                fields[key] = _[key]
        try:
            card = await self._create_card(fields)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        # 首张卡创建时仓库会自动设为当前角色：「进入小剧场」直达动作按当前角色推导，需重新注册。
        self._register_theater_action()
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="update_card",
        name=tr("entry.update_card.name", default="更新角色卡"),
        description=tr(
            "entry.update_card.description",
            default="更新指定角色卡的可编辑字段；只写入传入的字段，未传字段保持不变。card_id 必填。",
        ),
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
                "post_history_instructions": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "greetings": {"type": "array", "items": {"type": "string"}},
                "worldbook": {"type": "array", "items": {"type": "object"}},
            },
            "required": ["card_id"],
        },
    )
    async def update_card(self, card_id: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(card_id, "card_id")
        if invalid:
            return Err(SdkError(invalid))
        fields = {k: v for k, v in _.items() if k not in ("card_id", "id")}
        try:
            card = self._store.update_card(card_id, fields)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"card": card, "brief": model.brief_card(card)})

    @plugin_entry(
        id="delete_card",
        name=tr("entry.delete_card.name", default="删除角色卡"),
        description=tr(
            "entry.delete_card.description",
            default=(
                "删除指定角色卡及其会话档案；挂在该卡上的话术降级为全局话术。"
                "⚠️ 不可撤销；开启了“破坏性操作确认”时必须 confirmed=true 才执行。"
            ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(card_id, "card_id")
        if invalid:
            return Err(SdkError(invalid))
        if self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("删除不可撤销：请确认后传 confirmed=true 再执行"))
        try:
            self._store.delete_card(card_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        # 删掉的可能正是当前卡或带剧场映射的卡：刷新列表上的「进入小剧场」直达目标。
        self._register_theater_action()
        return Ok({"deleted": card_id})

    @plugin_entry(
        id="activate_card",
        name=tr("entry.activate_card.name", default="激活角色卡"),
        description=tr(
            "entry.activate_card.description",
            default="把指定角色卡设为当前激活角色；后续人设装配与会话档案都挂到这张卡上。",
        ),
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
            },
            "required": ["card_id"],
        },
    )
    async def activate_card(self, card_id: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(card_id, "card_id")
        if invalid:
            return Err(SdkError(invalid))
        try:
            card = self._store.activate(card_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        # 列表动作的直达 URL 在注册时固化：切卡后必须重注册，否则仍指向上一张卡的剧本。
        self._register_theater_action()
        return Ok({"active_card_id": card["id"], "brief": model.brief_card(card)})

    @plugin_entry(
        id="import_st_card",
        name=tr("entry.import_st_card.name", default="导入酒馆角色卡"),
        description=tr(
            "entry.import_st_card.description",
            default=(
                "导入 SillyTavern 角色卡：接受 JSON 文本或 .json/.png 角色卡文件的绝对路径。"
                "支持 V1 扁平卡与 V2/V3 data 包裹卡（含内嵌世界书，禁用条目自动跳过）；"
                "不兼容字段跳过并在 meta.skipped_fields 列出。不会自动激活，需再调用 activate_card。"
                "⚠️ file_path 必须是绝对路径。"
            ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        try:
            result = await self._import_card(card_json, file_path)
            await self._persist()
        except (StoreError, card_importer.CardImportError, ValueError, TypeError) as exc:
            return Err(SdkError(str(exc)))
        return Ok(result)

    @plugin_entry(
        id="export_cards",
        name=tr("entry.export_cards.name", default="导出角色卡"),
        description=tr(
            "entry.export_cards.description",
            default="导出全部角色卡（含会话档案与世界书）为 JSON 数据，供备份或迁移。",
        ),
        input_schema={"type": "object", "properties": {}},
    )
    async def export_cards(self, **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        return Ok({
            "cards": self._store.list_cards(),
            "snippets": self._store.list_snippets(),
            "active_card_id": self._store.active_card_id(),
            "count": len(self._store.list_cards()),
        })

    @llm_tool(
        name="tavern_active_persona",
        description=tr(
            "entry.get_active_persona.description",
            default=(
                "装配当前激活角色的人设（描述/性格/场景/常驻世界书/可选示例对话/系统提示）。"
                "开始角色扮演、或用户要求代入当前角色时调用；返回 persona_text 供模型采用角色口吻。"
                "人设只来自本插件私有角色库，没有激活角色时返回空人设，不要编造角色设定。"
            ),
        ),
        parameters={
            "type": "object",
            "properties": {
                "include_example": {"type": "boolean", "description": "是否把示例对话纳入人设，默认取设置"},
            },
        },
    )
    @plugin_entry(
        id="get_active_persona",
        name=tr("entry.get_active_persona.name", default="取当前角色人设"),
        description=tr(
            "entry.get_active_persona.description",
            default=(
                "装配当前激活角色的人设（描述/性格/场景/常驻世界书/可选示例对话/系统提示）。"
                "开始角色扮演、或用户要求代入当前角色时调用；返回 persona_text 供模型采用角色口吻。"
                "没有激活角色时返回空人设，不要编造角色设定。"
            ),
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
        return Ok(model.assemble_persona(
            card,
            include_worldbook=self._settings["include_worldbook_in_persona"],
            include_example=include_ex,
        ))

    # ── AI 入口：会话档案 ─────────────────────────────────────────────────

    @plugin_entry(
        id="add_session_note",
        name=tr("entry.add_session_note.name", default="记录角色档案备注"),
        description=tr(
            "entry.add_session_note.description",
            default=(
                "往指定角色（默认当前激活角色）的会话档案写一条备注：偏好、关系进展、约定、伏笔等。"
                "pinned=true 表示长期保留；tag 为可选归类。"
            ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        if not model.sanitize_text(text, model.MAX_NOTE_TEXT):
            return Err(SdkError("备注内容不能为空"))
        try:
            target = self._get_active_id(card_id)
            note = model.make_note(text, tag, pinned)
            self._store.add_note(target, note, self._settings["max_notes_per_card"])
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"note": note})

    @llm_tool(
        name="tavern_session_notes",
        description=tr(
            "entry.list_session_notes.description",
            default="读取指定角色（默认当前角色）的会话档案：好感度、摘要、备注列表。",
        ),
        parameters={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
        },
    )
    @plugin_entry(
        id="list_session_notes",
        name=tr("entry.list_session_notes.name", default="读取角色会话档案"),
        description=tr(
            "entry.list_session_notes.description",
            default="读取指定角色（默认当前角色）的会话档案：好感度、摘要、备注列表。",
        ),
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
        return Ok({"card_id": target, "session": dict(card.get("session") or {}),
                   "brief": model.brief_card(card)})

    @plugin_entry(
        id="delete_session_note",
        name=tr("entry.delete_session_note.name", default="删除档案备注"),
        description=tr(
            "entry.delete_session_note.description",
            default="删除指定角色的一条档案备注；开启破坏性确认时需 confirmed=true。",
        ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(note_id, "note_id")
        if invalid:
            return Err(SdkError(invalid))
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
        name=tr("entry.set_affection.name", default="更新角色好感度"),
        description=tr(
            "entry.set_affection.description",
            default="记录指定角色（默认当前角色）的好感度，范围 -100~100，超出自动钳制。",
        ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        try:
            target = self._get_active_id(card_id)
            sess = self._store.set_affection(target, model.clamp_affection(value))
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"session": sess})

    @plugin_entry(
        id="set_session_summary",
        name=tr("entry.set_session_summary.name", default="更新角色档案摘要"),
        description=tr(
            "entry.set_session_summary.description",
            default=(
                "写入指定角色（默认当前角色）的档案摘要：一段话概括当前关系阶段与剧情进展，"
                "覆盖旧摘要。剧情推进到新阶段、或用户要求总结当前故事时调用。"
            ),
        ),
        input_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "摘要正文，一段话"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["summary"],
        },
    )
    async def set_session_summary(self, summary: str = "", card_id: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        if not model.sanitize_text(summary, model.MAX_DESCRIPTION):
            return Err(SdkError("摘要内容不能为空"))
        try:
            target = self._get_active_id(card_id)
            sess = self._store.set_summary(target, summary)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"session": sess})

    # ── AI 入口：话术片段 ─────────────────────────────────────────────────

    @llm_tool(
        name="tavern_list_snippets",
        description=tr(
            "entry.list_snippets.description",
            default="列出快捷话术片段；可按角色卡过滤，不传返回全部（含全局话术）。",
        ),
        parameters={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "只看挂在该角色卡上的话术，留空返回全部"},
            },
        },
    )
    @plugin_entry(
        id="list_snippets",
        name=tr("entry.list_snippets.name", default="列出话术片段"),
        description=tr(
            "entry.list_snippets.description",
            default="列出快捷话术片段；可按角色卡过滤，不传返回全部（含全局话术）。",
        ),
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
        name=tr("entry.create_snippet.name", default="新建话术片段"),
        description=tr(
            "entry.create_snippet.description",
            default="保存一条快捷话术；可挂到指定角色卡，也可作为全局话术。",
        ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        if not model.sanitize_text(label, model.MAX_LABEL, False):
            return Err(SdkError("话术标签不能为空"))
        if not model.sanitize_text(snippet, model.MAX_SNIPPET):
            return Err(SdkError("话术正文不能为空"))
        if card_id and card_id not in {c["id"] for c in self._store.list_cards()}:
            return Err(SdkError(f"角色卡不存在：{card_id}"))
        try:
            item = model.make_snippet(label, snippet, card_id or None)
            self._store.add_snippet(item, self._settings["max_snippets"])
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"snippet": item})

    @plugin_entry(
        id="delete_snippet",
        name=tr("entry.delete_snippet.name", default="删除话术片段"),
        description=tr(
            "entry.delete_snippet.description",
            default="删除一条快捷话术；开启破坏性确认时需 confirmed=true。",
        ),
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
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(snippet_id, "snippet_id")
        if invalid:
            return Err(SdkError(invalid))
        if self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("删除不可撤销：请确认后传 confirmed=true 再执行"))
        try:
            self._store.delete_snippet(snippet_id)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"deleted": snippet_id})

    # ── 小剧场补齐层：复用原生 theater-numeric 独立会话引擎 ──────────────────

    def _theater_target_path(self, card_id: str = "") -> str:
        """推导本体小剧场直达相对路径；有对应剧本时带上 story_id，否则进选剧页。"""
        # 一张卡可以挂多个剧本：直达链接一律用最近一次送入的那条。
        link = self._store.theater_link(card_id) if card_id else None
        if link is None:
            link = self._store.theater_link(self._store.active_card_id() or "")
        # 没有对应映射时进选剧页，不回退到任意一张卡的剧本，避免跳错角色剧情。
        story_id = str((link or {}).get("story_id") or "").strip()
        return f"/theater?story_id={story_id}" if story_id else "/theater"

    def _theater_page_url(self, card_id: str = "") -> str:
        """剧场页面绝对地址（剧场后端与插件管理窗口不同源，必须用绝对地址）。"""
        return self._theater.base_url + self._theater_target_path(card_id)

    async def _drop_stale_theater_link(self, card_id: str, story_id: str = "") -> None:
        """送入失败后清掉指向已失效剧本的映射并尽量落盘。

        只清 ``story_id`` 这一条：同一张卡挂着的其它剧本仍然有效，不能一起清掉。
        写盘失败只记日志、不向上抛：调用方本来就要返回导入失败的原始错误。
        ``_persist`` 失败时会把内存回滚到上一次落盘的快照（映射随之复活），所以这里在
        回滚后的内存上再清一次，保证清理在下一次成功写盘时一并生效，而不是悄悄复活。
        """
        self._store.clear_theater_link(card_id, story_id)
        try:
            await self._persist()
        except StoreError as exc:
            self._store.clear_theater_link(card_id, story_id)
            self.logger.warning("清理剧场映射后写盘失败，将在下次成功写盘时生效：%s", exc)
        self._register_theater_action()

    def _register_theater_action(self) -> None:
        """注册本体列表上的“进入小剧场”直达动作（不改本体，复用宿主既有跳转逻辑）。

        kind=url + open_in=same_tab：由本体前端在当前窗口整页导航到剧场页。
        """
        try:
            self.set_list_actions([
                {
                    "id": "open_theater",
                    "label": tr("ui.open_theater.label", default="进入小剧场"),
                    "kind": "url",
                    "target": self._theater_page_url(),
                    "open_in": "same_tab",
                }
            ])
        except Exception as exc:  # noqa: BLE001 - 列表动作非关键路径，失败不阻断插件
            self.logger.warning("set_list_actions failed: %s", exc)

    @ui.action(
        id="send_to_theater",
        label=tr("ui.send_to_theater.label", default="送入小剧场"),
        tone="primary",
        refresh_context=True,
    )
    @plugin_entry(
        id="send_to_theater",
        name=tr("entry.send_to_theater.name", default="送入小剧场"),
        description=tr(
            "entry.send_to_theater.description",
            default=(
                "仅供面板调用：把当前角色卡转为 Numeric v2.2 剧本并导入原生小剧场，同一角色已有剧本时直接复用；"
                "force=true 表示先删除既有剧本再按最新角色卡重新导入（会级联删除其游玩记录），"
                "开启破坏性确认时需同时传 confirmed=true。"
                "演绎流程与记忆隔离由剧场原生引擎保证，不写入宿主本体记忆。"
            ),
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "角色卡 id，留空取当前激活角色"},
                "force": {"type": "boolean", "description": "重新送入：先删除既有剧本，再按最新角色卡重新导入"},
                "confirmed": {"type": "boolean", "description": "force 破坏性操作确认，面板默认 true"},
            },
        },
    )
    async def send_to_theater(self, card_id: str = "", force: bool = False,
                               confirmed: bool = False, **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        # 重新送入会级联删除既有剧本的会话 / 回执 / 归档，纳入破坏性操作确认闸口。
        if force and self._settings.get("confirm_destructive", True) and self._destructive_blocked(confirmed):
            return Err(SdkError("重新送入会删除既有剧本及其游玩记录：请确认后传 confirmed=true 再执行"))
        try:
            target = self._get_active_id(card_id)
            card = self._store.get_card(target)
        except StoreError as exc:
            return Err(SdkError(str(exc)))

        package = theater_pack.build_numeric_package(
            card, snippets=self._store.list_snippets(card["id"])
        )
        story_id = str(package["meta"]["story_id"])

        def _find(existing: Any) -> dict[str, Any] | None:
            # 剧场返回体异常（非对象 / stories 非列表 / 行非对象）时按"未找到"处理，不在 .get 处崩溃。
            for row in _story_rows(existing):
                if str(row.get("story_id")) == story_id:
                    return row
            return None

        # 幂等：后端已存在同一剧本时直接复用，避免重复导入触发 409 numeric_story_exists。
        try:
            existing = await asyncio.to_thread(self._theater.list_stories)
            story = _find(existing)
        except theater_client.TheaterClientError as exc:
            return Err(SdkError(str(exc)))

        reused = story is not None
        if force and story is not None:
            # 重新送入：先删除既有剧本，再按最新角色卡重新导入，避免旧剧本残留。
            try:
                deleted = await asyncio.to_thread(self._theater.delete_package, story_id)
            except theater_client.TheaterClientError as exc:
                return Err(SdkError(f"删除旧剧场剧本失败：{exc}"))
            # 剧场后端的业务拒绝以 200 + {"ok": false, "reason"} 表达、不抛异常；
            # 不判读会继续导入新包并撞上 numeric_story_exists，把"删除被拒"误报成"导入失败"。
            if not isinstance(deleted, dict) or not deleted.get("ok"):
                reason = deleted.get("reason") if isinstance(deleted, dict) else ""
                return Err(SdkError(f"删除旧剧场剧本失败：{reason or '剧场未确认删除'}"))
            story = None
            reused = False

        if story is None:
            try:
                result = await asyncio.to_thread(self._theater.import_package, package)
            except theater_client.TheaterClientError as exc:
                # 竞态 / 状态漂移：后端实际已存在，回读一次复用，不当作失败。
                if "numeric_story_exists" not in str(exc):
                    # 旧剧本已删、新剧本导入失败：清掉指向已删剧本的陈旧映射，避免直达链接落空。
                    await self._drop_stale_theater_link(card["id"], story_id)
                    return Err(SdkError(str(exc)))
                try:
                    existing = await asyncio.to_thread(self._theater.list_stories)
                    story = _find(existing)
                except theater_client.TheaterClientError:
                    story = None
                if story is None:
                    await self._drop_stale_theater_link(card["id"], story_id)
                    return Err(SdkError(str(exc)))
                reused = True
            else:
                if not isinstance(result, dict) or not result.get("ok"):
                    await self._drop_stale_theater_link(card["id"], story_id)
                    reason = result.get("reason") if isinstance(result, dict) else "剧场返回体异常"
                    return Err(SdkError(f"导入小剧场失败：{reason or '未知错误'}"))
                package_info = result.get("package")
                story = package_info if isinstance(package_info, dict) else {}

        try:
            link = self._store.upsert_theater_link(
                card["id"],
                str(story.get("story_id") or story_id),
                str(story.get("title") or card["name"]),
            )
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        self._register_theater_action()
        return Ok({"story": story, "link": link, "reused": reused})

    @ui.action(
        id="theater_stories",
        label=tr("ui.theater_stories.label", default="读取剧场剧本"),
        refresh_context=False,
    )
    @plugin_entry(
        id="theater_stories",
        name=tr("entry.theater_stories.name", default="读取剧场已有剧本"),
        description=tr(
            "entry.theater_stories.description",
            default=(
                "仅供面板调用：读取原生小剧场已安装剧本及其角色身份（反向读取，只读既有接口，不改剧场）。"
            ),
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "character_id": {
                    "type": "string",
                    "description": "按哪个已安装角色的身份读剧本，留空取当前角色",
                },
            },
        },
    )
    async def theater_stories(self, character_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        # 宿主合入 #5010（指定已安装角色登台）后按 character_id 投影角色身份与记忆摘要：
        # 留空仍是「跟随当前角色」，显式传入则必须已开启登台开关，否则后端回 409 reason。
        target = str(character_id or "").strip()
        try:
            installed = await asyncio.to_thread(self._theater.list_stories, target)
            memory = await asyncio.to_thread(self._theater.list_memory_stories, target)
        except theater_client.TheaterClientError as exc:
            return Err(SdkError(_theater_failure(exc)))

        by_id: dict[str, dict[str, Any]] = {}
        for row in _story_rows(installed) + _story_rows(memory):
            summary = theater_pack.summarize_story(row)
            if summary.get("story_id"):
                by_id[summary["story_id"]] = summary
        char_a = installed.get("character_id") if isinstance(installed, dict) else None
        char_b = memory.get("character_id") if isinstance(memory, dict) else None
        # 旧宿主（#5010 之前）没有这两个字段：如实透出 null。把「缺字段」伪造成 False
        # 会让面板显示「按指定角色读取」——面板反过来据此拼读名单的 character_id。
        current_character = installed.get("current_character") if isinstance(installed, dict) else None
        memory_available = memory.get("memory_available") if isinstance(memory, dict) else None
        return Ok({
            "stories": list(by_id.values()),
            "character_id": str(char_a or char_b or ""),
            # 宿主合入 #5010 后在同一返回体里标明「是否走的当前角色路径」：
            # 原样透出，面板据此区分「跟随当前角色」与「按指定角色读取」。
            "current_character": current_character if isinstance(current_character, bool) else None,
            # 记忆库不可用时宿主置 memory_available=false：透出后面板提示记忆摘要缺失。
            "memory_available": memory_available if isinstance(memory_available, bool) else None,
        })

    @ui.action(
        id="theater_cast_options",
        label=tr("ui.theater_cast_options.label", default="读取登台角色"),
        refresh_context=False,
    )
    @plugin_entry(
        id="theater_cast_options",
        name=tr("entry.theater_cast_options.name", default="读取剧场登台角色"),
        description=tr(
            "entry.theater_cast_options.description",
            default=(
                "仅供面板调用：读取宿主小剧场的「指定已安装角色登台」开关与可登台角色名单。"
                "是否开启、开给哪个角色由面板里的 theater_set_cast 明确提交；"
                "除这一项剧场设置外，插件不改宿主配置与本体记忆。"
            ),
        ),
        kind="action",
    )
    async def theater_cast_options(self, **_):
        """只读登台开关与候选角色；旧版宿主没有该接口时如实报告不支持。"""
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        try:
            view = await asyncio.to_thread(self._theater.cast_options)
        except theater_client.TheaterClientError as exc:
            if exc.status == 404:
                # 旧版宿主没有这条接口：如实报告「不支持」，既不当作失败，也不猜开关状态。
                return Ok({
                    "supported": False,
                    "enabled": False,
                    "character_id": "",
                    "characters": [],
                })
            return Err(SdkError(_theater_failure(exc)))
        if not isinstance(view, dict) or not view.get("ok"):
            reason = str(view.get("reason") or "") if isinstance(view, dict) else ""
            return Err(SdkError(_THEATER_REASON_HINTS.get(reason, reason) or "剧场未返回登台角色名单"))
        rows = view.get("characters")
        characters = []
        for row in rows if isinstance(rows, list) else []:
            # 没有 character_id 的行无法定位角色，面板也无从显示，直接丢弃而不是渲染空条目。
            if not isinstance(row, dict):
                continue
            character_id = str(row.get("character_id") or "")
            if not character_id:
                continue
            characters.append({"character_id": character_id, "name": str(row.get("name") or "")})
        return Ok({
            "supported": True,
            "enabled": bool(view.get("enabled")),
            "character_id": str(view.get("character_id") or ""),
            "characters": characters,
        })

    @ui.action(
        id="theater_set_cast",
        label=tr("ui.theater_set_cast.label", default="应用登台设置"),
        refresh_context=False,
    )
    @plugin_entry(
        id="theater_set_cast",
        name=tr("entry.theater_set_cast.name", default="设置剧场登台角色"),
        description=tr(
            "entry.theater_set_cast.description",
            default=(
                "仅供面板调用：写入宿主小剧场的「指定已安装角色登台」开关与所选角色。"
                "这是插件唯一会改动的宿主剧场设置；不写本体记忆、不改其它配置。"
            ),
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "enabled": {
                    "type": "boolean",
                    "description": "是否开启「指定已安装角色登台」",
                },
                "character_id": {
                    "type": "string",
                    "description": "要登台的已安装角色 id；关闭时忽略",
                },
            },
            "required": ["enabled"],
        },
    )
    async def theater_set_cast(self, enabled: bool = False, character_id: str = "", **_):
        """写登台开关；关闭时由客户端对齐宿主语义（不再带所选角色）。"""
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        want_on = bool(enabled)
        target = str(character_id or "").strip() if want_on else ""
        # 宿主允许且需要「开启但尚未选角色」这条中间态：开关关闭时
        # GET /cast/options 返回的 characters 恒为空（宿主不读名单）。若这里坚持
        # “开启必须带角色”，面板就永远拿不到候选、也永远开不了开关（死锁）。
        # 这里照宿主语义写入，由面板开启后再读名单选人。
        try:
            result = await asyncio.to_thread(self._theater.set_cast_options, want_on, target)
        except theater_client.TheaterClientError as exc:
            if exc.status == 404:
                # 旧版宿主没有这条写接口：如实报「不支持」，不当作写入失败。
                return Ok({
                    "supported": False,
                    "changed": False,
                    "enabled": False,
                    "character_id": "",
                })
            return Err(SdkError(_theater_failure(exc)))
        if not isinstance(result, dict) or not result.get("ok"):
            reason = str(result.get("reason") or "") if isinstance(result, dict) else ""
            return Err(
                SdkError(_THEATER_REASON_HINTS.get(reason, reason) or "剧场未确认登台设置已保存")
            )
        # 以宿主回执为准：关闭时宿主会把 character_id 清空，这里不沿用请求参数。
        return Ok({
            "supported": True,
            "changed": True,
            "enabled": bool(result.get("enabled")),
            "character_id": str(result.get("character_id") or ""),
        })

    @ui.action(
        id="import_theater_story",
        label=tr("ui.import_theater_story.label", default="导入剧场剧本到角色卡"),
        refresh_context=True,
    )
    @plugin_entry(
        id="import_theater_story",
        name=tr("entry.import_theater_story.name", default="导入剧场剧本为角色卡"),
        description=tr(
            "entry.import_theater_story.description",
            default=(
                "仅供面板调用：把原生小剧场里的既有剧本反向导入为插件角色卡；"
                "按 story_id 幂等，只覆盖本插件由剧场导入生成的卡（source=theater_import），"
                "用户自建卡与仅剩记忆摘要的剧本一律不覆盖。"
            ),
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "story_id": {"type": "string", "description": "剧场剧本 story_id"},
                "character_id": {
                    "type": "string",
                    "description": "按哪个已安装角色的身份读剧本，留空取当前角色",
                },
            },
            "required": ["story_id"],
        },
    )
    async def import_theater_story(self, story_id: str = "", character_id: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(story_id, "story_id")
        if invalid:
            return Err(SdkError(invalid))
        # 按哪个角色的身份读：与 theater_stories 一致，留空是「跟随当前角色」。
        # 漏传会在「按角色 B 读出的剧本」上落回当前角色：B 的仅记忆剧本被报不存在、
        # 带占位符名字的剧本会用当前角色的名字建卡。
        target_character = str(character_id or "").strip()
        try:
            installed = await asyncio.to_thread(self._theater.list_stories, target_character)
            memory = await asyncio.to_thread(self._theater.list_memory_stories, target_character)
        except theater_client.TheaterClientError as exc:
            return Err(SdkError(_theater_failure(exc)))

        target_row: dict[str, Any] | None = None
        for row in _story_rows(installed) + _story_rows(memory):
            if str(row.get("story_id") or "") == story_id:
                target_row = row
                break
        if target_row is None:
            return Err(SdkError("剧场剧本不存在或已被删除：" + story_id))

        summary = theater_pack.summarize_story(target_row)
        fields = theater_pack.story_to_card_fields(summary)
        if not str(fields.get("name") or "").strip():
            return Err(SdkError("该剧本缺少标题，无法生成角色卡"))
        if summary.get("memory_only"):
            # 剧本包已删、只剩记忆摘要时身份字段全为空：照原样覆盖会把描述 /
            # 性格 / 场景写成空串（name 是唯一有防空保护的字段）。这类剧本一律不落卡。
            return Err(SdkError(
                "该剧本只剩记忆摘要（剧本包未安装），没有可还原的身份设定，"
                "不写空字段覆盖角色卡；如需保留演绎记录，请用「保存关系摘要」。"
            ))

        # 幂等：按 story_id 复用「本插件由剧场导入生成的卡」，重复导入覆盖映射字段。
        # 只覆盖 source == theater_import 的卡：送入与反导入共用 theater_links，命中的往往
        # 是用户自己写的那张原卡，覆盖会把描述、性格、场景换成剧本的截断版本且无法撤销。
        existing: dict[str, Any] | None = None
        kept_card: dict[str, Any] | None = None
        for link in self._store.iter_theater_links():
            if link.get("story_id") != story_id:
                continue
            card_id = str(link.get("card_id") or "")
            if not card_id:
                continue
            try:
                linked = self._store.get_card(card_id)
            except StoreError:
                continue
            if str(linked.get("source") or "") == "theater_import":
                existing = linked
                break
            if kept_card is None:
                kept_card = linked

        # 这张「剧场导入生成的卡」后来被自己送入过剧场，宿主里就有了它自己那条剧本
        # （story_id == tv_<card_id>）。那条包是按本卡字段**截断后**编译的：再导回来
        # 等于用截断版覆盖本卡的完整设定，且没有确认、不能撤销。改了设定应该「重新送入」。
        if existing is not None:
            own_story = theater_pack.story_id_for_card(str(existing.get("id") or ""))
            if story_id == own_story:
                return Err(SdkError(
                    "这条剧本就是这张卡自己送入剧场时生成的包（内容按送入规则截断过），"
                    "导入会把它覆盖成同一份截断版本，已阻止；要同步改动请用「重新送入（同步最新设定）」。"
                ))

        reused = existing is not None
        note = ""
        try:
            if reused:
                # 覆盖更新只刷新身份文本与创作者；保留已有标签，避免把用户手动加的标签重置为来源标记。
                update_fields = {k: v for k, v in fields.items() if k != "tags"}
                card = self._store.update_card(existing["id"], update_fields)
            else:
                card = model.make_card(fields, source="theater_import")
                card = self._store.add_card(card, self._settings["max_cards"])
                self._store.upsert_theater_link(card["id"], story_id, summary.get("title") or "")
                if kept_card is not None:
                    note = (
                        f"角色卡「{kept_card.get('name') or kept_card['id']}」不是剧场导入生成的卡，"
                        "已保持原样不动，本次另建了一张新卡。"
                    )
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        self._register_theater_action()
        return Ok({
            "card_id": card["id"],
            "brief": model.brief_card(card),
            "reused": reused,
            "note": note,
        })

    @ui.action(
        id="export_card",
        label=tr("ui.export_card.label", default="导出角色卡 JSON"),
        refresh_context=False,
    )
    @plugin_entry(
        id="export_card",
        name=tr("entry.export_card.name", default="导出角色卡为 ST V2 JSON"),
        description=tr(
            "entry.export_card.description",
            default="仅供面板调用：把指定角色卡序列化为 SillyTavern chara_card_v2 JSON，落盘到插件导出目录并回传目录路径，供面板打开定位。",
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
            },
            "required": ["card_id"],
        },
    )
    async def export_card(self, card_id: str = "", **_):
        blocked = self._check_enabled()
        if blocked:
            return Err(SdkError(blocked))
        invalid = self._require_id(card_id, "card_id")
        if invalid:
            return Err(SdkError(invalid))
        try:
            card = self._store.get_card(card_id)
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        v2 = card_exporter.export_card_to_st_v2(card)
        file_name = _safe_export_filename(str(card.get("name") or ""), card_id)
        try:
            export_dir = self._export_dir()
            export_dir.mkdir(parents=True, exist_ok=True)
            file_path = export_dir / file_name
            file_path.write_text(json.dumps(v2, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            return Err(SdkError(f"写入导出文件失败：{type(exc).__name__}: {exc}"))
        return Ok({
            "brief": model.brief_card(card),
            "card_json": v2,
            "file_name": file_name,
            "file_path": str(file_path),
            "dir_path": str(export_dir),
        })

    @ui.action(
        id="remember_theater_summary",
        label=tr("ui.remember_theater_summary.label", default="保存剧场关系摘要"),
        refresh_context=True,
    )
    @plugin_entry(
        id="remember_theater_summary",
        name=tr("entry.remember_theater_summary.name", default="保存剧场关系摘要"),
        description=tr(
            "entry.remember_theater_summary.description",
            default=(
                "仅供面板调用：把一段剧场演绎后的公开关系摘要存回本插件私有档案；"
                "只写插件私有库，不进入宿主本体日常记忆。"
            ),
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "角色卡 id，留空取当前激活角色"},
                "summary": {"type": "string", "description": "关系摘要文本"},
            },
            "required": ["summary"],
        },
    )
    async def remember_theater_summary(self, card_id: str = "", summary: str = "", **_):
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        if not str(summary or "").strip():
            return Err(SdkError("摘要内容不能为空"))
        try:
            target = self._get_active_id(card_id)
            card = self._store.get_card(target)
            existing = str((card.get("session") or {}).get("summary") or "").strip()
            new = model.sanitize_text(summary, model.MAX_DESCRIPTION)
            # 幂等：同一段文本（可含多行）已经作为独立一段存在时不再追加，避免面板双击 / 重复调用堆出重复段。
            # 按行边界做整块比对：按单行 split 比对时，多行摘要永远匹配不上、每次都被当成新内容。
            if not new:
                merged = existing
            elif not existing:
                merged = new
            elif f"\n{new}\n" in f"\n{existing}\n":
                merged = existing
            else:
                merged = f"{existing}\n{new}"
            # 追加场景下新内容在尾部；超限时保留尾部（新摘要），截断头部旧摘要，
            # 避免旧摘要占满上限后新内容被静默丢弃。
            if len(merged) > model.MAX_DESCRIPTION:
                merged = merged[-model.MAX_DESCRIPTION:]
            merged = model.sanitize_text(merged, model.MAX_DESCRIPTION)
            sess = self._store.set_summary(target, merged)
            await self._persist()
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return Ok({"saved": True, "session": sess})

    # ── UI 面板 ───────────────────────────────────────────────────────────

    @ui.context(id="main")
    async def dashboard_context(self):
        return {
            "config": dict(self._settings),
            "active_card_id": self._store.active_card_id(),
            "cards": [model.brief_card(c) for c in self._store.list_cards()],
            "active": self._store.active_card(),
            "snippets": self._store.list_snippets(),
            "theater_links": self._store.iter_theater_links(),
            "theater_url": self._theater_page_url(),
            "status": {"ready": self._ready, "enabled": self._settings.get("enabled", True)},
        }

    @ui.action(
        id="save_card",
        label=tr("ui.save_card.label", default="保存角色卡"),
        tone="primary",
        refresh_context=True,
    )
    @plugin_entry(
        id="save_card",
        name=tr("entry.save_card.name", default="保存角色卡（面板）"),
        description=tr(
            "entry.save_card.description",
            default="仅供面板调用：保存角色卡表单。card 带 card_id 时更新该卡，否则新建并自动设为当前角色。",
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {"card": {"type": "object", "description": "角色卡表单字段"}},
            "required": ["card"],
        },
    )
    async def save_card(self, card: dict[str, Any] | None = None, **_):
        """面板保存：带 card_id 更新；不带则新建并自动设为当前角色。"""
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        if not isinstance(card, dict):
            return Err(SdkError("card 必须是对象"))
        try:
            card_id = str(card.get("card_id") or card.get("id") or "").strip()
            if card_id:
                payload = {k: v for k, v in card.items() if k not in ("card_id", "id")}
                result = await self.update_card(card_id=card_id, **payload)
            else:
                created = await self._create_card(card)
                self._store.activate(created["id"])
                await self._persist()
                self._register_theater_action()
                result = Ok({"card": created, "brief": model.brief_card(created)})
        except StoreError as exc:
            return Err(SdkError(str(exc)))
        return result

    @ui.action(
        id="import_card",
        label=tr("ui.import_card.label", default="导入酒馆卡"),
        refresh_context=True,
    )
    @plugin_entry(
        id="import_card",
        name=tr("entry.import_card.name", default="导入酒馆卡（面板）"),
        description=tr(
            "entry.import_card.description",
            default="仅供面板调用：导入 SillyTavern 角色卡（JSON 文本或文件绝对路径），成功后自动设为当前角色。",
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "card_json": {"type": "string", "description": "角色卡 JSON 文本"},
                "file_path": {"type": "string", "description": "角色卡文件绝对路径"},
            },
        },
    )
    async def import_card(self, card_json: str = "", file_path: str = "", **_):
        """面板导入：成功后自动把导入的卡设为当前角色。"""
        blocked = self._check_writable()
        if blocked:
            return Err(SdkError(blocked))
        try:
            result = await self._import_card(card_json, file_path)
            self._store.activate(result["card"]["id"])
            await self._persist()
            self._register_theater_action()
        except (StoreError, card_importer.CardImportError, ValueError, TypeError) as exc:
            return Err(SdkError(str(exc)))
        return Ok(result)

    @ui.action(
        id="save_settings",
        label=tr("ui.save_settings.label", default="保存设置"),
        tone="primary",
        refresh_context=True,
    )
    @plugin_entry(
        id="save_settings",
        name=tr("entry.save_settings.name", default="保存设置（面板）"),
        description=tr(
            "entry.save_settings.description",
            default="仅供面板调用：写回插件设置；越界或类型非法的项忽略，不写回。",
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {"config": {"type": "object", "description": "设置键值"}},
            "required": ["config"],
        },
    )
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
                self.logger.warning("设置 %s 类型不合法，忽略该值", key)
                continue
            if key in _SETTING_RANGES:
                low, high = _SETTING_RANGES[key]
                if not low <= value <= high:
                    self.logger.warning("设置 %s 超出范围 %d~%d，忽略该值", key, low, high)
                    continue
            updates[key] = value
        if updates:
            try:
                await self.config.update({"settings": updates}, timeout=5.0)
            except Exception as exc:  # noqa: BLE001
                return Err(SdkError(f"写回设置失败: {exc}"))
            self._settings.update(updates)
        return Ok({"config": dict(self._settings)})

    # ── UI action 薄包装：复用 AI 入口逻辑，供面板按钮调用 ─────────────────────

    @ui.action(
        id="activate_card_ui",
        label=tr("ui.activate_card.label", default="设为当前"),
        refresh_context=True,
    )
    @plugin_entry(
        id="activate_card_ui",
        name=tr("entry.activate_card_ui.name", default="设为当前角色（面板）"),
        description=tr("entry.activate_card_ui.description", default="仅供面板调用：把指定角色卡设为当前角色。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {"card_id": {"type": "string", "description": "目标角色卡 id"}},
            "required": ["card_id"],
        },
    )
    async def activate_card_ui(self, card_id: str = "", **_):
        return await self.activate_card(card_id=card_id)

    @ui.action(
        id="delete_card_ui",
        label=tr("ui.delete_card.label", default="删除卡片"),
        tone="danger",
        refresh_context=True,
    )
    @plugin_entry(
        id="delete_card_ui",
        name=tr("entry.delete_card_ui.name", default="删除角色卡（面板）"),
        description=tr(
            "entry.delete_card_ui.description",
            default="仅供面板调用：删除指定角色卡及其会话档案，挂在该卡上的话术降级为全局话术。面板侧已做确认。",
        ),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "card_id": {"type": "string", "description": "目标角色卡 id"},
                "confirmed": {"type": "boolean", "description": "确认删除；开启破坏性确认时必须为 true（面板会显式传入）"},
            },
            "required": ["card_id"],
        },
    )
    async def delete_card_ui(self, card_id: str = "", confirmed: bool = False, **_):
        # 默认 False：薄包装与 delete_card 共用同一道破坏性确认闸口，插件间 / 直接调用不传 confirmed 不会绕过确认。
        return await self.delete_card(card_id=card_id, confirmed=confirmed)

    @ui.action(
        id="add_note_ui",
        label=tr("ui.add_note.label", default="加入备注"),
        refresh_context=True,
    )
    @plugin_entry(
        id="add_note_ui",
        name=tr("entry.add_note_ui.name", default="加入档案备注（面板）"),
        description=tr("entry.add_note_ui.description", default="仅供面板调用：往指定角色的会话档案追加一条备注。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "备注内容"},
                "tag": {"type": "string", "description": "可选标签"},
                "pinned": {"type": "boolean", "description": "是否长期保留"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["text"],
        },
    )
    async def add_note_ui(self, text: str = "", tag: str = "",
                          pinned: bool = False, card_id: str = "", **_):
        return await self.add_session_note(
            text=text, tag=tag, pinned=pinned, card_id=card_id)

    @ui.action(
        id="delete_note_ui",
        label=tr("ui.delete_note.label", default="删除备注"),
        tone="danger",
        refresh_context=True,
    )
    @plugin_entry(
        id="delete_note_ui",
        name=tr("entry.delete_note_ui.name", default="删除档案备注（面板）"),
        description=tr("entry.delete_note_ui.description", default="仅供面板调用：删除指定角色的一条档案备注。面板侧已做确认。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "note_id": {"type": "string", "description": "备注 id"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
                "confirmed": {"type": "boolean", "description": "确认删除；开启破坏性确认时必须为 true（面板会显式传入）"},
            },
            "required": ["note_id"],
        },
    )
    async def delete_note_ui(self, note_id: str = "", card_id: str = "",
                             confirmed: bool = False, **_):
        return await self.delete_session_note(
            note_id=note_id, card_id=card_id, confirmed=confirmed)

    @ui.action(
        id="set_affection_ui",
        label=tr("ui.set_affection.label", default="更新好感度"),
        refresh_context=True,
    )
    @plugin_entry(
        id="set_affection_ui",
        name=tr("entry.set_affection_ui.name", default="更新好感度（面板）"),
        description=tr("entry.set_affection_ui.description", default="仅供面板调用：设置指定角色的好感度（-100~100）。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "value": {"type": "integer", "description": "好感度 -100~100"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["value"],
        },
    )
    async def set_affection_ui(self, value: int = 0, card_id: str = "", **_):
        return await self.set_affection(value=value, card_id=card_id)

    @ui.action(
        id="set_summary_ui",
        label=tr("ui.set_summary.label", default="保存摘要"),
        refresh_context=True,
    )
    @plugin_entry(
        id="set_summary_ui",
        name=tr("entry.set_summary_ui.name", default="保存档案摘要（面板）"),
        description=tr("entry.set_summary_ui.description", default="仅供面板调用：覆盖写入指定角色的档案摘要。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "summary": {"type": "string", "description": "摘要正文"},
                "card_id": {"type": "string", "description": "目标角色卡 id，留空取当前角色"},
            },
            "required": ["summary"],
        },
    )
    async def set_summary_ui(self, summary: str = "", card_id: str = "", **_):
        return await self.set_session_summary(summary=summary, card_id=card_id)

    @ui.action(
        id="save_snippet_ui",
        label=tr("ui.save_snippet.label", default="保存话术"),
        refresh_context=True,
    )
    @plugin_entry(
        id="save_snippet_ui",
        name=tr("entry.save_snippet_ui.name", default="保存话术（面板）"),
        description=tr("entry.save_snippet_ui.description", default="仅供面板调用：新建一条快捷话术，可绑定角色卡或作为全局话术。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "label": {"type": "string", "description": "话术标签"},
                "snippet": {"type": "string", "description": "话术正文"},
                "card_id": {"type": "string", "description": "绑定的角色卡 id，留空为全局话术"},
            },
            "required": ["label", "snippet"],
        },
    )
    async def save_snippet_ui(self, label: str = "", snippet: str = "",
                               card_id: str = "", **_):
        return await self.create_snippet(label=label, snippet=snippet, card_id=card_id)

    @ui.action(
        id="delete_snippet_ui",
        label=tr("ui.delete_snippet.label", default="删除话术"),
        tone="danger",
        refresh_context=True,
    )
    @plugin_entry(
        id="delete_snippet_ui",
        name=tr("entry.delete_snippet_ui.name", default="删除话术（面板）"),
        description=tr("entry.delete_snippet_ui.description", default="仅供面板调用：删除一条快捷话术。面板侧已做确认。"),
        kind="action",
        input_schema={
            "type": "object",
            "properties": {
                "snippet_id": {"type": "string", "description": "话术 id"},
                "confirmed": {"type": "boolean", "description": "确认删除；开启破坏性确认时必须为 true（面板会显式传入）"},
            },
            "required": ["snippet_id"],
        },
    )
    async def delete_snippet_ui(self, snippet_id: str = "", confirmed: bool = False, **_):
        return await self.delete_snippet(snippet_id=snippet_id, confirmed=confirmed)
