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
| F6 | 快捷回复插入顺序未兜底输入框选择器变体 | ✅ 成立 | 依次探测 `#send_textarea` → `#chat-textarea` → `#chat-input`，再回退 `context.sendChatMessage` |
| F7 | 角色 / 世界书上下文不可用时可能抛错 | ✅ 成立 | 读取全部加可选链与数组 / 对象双形态兼容；取不到时渲染占位提示 |

## 2. 未采纳为缺陷的观察

- Token 计数使用字符数 / 4 粗略估算：已在文档与 `UNVERIFIED.md` 标注为参考值，不冒充真实分词器结果。
- 面板宽度范围 300–480 px：属于产品取舍，后续可在设置中放开。
- i18n 字典当前内嵌在 `index.js`，`i18n/*.json` 为外置参照；未来如需异步加载外置字典，再调整加载顺序与加载错误处理。

## 3. 验证记录

| 检查 | 结果 |
|---|---|
| `node --check index.js` | 通过 |
| `node tests/contract.mjs` | 通过（版本一致、manifest 字段、必需文件、安全写法、i18n 键一致、CSS 配平） |
| `node tests/smoke.mjs` | 19 项断言通过 |
| CI `verify.yml` | GitHub Actions 运行成功 |
| 真实宿主端到端 | ❌ 未执行，见 `UNVERIFIED.md` U-01 / U-02 |
