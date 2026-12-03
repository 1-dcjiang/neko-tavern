# Toolbox — SillyTavern 多标签扩展骨架

一个原生 JavaScript + CSS 的 SillyTavern 扩展骨架。第一版打通侧边抽屉、三个标签页和基础设置；记忆、角色/世界书、聊天辅助模块的具体能力后续在对应面板中接入。

## 当前状态

- ✅ 扩展入口与 manifest
- ✅ 可开合侧边面板
- ✅ 记忆 / 角色·世界书 / 聊天辅助三个标签页
- ✅ 紧凑模式、调试日志、面板宽度设置
- ⏳ 各面板业务功能占位，尚未接入模型或本地存储

## 安装

### 开发模式

1. 将本目录复制到 SillyTavern 的 `public/scripts/extensions/third-party/sillytavern-toolbox/`。
2. 重启 SillyTavern。
3. 在扩展管理中启用 Toolbox。

### 从仓库安装

在 SillyTavern 的 **Extensions → Install extension** 中粘贴仓库地址即可；首次安装后重启并启用扩展。

## 目录结构

```text
sillytavern-toolbox/
├── manifest.json     # 扩展清单：显示名、加载顺序、入口脚本与样式
├── index.js          # 面板、标签页、设置项与对外调试接口
├── style.css         # 抽屉、标签、卡片、设置区与响应式样式
├── README.md         # 项目说明
└── .gitignore
```

## 对外接口

浏览器控制台可访问：

- `ToolboxExtension.open()`：打开面板
- `ToolboxExtension.close()`：关闭面板
- `ToolboxExtension.toggle()`：切换面板
- `ToolboxExtension.getSettings()`：读取当前设置副本

## 路线图

1. **记忆面板**：条目列表、来源标注、召回状态与本地归档。
2. **角色 / 世界书面板**：角色卡与世界书条目整理、导入导出入口。
3. **聊天辅助面板**：快捷输入、变量统计、对话标签与常用工具。
4. 每个模块接入独立适配器，避免直接修改宿主内部函数。

## 设计边界

- 第一版不引入 npm 构建、框架或打包依赖。
- 面板只读取 ST 暴露的上下文与扩展设置；业务模块后续通过稳定接口接入。
- 扩展自身状态保存在 `extensionSettings.SillyTavernToolbox`。

## License

Released under the **GNU AGPL-3.0** license. See [LICENSE](./LICENSE) for the full text.
