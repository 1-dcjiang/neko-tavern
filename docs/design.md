# 设计说明

## 目标

Toolbox 是一个原生 JavaScript + CSS 的 SillyTavern 多标签侧边扩展。第一版目标是打通稳定的面板骨架、本地持久化、设置项与可测试的纯逻辑层；业务模块在骨架内逐步填充，不引入 npm 框架或打包流程。

## 技术栈

- `manifest.json`：ST 扩展清单，声明入口脚本、样式、加载顺序、作者与版本。
- `index.js`：经典脚本（非 ES Module），直接由 ST 宿主加载。
- `style.css`：抽屉、标签、卡片、统计块、响应式与明暗主题样式。
- 无运行时第三方依赖；测试仅使用 Node 内置模块。

## 状态模型

所有持久化状态挂在 `extensionSettings.SillyTavernToolbox` 下：

```text
{
  settings: { compactMode, debugMode, panelWidth, confirmDestructive, language },
  memories:  [{ id, text, tag, source, createdAt, updatedAt, pinned }],
  quickReplies: [{ id, label, snippet, createdAt }]
}
```

- 启动时 `loadState()` 读取宿主设置，缺失字段由默认值补齐；持久化条目会经过归一化、有效性过滤与重复 id 去重。
- 任何变更后调用 `persist()` 写回扩展设置，并在可用时触发 `saveSettingsDebounced()`。
- 纯函数（`mergeSettings`、`sanitizeText`、`createMemoryEntry`、`filterEntries`、`countChatStats`、`estimateTokens`、`normalizeSettings`、`normalizeMemoryEntry`、`normalizeQuickReply`、`clampPanelWidth`、`sortPinnedFirst`）与启动路径（`loadState`、`registerEvents`）挂在 `_internals` 下，便于在 Node 沙箱中直接测试。

## 上下文适配

ST 不同版本暴露的上下文字段可能不同，读取统一走防御式探测：

- 角色库：`context.characters`（数组或对象），展示已加载角色名称；当前角色可通过 `context.characterId` 对应。
- 世界书：优先 `context.getWorldInfoNames()` 返回名称数组；旧形态下回退读取 `context.worldInfo.entries` / `context.worldInfo`。
- 消息：`context.chat` 或 `context.messages`。
- 发送：仅定位输入框 `#send_textarea`，在光标处插入片段并派发 `input` / `change` 事件；不存在宿主发送接口兜底。
- 事件：订阅 `MESSAGE_RECEIVED` / `MESSAGE_SENT` / `MESSAGE_DELETED` / `MESSAGE_EDITED` / `MESSAGE_SWIPED` 刷新聊天统计，`CHAT_CHANGED` 刷新当前面板，`WORLDINFO_UPDATED` 刷新世界书面板；订阅全部做存在性判断。

取不到上下文时面板显示占位内容，不抛异常。

## 安全与渲染约定

- 所有外部文本通过 `textContent` 写入；代码中不使用 `innerHTML`。
- 记忆文本、标签、回复片段在入库前经过空白折叠、trim 与长度截断。
- 破坏性操作受 `confirmDestructive` 设置控制。

## 国际化

- 运行时内置 `zh-CN` / `en` 字典；`language=auto` 时按 `navigator.language` 判断中文。
- `i18n/` 目录下的 JSON 与内置字典保持键一致，作为后续外置加载或翻译贡献的参照。
- 冒烟测试校验内置字典与外置 JSON 双向键集合一致，且所有文案非空。

## 测试与 CI

- `tests/contract.mjs`：静态契约校验。
- `tests/smoke.mjs`：VM 沙箱加载脚本，覆盖纯逻辑与面板开合接口。
- `.github/workflows/verify.yml`：在 Node 22 上执行语法检查、静态校验与冒烟测试。
- `.github/workflows/release.yml`：打 `v*` tag 后运行测试、校验 tag 与 `VERSION.txt` 一致、打包版本化 ZIP 与 sha256 校验和并创建 Release；校验文件只写文件名，便于在下载目录直接 `sha256sum -c`。

## 扩展方向

1. 记忆：条目编辑、导入 / 导出格式扩展、与角色卡或对话段落关联。
2. 角色 / 世界书：条目检索、批量整理、跳转宿主对应编辑入口。
3. 聊天辅助：变量与占位符、常用话术库、对话导出。
4. 适配器层：把宿主上下文访问集中到独立模块，降低 ST 版本升级带来的改动面。
