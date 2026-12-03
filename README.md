# Toolbox — SillyTavern 多标签扩展

一个原生 JavaScript + CSS 的 SillyTavern 侧边工具箱扩展，无构建步骤、无运行时第三方依赖。第一版打通记忆、角色 / 世界书概览、聊天辅助三个面板，以及本地持久化、设置项、国际化与工程化校验。

## 功能

- **记忆**：本地记录偏好 / 事实 / 约定，支持标签、来源、关键词过滤、固定、删除、清空与 JSON 导出。
- **角色 / 世界书**：防御式读取当前上下文里的角色与世界书条目，展示数量与前 20 个名称。
- **聊天辅助**：快捷回复（填回输入框或调用宿主发送接口）、消息总数 / 用户消息 / 角色消息 / 粗略 Token 估算。
- **设置**：紧凑模式、调试日志、破坏性操作确认、面板宽度、语言自动 / 手动。
- **持久化**：状态保存在 `extensionSettings.SillyTavernToolbox`，刷新后保留。
- **国际化**：内置中文（zh-CN）与英文（en）。

## 安装

### 从仓库安装

1. SillyTavern → **Extensions** → **Install extension**。
2. 粘贴：`https://github.com/1-dcjiang/sillytavern-toolbox`
3. 重启 SillyTavern 并在扩展列表启用 **Toolbox**。

### 本地复制

将本目录复制到：

```text
public/scripts/extensions/third-party/sillytavern-toolbox/
```

重启 SillyTavern 并启用扩展。

## 目录结构

```text
sillytavern-toolbox/
├── .github/workflows/verify.yml   # CI：语法检查、静态校验、冒烟测试
├── docs/
│   ├── guide.md                   # 使用指南
│   └── design.md                  # 设计说明
├── i18n/
│   ├── en.json
│   └── zh-CN.json
├── tests/
│   ├── smoke.mjs                  # VM 沙箱纯逻辑冒烟测试
│   └── validate.mjs                # manifest / i18n / CSS / 安全静态校验
├── .gitignore
├── CHANGELOG.md
├── PLAN.md
├── config.example.json            # 状态与设置示例
├── LICENSE                        # AGPL-3.0
├── manifest.json                  # ST 扩展清单
├── index.js                       # 面板、状态、设置、对外接口
├── package.json                   # 测试脚本（无运行时依赖）
└── style.css                      # 抽屉、卡片、统计块、响应式与主题样式
```

## 开发与校验

```powershell
node --check index.js
npm test
```

`npm test` 依次执行 `tests/validate.mjs` 与 `tests/smoke.mjs`。

## 对外调试接口

浏览器控制台：

```js
ToolboxExtension.open();          // 打开面板
ToolboxExtension.close();         // 关闭面板
ToolboxExtension.toggle();        // 切换面板
ToolboxExtension.getSettings();   // 读取设置副本
```

## 文档

- [使用指南](./docs/guide.md)
- [设计说明](./docs/design.md)
- [变更记录](./CHANGELOG.md)
- [路线图](./PLAN.md)

## 设计边界

- 不引入 React / Vue / Webpack 等构建框架。
- 面板只读取 ST 暴露的上下文与扩展设置；宿主字段按防御式探测，取不到时显示占位提示。
- 所有外部文本通过 `textContent` 写入，不使用 `innerHTML`。
- Token 数为字符数 / 4 的粗略估算，不代表模型分词器结果。

## License

Released under the **GNU AGPL-3.0** license. See [LICENSE](./LICENSE) for the full text.
