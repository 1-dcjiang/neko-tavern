# 设计说明

## 目标

`neko_tavern`（酒馆伙伴）是 N.E.K.O 原生 Python 插件，定位为「neko 版酒馆」第一版：角色卡 + 会话档案管理。插件只负责角色卡 / 世界书条目 / 话术片段的持久化、档案维护与当前角色人设装配；**对话仍走 N.E.K.O 宿主模型通道**，不另起模型后端、不独立聊天、不改写宿主本体人格。

## 技术栈与分层

纯 Python 标准库，零运行时第三方依赖。代码分四层：

| 层 | 文件 | 职责 | 是否依赖 SDK |
|---|---|---|---|
| 领域模型 | `tavern_model.py` | 字段定界、标签白名单、构造 / 更新卡片、人设装配、搜索 | 否，可单测 |
| 仓库层 | `tavern_store.py` | 在普通 dict 上做 CRUD、上限钳制、解绑；业务错误抛 `StoreError` | 否 |
| 导入器 | `card_importer.py` | ST V1/V2/V3 JSON 与 PNG tEXt 解析、字段映射、不兼容字段记录 | 否 |
| 插件入口 | `__init__.py` | 生命周期、配置加载 / 持久化、`@plugin_entry`、`@ui.context` / `@ui.action`；把仓库结果翻译成 `Ok/Err` | 是 |

分层原则：纯逻辑层不 import SDK，便于在无宿主环境下用假 SDK 单测；插件层只做参数校验、SDK 交互与结果包装。

## 状态模型

持久化状态存在插件私有 `store` 的单一 `state` 键：

```text
{
  "active_card_id": "<card_id> | null",
  "cards": [
    {
      "id", "name", "description", "personality", "scenario",
      "first_mes", "mes_example", "system_prompt", "post_history_instructions",
      "greetings": [...], "worldbook": [
        { "id", "keys": [...], "content", "comment", "constant", "order" }
      ],
      "tags": [...], "creator", "character_version", "source",
      "session": { "affection", "summary", "notes": [
        { "id", "text", "tag", "pinned", "created_at" }
      ], "updated_at" },
      "created_at", "updated_at"
    }
  ],
  "snippets": [
    { "id", "label", "snippet", "card_id": "<card_id> | null", "created_at" }
  ]
}
```

- 启动时 `store.get("state")` 读取；损坏 / 缺失字段由 `TavernStore._repair` 归一到空库形态，不抛异常。
- 任何写操作后 `store.set("state", self._store.dump())` 持久化。
- 设置独立存于宿主 `config` 的 `settings` 段；`config.dump` 读取合并默认值，`config.update` 写回。

## 配置项与钳制

| 设置键 | 默认 | 范围 / 说明 |
|---|---|---|
| `enabled` | `true` | 关闭后所有入口与面板动作拒绝执行 |
| `confirm_destructive` | `true` | 删除卡片 / 备注 / 话术需 `confirmed=true` |
| `include_worldbook_in_persona` | `true` | 人设装配是否纳入常驻世界书条目 |
| `include_example_in_persona` | `false` | 人设装配是否纳入示例对话（默认关闭，避免挤占上下文） |
| `max_cards` | `200` | 1~1000 |
| `max_notes_per_card` | `500` | 1~5000 |
| `max_snippets` | `300` | 1~5000 |

布尔值接受 `1/true/yes/on/是/开启`；数值转换失败或越界时保留默认值并告警。

## 人设装配

`assemble_persona(card, include_worldbook, include_example)` 按 ST 提示词顺序拼接 `persona_text`：

1. 描述（description）
2. 性格（personality）
3. 场景（scenario）
4. 常驻世界书条目（`constant=true`，按 `order` 排序）——受 `include_worldbook` 控制
5. 示例对话（mes_example）——受 `include_example` 控制

返回 `{name, system_prompt, persona_text, worldbook_entries, greeting}`；`greeting` 取开场白，无则回退首条备选开场白。无激活角色时返回空人设，不编造设定。

## 文本与标签约定

- `sanitize_text`：去掉非法控制字符（替换为空格，避免相邻词粘连），按行折叠空白并 trim，按字段上限截断；正文保留换行，标签 / 标签类字段折叠为单行。
- 标签白名单：中文 / 字母 / 数字 / 下划线 / 短横线，去重保序，上限 12 个；非法标签丢弃。
- 好感度钳制在 -100 ~ 100。
- 各字段长度 / 条目数量上限见 `tavern_model.py` 顶部常量。

## 酒馆卡组导入映射

| ST 字段 | 本插件字段 | 备注 |
|---|---|---|
| `name` | `name` | |
| `description` | `description` | |
| `personality` | `personality` | |
| `scenario` | `scenario` | |
| `first_mes` | `first_mes` | |
| `mes_example` | `mes_example` | |
| `system_prompt` | `system_prompt` | |
| `post_history_instructions` | `post_history_instructions` | |
| `alternate_greetings` | `greetings` | |
| `tags` | `tags` | |
| `creator` | `creator` | |
| `character_version` | `character_version` | |
| `character_book.entries` | `worldbook` | 支持 dict / list；`keys/key`、`content`、`comment`、`constant/constant_for`、`order/insertion_order` |

- V1 为扁平字段；V2/V3 字段位于 `data` 段。
- PNG 读取 `chara` tEXt chunk（兼容 `chara_char`）：先 base64 解码，失败再按原始 JSON 解析。
- 不兼容字段（V3 别名、资产、分组开场白等）跳过，记入 `meta.skipped_fields`；解析失败抛 `CardImportError`。

## 入口与面板

- **AI 入口**（`@plugin_entry`）：`list_cards`、`get_card`、`create_card`、`update_card`、`delete_card`、`activate_card`、`import_st_card`、`export_cards`、`get_active_persona`、`add_session_note`、`list_session_notes`、`delete_session_note`、`set_affection`、`list_snippets`、`create_snippet`、`delete_snippet`。
- **面板上下文**（`@ui.context(id="dashboard")`）：返回当前设置、激活角色、卡片简表、话术列表与状态。
- **面板动作**（`@ui.action`）：`save_card`、`import_card`、`save_settings`，以及复用 AI 入口逻辑的薄包装（激活 / 删除卡片、加 / 删备注、更新好感度、保存 / 删除话术）。
- 面板为 hosted-tsx，四标签页：角色卡 / 会话档案 / 话术 / 设置。

## 国际化

- 默认 `zh-CN`，`en` 对照；字典位于 `i18n/`，运行时通过 SDK `i18n.t(key, default=...)` 取值，缺失时回退默认文案。
- 双语键集合一致性目前靠人工对照，后续在 CI 增加自动校验。

## 测试

- `tests/conftest.py`：注入假 `plugin.sdk.plugin`（`Ok/Err`、`store`、`config`、`ui`、`logger`、`i18n`），并把 `neko_tavern/` 目录注册为固定包名。
- `test_model.py`：定界、标签白名单、人设装配、搜索。
- `test_store.py`：dict CRUD、档案、话术、上限、解绑。
- `test_importer.py`：V1/V2/V3 JSON、PNG tEXt 内嵌卡、错误分支。
- `test_smoke.py`：生命周期、入口链路、面板动作、设置、破坏性确认、面板上下文。
- 本地校验：`python -m pytest -q`、`python -m ruff check .`。

## 边界与后续

- 世界书条目当前仅常驻条目入人设；按触发词 / 关键词条件触发留待后续版本。
- 档案 `summary` 字段已预留并随档案保存，自动摘要整理与条目编辑留待 v0.2.0。
- 真机宿主加载、面板交互与 `.neko-plugin` 产物安装尚未在本机验证，见仓库根 `UNVERIFIED.md`。
