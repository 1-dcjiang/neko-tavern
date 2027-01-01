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
| 导出器 | `card_exporter.py` | 内部卡 → SillyTavern `chara_card_v2` JSON 序列化；世界书列表转 V2 `character_book.entries`；未知内部字段不进入导出体 | 否，可单测 |
| 剧场转换层 | `theater_pack.py` | ST 卡 → Numeric v2.2 剧本包纯逻辑装配；剧场剧本摘要抽取（反向读取）；剧场剧本 → 内部卡字段映射（反导入） | 否，可单测 |
| 剧场客户端 | `theater_client.py` | 对宿主 `theater-numeric` 既有 HTTP 接口的薄封装；urllib 同步实现，CSRF token 缓存 | 否 |
| 插件入口 | `__init__.py` | 生命周期、配置加载 / 持久化、`@plugin_entry`、`@llm_tool`、`@ui.context` / `@ui.action`；把仓库结果翻译成 `Ok/Err` | 是 |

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
- `theater_links`：记录 `card_id ↔ {story_id, title, updated_at}` 的送入映射；删除角色卡时同步清理对应映射。

## 配置项与钳制

| 设置键 | 默认 | 范围 / 说明 |
|---|---|---|
| `enabled` | `true` | 关闭后所有入口与面板动作拒绝执行 |
| `confirm_destructive` | `true` | 删除卡片 / 备注 / 话术、重新送入剧场（清既有剧本游玩记录）需 `confirmed=true` |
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

## 小剧场补齐层

定位与边界：

- 复用宿主原生 `theater-numeric` 独立会话引擎完成角色扮演演绎与记忆隔离；插件侧承担 ST 卡 → v2.2 剧本导入、卡组 / 世界书 / 话术 / 好感档案管理、反向读取剧场已有剧本角色。
- **零改动底线**：不改宿主后端与剧场前端页面；插件只调用剧场既有 HTTP 接口，不依赖主程序补丁。演绎全文与隐藏数值由剧场后端归档，插件不把人设 push 进本体上下文、不写本体记忆。

模块：

- `theater_pack.py`：`build_numeric_package(card, snippets)` 纯装配；`summarize_story(story)` 抽取面板展示身份（反向读取用）。
- `theater_client.py`：标准库 urllib，空 `ProxyHandler({})` 绕系统代理；同步方法由入口 `asyncio.to_thread` 调入；CSRF token 从 `/api/config/page_config` 取并缓存，写请求带 `X-CSRF-Token` 与同源 `Origin` / `Referer`。

ST 卡 → v2.2 包映射：

| ST 字段 | v2.2 包字段 |
|---|---|
| `id` | `meta.story_id`（派生 `tv_<id>`） |
| `name` | `meta.title`、`intro.catgirl_identity` 前缀、起始幕 `chapter` |
| `creator` | `meta.author` |
| `scenario` + 常驻世界书条目 + 话术片段 | `intro.background`（字节预算内公平分配，场景最多占一半） |
| `description` + `personality` | `intro.catgirl_identity` 主体、`catgirl_binding.role_overlay` |
| `first_mes` / `greetings[0]` | 起始幕 `story_beat.summary` |
| 固定数值 | `metric_schema.affection`（0..100，隐藏） |

兜底结构：单个起始幕 + 双宽松结局（亲近 / 距离，按好感度 70 阈值分流）。

契约截断：后端 Actor 单字段上限 384 token；计数在 tiktoken 可用时按 BPE，不可用时按 UTF-8 字节加权启发式，且 BPE token 数不超过输入字节数。转换层按 UTF-8 字节预算 320 设限并在完整字符边界截断；背景按「场景最多占一半 → 其余素材均分剩余预算，短块余额自动流向后续块」分配，避免场景把世界书 / 话术全部挤出。

剧场入口（仅面板动作，不挂 `@llm_tool`）：

- `send_to_theater`：按 `card_id` 取卡（留空取当前激活角色）→ 转包 → import → upsert 映射 → 持久化；面板小剧场页提供角色卡下拉选择目标。
- `theater_stories`：合并 installed + memory 剧本摘要，反向读取既有剧本与角色身份（只读）；可选 `character_id` 按指定已安装角色投影，并透出宿主回传的 `current_character`。
- `theater_cast_options`：只读登台开关、当前登台角色与可登台名单；旧宿主 404 时回 `supported: false`。
- `theater_set_cast`：写登台开关与所选角色（`POST /cast/options`，带 CSRF）；开启必须带已安装角色，关闭按宿主语义清空 id，写前走 `_check_writable` 闸口。这是插件唯一改动的宿主剧场设置。
- `remember_theater_summary`：把演绎后的公开关系摘要存回插件私有档案，不进本体日常记忆。
- `import_theater_story`：按 `story_id` 定位既有剧本 → `summarize_story` → `story_to_card_fields` 映射；`theater_links` 反查命中则覆盖更新映射字段，未命中建新卡并写映射；幂等，重复导入不产生重复卡。
- `export_card`：按 `card_id` 取卡 → `card_exporter.export_card_to_st_v2` 序列化为 `chara_card_v2` JSON，落盘到插件数据目录 `exports/` 并回传目录路径（`dir_path` / `file_name` / `file_path`）供面板经 open-path 桥接打开定位；不含会话档案与私有备注。

## 文本与标签约定

- `sanitize_text`：去掉非法控制字符（替换为空格，避免相邻词粘连），按行折叠空白并 trim，按字段上限截断；正文保留换行，标签 / 标签类字段折叠为单行。
- 标签白名单：任意语言的字母 / 数字（Unicode L* / N*，含中文、日文假名、韩文谚文、带变音符的拉丁字母）、下划线 / 短横线，匹配前做 NFC 归一；字符串与列表元素均按中英文逗号 / 分号 / 顿号切分，去重保序，上限 12 个；含空格 / 符号 / emoji 的非法标签丢弃。
- 存档修复：加载时除过滤非 dict 世界书条目外，还逐条归一 `order` / `keys` / `constant` 等内部字段；`theater_links` 只保留挂在现存卡片上、含 `story_id` 的对象值。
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

- **模型可主动调用的工具**（`@llm_tool`，同时叠 `@plugin_entry`）：`tavern_list_cards`（列卡）、`tavern_get_card`（读完整设定）、`tavern_active_persona`（装配当前角色人设）、`tavern_session_notes`（会话档案）、`tavern_list_snippets`（话术）。这些入口注册进宿主 `ToolRegistry`，模型在开场或角色扮演时按需从插件私有库取用；工具名带 `tavern_` 前缀避免与其他插件撞名。
- **仅 `@plugin_entry` 的入口**（面板 / 插件间调用，不暴露给模型主动写）：`create_card`、`update_card`、`delete_card`、`activate_card`、`import_st_card`、`export_cards`、`add_session_note`、`delete_session_note`、`set_affection`、`set_session_summary`、`create_snippet`、`delete_snippet`。
- **面板上下文**（`@ui.context(id="main")`）：返回当前设置、激活角色、卡片简表、话术列表与状态。
- **面板 surface id / context 约束（hosted-tsx 实测结论）**：`plugin.toml` 中 `[[plugin.ui.panel]]` 的 `id` 取宿主惯例值 `main`；动作分发按 `panel:<surface_id>` 校验。**`mode="hosted-tsx"` 时，清单 `id`、清单 `context` 与 `@ui.context(id=...)` 三者必须同名（本插件均为 `main`）**。本机实测：把 `context` 解耦成 `dashboard` 后，面板加载路由按 `panel:dashboard` 查找 surface 返回 404（`PLUGIN_UI_SURFACE_NOT_FOUND`），context 数据不下发、面板动作无法绑定，会话档案按钮点击无响应。`context` 与 `id` 不同名仅在 `mode="static"` 老式 iframe 面板上被宿主兼容；hosted-tsx 不要照搬。
- **面板动作**（`@ui.action`）：`save_card`、`import_card`、`save_settings`，复用 AI 入口逻辑的薄包装（激活 / 删除卡片、加 / 删备注、更新好感度、保存 / 删除话术），以及剧场补齐动作 `send_to_theater`、`theater_stories`、`remember_theater_summary`、`import_theater_story`，和单卡导出 `export_card`。
- 面板为 hosted-tsx，五标签页：角色卡 / 会话档案 / 话术 / 小剧场 / 设置。

## 记忆隔离

- 角色扮演产生的人设、档案备注、好感度、关系摘要、话术等全部存放在插件私有存储（`self._store` / 插件私有 `store.db`），按角色卡独立存档。
- 不读写宿主本体记忆：不调用本体记忆召回 / 写入接口，也不主动把角色人设推送进宿主上下文（`push_message` 注入），避免酒馆角色信息污染本体陪伴记忆。
- 模型需要角色设定时，通过上述 `@llm_tool` 入口从插件私有库按需取用；工具返回作为工具结果，不直接沉淀为本体持久记忆。

## 国际化

- 默认 `zh-CN`，`en` 对照；字典位于 `i18n/`，运行时通过 SDK `i18n.t(key, default=...)` 取值，缺失时回退默认文案。
- 双语键集合一致性、代码 `tr()` 引用键存在性、入口 i18n 键对齐均由 `scripts/check_consistency.py` 自动校验并进入 CI，不再靠人工对照。

## 测试

- `tests/conftest.py`：注入假 `plugin.sdk.plugin`（`Ok/Err`、`store`、`config`、`ui`、`logger`、`i18n`），并把 `neko_tavern/` 目录注册为固定包名。
- `test_model.py`：定界、标签白名单、人设装配、搜索。
- `test_store.py`：dict CRUD、档案、话术、上限、解绑。
- `test_importer.py`：V1/V2/V3 JSON、PNG tEXt 内嵌卡、错误分支。
- `test_theater_pack.py`：v2.2 契约结构、字段映射、身份名不冲突、话术并入背景、空卡兜底、超长素材字节预算截断、剧本摘要抽取。
- `test_smoke.py`：生命周期、入口链路、面板动作、设置、破坏性确认、面板上下文；并以 AST 校验只读 / 人设入口双挂 `@llm_tool`、工具名前缀唯一，写操作不暴露给模型。
- 本地校验：`python -m pytest -q`、`python -m ruff check .`。

## 边界与后续

- 世界书条目当前仅常驻条目入人设；按触发词 / 关键词条件触发留待后续版本。
- 剧场会话演绎（start → input → end）当前从原生剧场页面进入；是否在插件面板内代发玩家输入 / 结束会话，范围待后续定。
- 后端契约离线编译（满卡 / 空卡）与在线导入、反向读取已通过；插件进程内经面板动作触发的真实出站与真实模型回合，待真机面板内复验。
