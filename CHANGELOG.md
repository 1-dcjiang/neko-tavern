# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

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
