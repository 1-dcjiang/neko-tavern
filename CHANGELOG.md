# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [0.2.0] - 2026-12-03

### Added

- 转型为 N.E.K.O 原生 Python 插件（`neko_tavern`）：`plugin.toml` 清单、`@plugin_entry` 入口、`@ui.context` 面板上下文与 `@ui.action` 面板动作。
- 角色卡模型：描述 / 性格 / 场景 / 开场白 / 示例对话 / 附加系统提示 / 标签 / 备选开场白 / 世界书条目；字段定界、标签白名单、长度与数量上限。
- 会话档案：按角色卡保存好感度（-100 ~ 100）、摘要、备注（标签 / 置顶）。
- 人设装配：描述 → 性格 → 场景 → 常驻世界书条目 →（可选）示例对话；返回人设文本、系统提示、世界书条目与开场白。
- 快捷话术：绑定角色卡或全局，可增删。
- SillyTavern 卡组导入：V1 扁平卡、V2/V3 `data` 包裹卡、PNG `chara` 内嵌卡；世界书 dict / list 条目兼容；不兼容字段进入 `meta.skipped_fields`。
- Hosted-TSX 面板：角色卡 / 会话档案 / 话术 / 设置四标签页。
- 配置项：总开关、破坏性操作确认、是否纳入常驻世界书 / 示例对话、卡片 / 备注 / 话术数量上限。
- 纯标准库持久化（`self.store` 单一 `state` 键），设置读 `self.config`、写回 `self.config.update`。
- 测试：模型纯逻辑、仓库 CRUD / 上限 / 解绑、卡组导入、插件层链路与面板动作；假 SDK 注入，无第三方运行时依赖。
- 内置 zh-CN / en 国际化字典；`ruff` 与 `pytest` 配置；GitHub Actions 校验工作流。

### Fixed / Changed（0.2.0 发版前复查）

- **面板保存覆盖问题**：原面板表单始终携带当前角色 id，导致存在激活卡时永远只能覆盖、无法再新建。现区分「新建（清空表单）」与「载入当前角色到表单 → 保存修改」两种模式；面板新建 / 导入成功后自动设为当前角色。
- **摘要入口缺失**：新增 `set_session_summary` 入口与 `set_summary_ui` 面板动作，面板会话档案页可编辑摘要。
- **持久化容错**：`TavernStore` 启动修复现在会丢弃非对象 / 无 id / 重复 id 的损坏条目，修正字段类型，清理指向不存在卡片的激活引用，并把失效绑定的话术降级为全局。
- **删卡时话术处理**：由「删除绑定话术」改为「降级为全局话术」，避免静默丢失用户内容。
- **ST 卡组导入**：base64 内嵌卡兼容带换行的编码；世界书中标记禁用（`enabled: false` / `disable: true`）的条目自动跳过并计入 `meta.worldbook_disabled`；单文件读取上限 20 MB；`card_json` 与 `file_path` 均缺失时给出明确错误。
- **入口参数校验**：`update_card` / `delete_card` / `delete_session_note` / `delete_snippet` 缺 id 时返回「必须指定…」而不是「不存在：」；`create_snippet` 绑定不存在的卡片时拒绝；备注 / 摘要 / 话术正文为空时拒绝。
- **设置写回**：`save_settings` 对越界 / 非法值忽略单项（与启动加载一致），无有效变更时不写配置；写回加 `timeout=5.0`。
- **i18n 接线与校验**：所有 `@plugin_entry` 名称 / 描述与 `@ui.action` 标签改为 `tr()` 引用；一致性脚本新增「代码引用键必须存在于每个语言文件」与「每个入口必须引用对应 i18n 键」两项检查，并修复了原 `flatten()` 从不收集键、导致键集合比对空转的缺陷。
- **面板**：话术列表显示归属（角色名 / 全局）并提供「保存为全局话术」开关；导入支持文件绝对路径；好感度改为 number 输入；删除按钮文案明确为「删除这张卡」。
- **CI**：Release 工作流仅在 tag 推送时创建 GitHub Release。

### 说明

- 本仓库早期曾按 SillyTavern 浏览器扩展形态发布过 v0.1.0 / v0.1.1（旧 JS/CSS 产物）；本次起以 N.E.K.O 插件契约为准，旧 ST 扩展代码已移除。
- 本插件首个对外版本取 **0.2.0**，以避开远端已占用的旧 ST v0.1.0 / v0.1.1 标签；与早期 ST 扩展无版本继承关系。
