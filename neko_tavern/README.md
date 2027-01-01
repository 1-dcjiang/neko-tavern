# 酒馆伙伴 · neko_tavern

N.E.K.O 原生 Python 插件：在 N.E.K.O 里管理酒馆风格的**角色卡**与**会话档案**，并把角色卡送入 N.E.K.O 自带的小剧场。

> 边界：对话仍走 N.E.K.O 宿主模型通道。本插件不另起模型后端、不独立聊天，也不改写宿主本体人格；只负责角色卡持久化、档案管理、人设装配与剧场剧本转换。

## 功能

- **角色卡**：描述 / 性格 / 场景 / 开场白 / 示例对话 / 附加系统提示 / 标签 / 备选开场白 / 世界书条目；面板区分「新建」与「编辑」两种表单模式。面板表单只编辑基础字段，备选开场白与世界书条目经 AI 入口或导入写入。
- **会话档案**：按角色卡保存好感度（-100 ~ 100）、摘要、带标签的备注。
- **人设装配**：按「描述 → 性格 → 场景 → 常驻世界书条目 →（可选）示例对话」拼成人设文本，供模型采用角色口吻。
- **快捷话术**：可挂到指定角色卡，也可作为全局话术；删卡时绑定话术降级为全局，不丢内容。
- **导入酒馆卡**：支持 SillyTavern V1 扁平卡、V2 / V3 `data` 包裹卡（含内嵌世界书），JSON 文本或 PNG 内嵌卡；不兼容字段记入 `meta.skipped_fields`，不报错。
- **导出角色卡**：把插件内角色卡序列化为 SillyTavern `chara_card_v2` JSON，落盘到插件导出目录，面板提供「打开导出文件夹」入口直接定位文件（不含会话档案与私有备注）；另有全量备份导出，含档案与话术。
- **小剧场**：把角色卡装配成小剧场剧本包并送入剧场，支持选择目标角色卡；同一张卡可「重新送入」以同步改卡，并能提示卡面角色在宿主里是否有同名已安装角色、可一键设为登台角色；也能把剧场结束摘要回写为该角色的备注；也可把剧场既有剧本反向导入为角色卡，按 `story_id` 幂等覆盖更新、不重复建卡（命中的若是你自己建的卡则另建新卡、原卡不改；导入「这张卡自己送入的那条剧本」会被拒绝，避免用截断版覆盖本卡）；同一张卡可先后挂多个剧本，映射逐条保留。
- **剧场登台角色**：读取宿主小剧场「指定已安装角色登台」开关与可登台名单，按角色读取剧本与记忆摘要，并可在面板内开启开关、把某个已安装角色设为登台角色——这是插件唯一改动的宿主剧场设置（`cast_options.json`），不写本体记忆、不改其它配置。宿主关闭开关时不返回名单，所以正确的顺序是先开开关、再读名单、再选人。
- **面板**：角色卡 / 会话档案 / 话术 / 小剧场 / 设置五个标签页。
- **持久化**：角色卡、档案、话术存于插件私有 `store`，启动时容错修复损坏条目与失效引用；设置存于 `config`。

## 安装

1. **插件市场**：在 N.E.K.O 插件市场中搜索 `neko_tavern`（酒馆伙伴），点击安装。
2. **手动导入**：从本插件的 [GitHub Releases](https://github.com/1-dcjiang/neko-tavern/releases) 下载 `neko_tavern.neko-plugin`，在 N.E.K.O 的插件中心导入该文件。

安装后在插件详情页确认插件已启用，即可在面板中打开「酒馆伙伴」。

## 快速上手

1. 打开面板的「角色卡」页，新建一张卡或导入一张 SillyTavern 角色卡。
2. 在列表中把这张卡设为当前角色，宿主对话即按该角色的人设进行。
3. 在「会话档案」页为该角色记录好感度、摘要与备注。
4. 需要互动剧情时，在「小剧场」页选择角色卡并「送入小剧场」，再从直达入口进入剧场。

详细操作见插件内「使用指南」，或阅读 [docs/guide.md](./docs/guide.md)。

## 权限说明

安装时宿主会请求以下权限，用途如下：

| 权限 | 用途 |
| --- | --- |
| `system.network:connect` | 连接小剧场后端（默认 `http://127.0.0.1:48911`），用于送入 / 重送剧本、读取剧本列表与结束摘要、读写剧场登台角色设置 |
| `system.env:read` | 读取环境变量 `NEKO_THEATER_BASE_URL`（显式剧场后端地址）与 `NEKO_MAIN_SERVER_PORT`（宿主主服务端口），用于拼剧场后端地址；都未设置时用 `http://127.0.0.1:48911` |
| `system.fs:read` | 按你给出的绝对路径读取角色卡文件（JSON / PNG），用于导入酒馆角色卡 |

## 配置

| 设置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enabled` | `true` | 是否启用插件 |
| `confirm_destructive` | `true` | 破坏性操作（删除 / 重新送入）后端确认闸口：AI 入口与不经面板的调用需传 `confirmed=true`；面板按钮直调 |
| `include_worldbook_in_persona` | `true` | 人设装配时是否带上常驻世界书条目 |
| `include_example_in_persona` | `false` | 人设装配时是否带上示例对话 |
| `max_cards` | `200` | 角色卡数量上限 |
| `max_notes_per_card` | `500` | 每张卡的备注数量上限 |
| `max_snippets` | `300` | 话术数量上限 |

## 模型与槽位

- **当前桥接路径**：把角色卡送入 N.E.K.O 自带小剧场后，演绎由宿主剧场引擎与宿主模型通道完成；本插件不发起模型补全，**当前版本不需要单独配置模型槽位**。
- **自研剧场路径（备选方案，见 [docs/plan-self-theater.md](./docs/plan-self-theater.md)）**：若启用插件内独立剧场，其演绎回合需要绑定模型槽位；模型通道、降级链与跟随门槛以落地计划为准，插件不内置、不保存供应商凭证。

## 已知边界

- 角色卡文件导入只接受绝对路径，单文件大小有上限。
- 小剧场依赖 N.E.K.O 宿主提供的剧场后端；后端不可用时剧场相关操作会返回可读的错误原因。
- 真实宿主上的面板交互与入口触发的验证进度见仓库内的 [UNVERIFIED.md](https://github.com/1-dcjiang/neko-tavern/blob/main/UNVERIFIED.md)。

## 开发

插件源码位于本目录，仓库根目录另含完整测试与校验脚本：

```text
neko-tavern/
├── neko_tavern/            # 插件包（本目录，市场打包的插件目录）
│   ├── __init__.py         # NekoTavernPlugin：生命周期、AI 入口、UI 动作
│   ├── tavern_model.py     # 领域模型与纯逻辑
│   ├── tavern_store.py     # 纯 dict CRUD 仓库层
│   ├── card_importer.py    # ST V1/V2/V3 JSON / PNG 解析映射
│   ├── theater_pack.py     # ST 卡 → Numeric v2.2 剧本包装配
│   ├── theater_client.py   # 剧场接口 HTTP / CSRF 客户端
│   ├── plugin.toml         # 插件清单
│   ├── ui/panel.tsx        # Hosted-TSX 面板
│   ├── i18n/               # zh-CN / en 文案
│   ├── docs/               # 使用指南与设计说明（随包分发）
│   └── tests/test_smoke.py # 市场 CI 冒烟测试
├── tests/                  # 完整单元测试
└── scripts/                # 一致性校验与源码打包
```

本目录内的 `tests/test_smoke.py` 由市场发布流水线执行：流水线会把本目录挂载到一份 N.E.K.O 源码树的 `plugin/plugins/neko_tavern` 下再运行 pytest。

仓库根目录执行完整校验：

```powershell
python -m pytest -q
python -m ruff check .
python scripts/check_consistency.py
```

发布流程：推送 `v<版本>` 标签后，GitHub Actions 调用 N.E.K.O 官方的市场发布工作流，生成 `neko_tavern.neko-plugin` 并创建 GitHub Release；版本号以 `plugin.toml` 为准。变更记录见仓库内的 [CHANGELOG.md](https://github.com/1-dcjiang/neko-tavern/blob/main/CHANGELOG.md)。

## License

Released under the **GNU AGPL-3.0** license. See [LICENSE](https://github.com/1-dcjiang/neko-tavern/blob/main/LICENSE) for the full text.
