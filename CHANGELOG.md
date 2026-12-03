# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [0.1.1] - 2026-12-03

### Fixed

- 世界书读取改用 `context.getWorldInfoNames()`，不再读取不存在的 `worldInfo` 字段；条目名称回落兼容 `comment` / `key`（数组 join）。
- 快捷回复改为在输入框光标处插入，不再覆盖已有草稿；删除不存在的 `sendChatMessage` 兜底与臆测选择器。
- 面板重绘前捕获、重绘后还原表单草稿；Esc 仅在抽屉打开时响应。
- 切换语言后重建整个面板，刷新标题、标签、设置区全部文案；下拉项显示本地化语言名称。
- 角色列表文案改为「角色库」，移除不存在的 `avatar_url` 回退字段。
- 说明段落与空态文案分离：空态提示只进入空列表分支。
- 聊天统计单独计数 `is_system` 系统消息；新增订阅 `MESSAGE_DELETED` / `MESSAGE_EDITED` / `MESSAGE_SWIPED` 刷新统计。
- 关闭态抽屉加 `inert` 与 `visibility:hidden`，补 `tabpanel` 角色与 `aria-controls`。
- 快捷回复删除接入删除前确认；置顶按钮 `aria-label` 按状态动态设置。
- 持久化加载按 id 去重，避免脏数据重复 id 导致误删多条。
- 记忆 500 条、快捷回复 200 条上限，超限拒绝新增。

### Changed

- Token 本地估算改为 CJK 字符计 1、其余字符 / 4，降低中文低估偏差。
- 导出 JSON 同时包含记忆与快捷回复。
- `release.yml`：tag 触发时校验与 `VERSION.txt` 一致；sha256 校验文件只写文件名。
- 冒烟测试覆盖 `loadState` 归一去重、事件订阅与内置字典 / 外置 JSON 双向键一致性。

## [0.1.0] - 2026-12-03

### Added

- ST 扩展清单 `manifest.json`，声明原生 JS / CSS 入口。
- 右侧浮动按钮与可开合抽屉面板，支持 Escape 关闭。
- 记忆面板：添加、关键词过滤、固定 / 取消固定、单条删除、清空全部、JSON 导出。
- 角色 / 世界书面板：防御式读取角色与世界书条目，展示数量与前 20 个名称。
- 聊天辅助面板：快捷回复添加 / 删除 / 填回输入框，对话消息统计与粗略 Token 估算。
- 设置项：紧凑模式、调试日志、破坏性操作确认、面板宽度、语言自动 / 手动。
- 本地持久化到 `extensionSettings.SillyTavernToolbox`。
- 内置 zh-CN / en 国际化字典，外置 `i18n/` JSON 参照文件。
- `VERSION.txt` 版本单一事实源，契约测试强制 manifest / package 版本一致。
- 持久化数据加载时做归一化与有效性过滤：设置类型/范围校验、记忆与快捷回复字段清洗、非法条目丢弃。
- 订阅 `MESSAGE_SENT` / `CHAT_CHANGED` / `WORLDINFO_UPDATED` 事件刷新面板与统计。
- 静态契约测试 `tests/contract.mjs` 与 VM 沙箱冒烟测试 `tests/smoke.mjs`，覆盖归一化、排序、设置钳制等纯逻辑。
- GitHub Actions：`verify.yml` 跑语法检查、契约与冒烟；`release.yml` 打 tag 后打包版本化 ZIP + sha256 并创建 Release。
- 使用指南、设计说明、示例配置、自检对照、未完成事项清单与 AGPL-3.0 许可证。
