# 使用指南

## 安装

### 方式一：从仓库安装（推荐）

1. 打开 SillyTavern → **Extensions（扩展）**。
2. 在 **Install extension（安装扩展）** 中粘贴仓库地址：
   `https://github.com/1-dcjiang/sillytavern-toolbox`
3. 安装完成后重启 SillyTavern，并在扩展列表中启用 **Toolbox**。

### 方式二：本地复制

1. 将本目录复制到：
   `public/scripts/extensions/third-party/sillytavern-toolbox/`
2. 重启 SillyTavern 并启用扩展。

## 界面

右侧浮动的 🧰 按钮用于开合抽屉面板。面板包含三个标签页：

### 记忆

- 输入记忆内容、标签与来源（用户 / 角色 / 角色卡 / 脚本）。
- 关键词按内容、标签、来源过滤。
- 📌 固定或取消固定单条记忆。
- 删除单条记忆、清空全部记忆、导出 JSON。
- 所有条目保存在 SillyTavern 的扩展设置中，刷新页面后保留。

### 角色 / 世界书

- 读取当前上下文中可访问的角色与世界书条目数量。
- 预览前 20 个名称。
- 若当前 ST 版本未暴露对应上下文字段，面板显示占位提示，不会报错。

### 聊天辅助

- 添加命名快捷回复；点击 ↩ 将内容填回输入框，找不到输入框时尝试调用宿主发送接口。
- 展示当前对话的消息总数、用户消息、角色消息与粗略 Token 估算（字符数 / 4 向上取整）。

## 设置

面板底部提供：

- **紧凑模式**：缩小卡片与间距。
- **调试日志**：在浏览器控制台输出扩展内部事件。
- **删除前确认**：删除记忆与清空全部前弹出确认框。
- **面板宽度**：300–480 px，步长 10 px。
- **语言**：自动跟随浏览器，内置中文（zh-CN）与英文（en）。

## 本地开发与校验

无需构建步骤。在仓库根目录执行：

```powershell
node --check index.js
npm test
```

`npm test` 会依次运行：

- `tests/contract.mjs`：校验版本一致性、manifest 字段、必需文件、i18n 键、CSS 括号配平、安全写法（无 `innerHTML` / `eval` / `document.write`）。
- `tests/smoke.mjs`：在 Node 沙箱中加载 `index.js`，验证设置合并、文本清洗、条目创建、过滤与聊天统计等纯逻辑。

## 对外调试接口

浏览器控制台：

```js
ToolboxExtension.open();     // 打开面板
ToolboxExtension.close();    // 关闭面板
ToolboxExtension.toggle();   // 切换面板
ToolboxExtension.getSettings(); // 读取设置副本
```

## 已知边界

- 聊天统计的 Token 数是粗略估算，不代表模型分词器结果。
- 角色 / 世界书字段按防御式探测读取；若未来 ST 版本调整上下文字段，需要在 `index.js` 的 `listCharacters()` / `listWorldInfo()` 中同步适配。
- 当前未接入模型摘要、向量检索或外部记忆服务。
