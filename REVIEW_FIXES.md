# 深审问题修复对照表

> 本文件记录 v0.1.0 初始工程化过程中，自检发现的问题、处理结果与依据，供复核与回滚追溯。
> 历史存档不参与当前规则判定；当前事实以真实 SillyTavern 运行时与官方文档为准。

## 0. 基线与依据

| 项 | 内容 |
|---|---|
| 目标宿主 | SillyTavern 第三方扩展（原生 JavaScript + CSS，无构建步骤） |
| 事实基线 | 本机未运行 ST 实例；上下文字段按防御式探测，未做真实宿主端到端验证（见 `UNVERIFIED.md`） |
| 测试口径 | `node tests/contract.mjs`（静态契约）+ `node tests/smoke.mjs`（VM 沙箱纯逻辑） |
| 安全约定 | 外部文本一律 `textContent` 写入；禁用 `innerHTML` / `eval` / `document.write` |

## 1. 自检发现与处理

| 编号 | 自检结论 | 核实 | 处理 |
|---|---|---|---|
| F1 | 关闭按钮 `title` 误复用「删除」文案，语义错误 | ✅ 成立 | 新增 i18n 键 `close`，关闭按钮标题改为 `t('close')` |
| F2 | 旧 `style.css` 未覆盖重写后新增的表单、卡片、统计块、两列布局等组件类 | ✅ 成立 | 重写 `style.css`，补齐表单、列表卡片、统计、两列名单、危险操作按钮与响应式规则 |
| F3 | 持久化结构分散在脚本内，缺少可对照的示例配置 | ✅ 成立 | 新增 `config.example.json`，展示 settings / memories / quickReplies 结构 |
| F4 | 版本号散落在 manifest 与 package.json，缺少单一事实源 | ✅ 成立 | 新增 `VERSION.txt`；契约测试强制三处版本一致 |
| F5 | 仅有功能代码，缺少工程化配套文档与测试 | ✅ 成立 | 补 `docs/guide.md`、`docs/design.md`、`CHANGELOG.md`、`PLAN.md`、`UNVERIFIED.md`、契约与冒烟测试、CI 工作流 |
| F6 | 快捷回复插入顺序未兜底输入框选择器变体 | ⚠️ 复核后修正 | 初版曾臆测 `#chat-textarea` / `#chat-input` 与 `context.sendChatMessage`；A2245 复核确认两者在 ST 上下文不存在，已删除死代码，仅定位 `#send_textarea` 并在光标处插入 |
| F7 | 角色 / 世界书上下文不可用时可能抛错 | ✅ 成立 | 读取全部加可选链与数组 / 对象双形态兼容；取不到时渲染占位提示 |

## 2. 未采纳为缺陷的观察

- Token 计数使用字符数 / 4 粗略估算：已在文档与 `UNVERIFIED.md` 标注为参考值，不冒充真实分词器结果。
- 面板宽度范围 300–480 px：属于产品取舍，后续可在设置中放开。
- i18n 字典当前内嵌在 `index.js`，`i18n/*.json` 为外置参照；未来如需异步加载外置字典，再调整加载顺序与加载错误处理。

## 3. 验证记录

| 检查 | 结果 |
|---|---|
| `node --check index.js` | 通过 |
| `node tests/contract.mjs` | 通过（版本一致、manifest 字段、必需文件、安全写法、i18n 键一致、CSS 配平、IIFE 隔离） |
| `node tests/smoke.mjs` | 32 项断言通过 |
| CI `verify.yml` | GitHub Actions 运行成功 |
| 真实宿主端到端 | ❌ 未执行，见 `UNVERIFIED.md` U-01 / U-02 |

## 4. 五轮循环深审补充（F8–F15）

| 编号 | 自检结论 | 核实 | 处理 |
|---|---|---|---|
| F8 | 持久化的旧数据未做字段归一，缺字段/脏类型可能渲染异常 | ✅ 成立 | 加载时经 `normalizeMemoryEntry` / `normalizeQuickReply` 清洗并丢弃非法条目；设置经 `normalizeSettings` 做布尔/范围/语言白名单归一 |
| F9 | 面板宽度可被持久化值带到范围外，语言值未校验 | ✅ 成立 | `clampPanelWidth` 钳制到 300–480 并按 10 步进；非法语言回退 `auto` |
| F10 | 语言设置无 UI 入口，只能改存储 | ✅ 成立 | 底部新增语言下拉（自动 / 简体中文 / English），切换后重建整个面板以刷新全部文案 |
| F11 | 脚本顶层词名可能与其他扩展全局词冲突 | ✅ 成立 | 整包包裹 IIFE，仅通过 `window.ToolboxExtension` 暴露接口 |
| F12 | 消息到达后整表重绘会打断正在输入的表单 | ✅ 成立 | 消息事件只刷新统计块；面板重绘前捕获、重绘后还原表单草稿；Esc 仅在面板打开时响应 |
| F13 | 固定记忆未优先排序；排序逻辑内嵌渲染函数不可测 | ✅ 成立 | 抽出纯函数 `sortPinnedFirst`，固定条目置顶并纳入冒烟测试 |
| F14 | 发布包名不含版本，缺 sha256 之外的版本溯源 | ✅ 成立 | `release.yml` 从 `VERSION.txt` 读版本，产出版本化 ZIP 与 `.sha256` |
| F15 | 契约测试未覆盖 manifest 数组字段、IIFE 闭合、i18n 键与内置字典一致性 | ✅ 成立 | 补充静态断言；冒烟测试双向比对内置字典与外置 JSON 键集合并校验文案非空 |

## 5. A2245 外部深审问题处置（v0.1.1）

> 来源：外部评审报告 `sillytavern-toolbox_v0.1.0_深审报告-A2245.pdf`，评分 5.5/10。上游字段已对照 `SillyTavern/public/scripts/st-context.js` 复核。

| 报告编号 | 问题 | 处置 |
|---|---|---|
| S1 | 世界书读取 `context.worldInfo` 不存在，列表恒空 | ✅ 修复：优先 `context.getWorldInfoNames()` 取名称数组；旧形态回退；名称回落用 `\|\|`，`key` 为数组时 join |
| M1 | 快捷回复覆盖输入框草稿；`sendChatMessage` 为死代码；臆测选择器 | ✅ 修复：在光标处插入片段并补空格；删除死代码与臆测选择器；保留插入后调试日志 |
| M2 | 面板重绘丢失未保存草稿；Esc 不判断开合状态 | ✅ 修复：重绘前捕获、重绘后还原表单草稿；Esc 仅在抽屉打开时关闭 |
| M3 | 切换语言后界面半中半英；下拉显示原始语言码 | ✅ 修复：语言切换后重建整个面板；下拉项显示本地化名称（自动 / 简体中文 / English） |
| M4 | 角色列表取全库且字段名错误 | ✅ 修复：文案改为「角色库」；去掉不存在的 `avatar_url` 回退；当前角色高亮列为后续 |
| M5 | 页面说明文案与空态文案错位 | ✅ 修复：说明段落改为中性描述；空态提示只进入空列表分支 |
| M6 | Token 估算对中文偏差大 | ◑ 部分修复：本地估算改为 CJK 字符计 1、其余字符 / 4；接入宿主 `getTokenCountAsync` 列为后续 |
| M7 | 启动路径未被测到；字典一致性只做子串检查 | ✅ 修复：`loadState` / `registerEvents` 暴露到 `_internals` 直测；冒烟双向比对字典与 JSON 键集合并校验非空 |
| M8 | 切换按钮遮挡宿主 UI | ✅ 修复：抽屉打开时隐藏按钮；按钮 z-index 下调到抽屉之下 |
| M9 | 全局 `color-scheme` 污染宿主页面 | ✅ 修复：`color-scheme` 限定到抽屉与按钮；改用 ST 主题 CSS 变量列为后续 |
| L1 | 系统消息被算成角色消息；未监听删除 / 编辑 / 滑动 | ✅ 修复：`is_system` 单独计数；订阅 `MESSAGE_DELETED` / `MESSAGE_EDITED` / `MESSAGE_SWIPED` 刷新统计 |
| L2 | 关闭态抽屉仍可聚焦；缺 tabpanel 角色 | ✅ 修复：关闭态加 `inert` 与 `visibility:hidden`；正文区补 `role="tabpanel"`，标签补 `aria-controls` |
| L3 | release.yml 未校验 tag 与版本；哈希文件含目录前缀 | ✅ 修复：tag 触发时校验 `v<VERSION>` 一致；sha256 文件只写文件名；Action 锁定 SHA 列为后续 |
| L4 | 快捷回复删除未走删除前确认 | ✅ 修复：接入 `confirmDestructive`，新增 `confirmReplyDelete` 文案 |
| L5 | 置顶按钮 `aria-label` 恒为「已固定」 | ✅ 修复：按固定状态动态设置 `aria-label` |
| L6 | 脏数据重复 id 导致按 id 误删多条 | ✅ 修复：`loadState` 按 id 去重，保留首条 |
| L7 | 导出只有记忆、无导入 | ◑ 部分修复：导出 JSON 同时包含记忆与快捷回复；导入列为后续 |
| L8 | 外置 i18n JSON 与内置字典有漂移风险 | ◑ 部分修复：冒烟强制键集一致；manifest `i18n` 字段接入外置字典列为后续 |
| L9 | 条目条数无上限 | ✅ 修复：记忆 500 条、快捷回复 200 条上限，超限拒绝新增 |
| L10 | 多标签页同时使用会互相覆盖 | ◑ 已知限制：与 ST 扩展设置机制一致，已在设计说明标注 |
| L11 | `WORLDINFO_UPDATED` 事件名未核实 | ✅ 核实：官方事件清单存在该事件，保留订阅 |

### 延后项（不阻塞 v0.1.1）

- 真实 ST 宿主端到端验证（U-01 / U-02）；当前所有宿主字段仍需在真实实例复核。
- 接入 `context.getTokenCountAsync` 做模型相关分词计数。
- 角色库当前角色高亮、条目检索与宿主编辑入口跳转。
- Action 依赖按 SHA 锁定；外置 i18n 字典经 manifest 注册。
- 记忆条目编辑、导入功能与多标签并发写冲突处理。
