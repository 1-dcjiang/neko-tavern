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

### 说明

- 本仓库早期曾按 SillyTavern 浏览器扩展形态发布过 v0.1.0 / v0.1.1（旧 JS/CSS 产物）；本次起以 N.E.K.O 插件契约为准，旧 ST 扩展代码已移除。
- 本插件首个对外版本取 **0.2.0**，以避开远端已占用的旧 ST v0.1.0 / v0.1.1 标签；与早期 ST 扩展无版本继承关系。
