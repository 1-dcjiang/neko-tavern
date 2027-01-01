# 酒馆伙伴 · neko_tavern

N.E.K.O 原生 Python 插件：在 N.E.K.O 里管理酒馆风格的**角色卡**与会话档案。第一版覆盖角色卡维护、当前角色人设装配、按角色的好感度 / 备注 / 摘要、快捷话术，以及 SillyTavern V1/V2/V3 角色卡（JSON / PNG）导入。

> 边界：对话仍走 N.E.K.O 宿主模型通道；本插件不另起模型后端、不独立聊天，也不改写宿主本体人格。插件只负责角色卡持久化、档案管理与人设装配。

## 功能

- **角色卡**：描述 / 性格 / 场景 / 开场白 / 示例对话 / 附加系统提示 / 标签 / 备选开场白 / 世界书条目；面板区分「新建」与「编辑」两种表单模式。面板表单目前只编辑基础字段，备选开场白 / 世界书条目经 AI 入口或导入写入（面板内直接编辑见 PLAN）。
- **会话档案**：按角色卡保存好感度（-100 ~ 100）、摘要、备注（可打标签；置顶可经 AI 入口 `add_session_note(pinned=true)` 设置，面板暂不提供置顶操作）。
- **人设装配**：按「描述 → 性格 → 场景 → 常驻世界书条目 →（可选）示例对话」拼成人设文本，供模型采用角色口吻。
- **快捷话术**：可挂到指定角色卡，也可作为全局话术；删卡时绑定话术降级为全局，不丢内容。
- **导入酒馆卡**：支持 SillyTavern V1 扁平卡、V2/V3 `data` 包裹卡（含内嵌世界书，禁用条目自动跳过），JSON 文本（容忍 UTF-8 BOM）或 PNG 内嵌卡（优先读 V3 `ccv3` 块，缺失时回退 `chara`）；不兼容字段记入 `meta.skipped_fields`，不报错。
- **剧场登台角色**：读取宿主小剧场「指定已安装角色登台」开关与可登台名单，按角色读取剧本与记忆摘要；面板内可开启开关并把某个已安装角色设为登台角色（唯一改动的宿主剧场设置，不写本体记忆）。开关关闭时宿主不返回名单，顺序是先开开关、再读名单、再选人。
- **面板**：角色卡 / 会话档案 / 话术 / 小剧场 / 设置五个标签页。
- **持久化**：角色卡、档案、话术存于插件私有 `store`，启动时容错修复损坏条目与失效引用；设置存于 `config`，刷新后保留。
- **国际化**：入口名 / 描述与动作标签经 `tr()` 接 zh-CN / en 字典，并由一致性脚本校验键集合与引用完整；面板静态文案目前为中文。

## 目录结构

```text
neko-tavern/
├── neko_tavern/                    # 插件包（市场打包的插件目录，对应 payload/plugins/neko_tavern/）
│   ├── __init__.py                 # NekoTavernPlugin：生命周期、AI 入口、UI 动作
│   ├── tavern_model.py             # 领域模型与纯逻辑（定界 / 人设装配 / 搜索）
│   ├── tavern_store.py              # 纯 dict CRUD 仓库层
│   ├── card_importer.py            # ST V1/V2/V3 JSON / PNG 解析映射
│   ├── theater_pack.py             # ST 卡 → Numeric v2.2 剧本包纯逻辑装配
│   ├── theater_client.py            # theater-numeric 既有接口 HTTP/CSRF 客户端
│   ├── plugin.toml                 # 插件清单（含权限声明）
│   ├── config.example.toml         # 首次启动配置示例
│   ├── README.md                   # 插件说明（市场页面展示）
│   ├── i18n/
│   │   ├── zh-CN.json
│   │   └── en.json
│   ├── ui/
│   │   └── panel.tsx               # Hosted-TSX 面板
│   ├── tests/
│   │   └── test_smoke.py           # 市场 CI 冒烟测试
│   └── docs/
│       ├── guide.md                 # 使用指南（面板指南入口）
│       └── design.md                # 设计说明
├── tests/
│   ├── conftest.py                 # 假 SDK 注入与包名注册
│   ├── test_model.py                # 领域模型纯逻辑
│   ├── test_store.py                # 仓库层 CRUD / 上限 / 解绑
│   ├── test_importer.py             # ST 卡组导入（JSON / PNG）
│   ├── test_theater_pack.py         # v2.2 剧本包契约与映射
│   ├── test_theater_client.py       # 剧场 HTTP/CSRF 客户端重试与异常兜底
│   └── test_smoke.py                # 插件层链路与面板动作
├── scripts/
│   ├── check_consistency.py         # 清单 / 装饰器契约 / i18n 键一致性校验
│   └── package_source.py            # 源码打包
├── pyproject.toml                  # pytest 配置（无第三方运行时依赖）
├── ruff.toml
├── .vscode/
│   ├── settings.json               # python.analysis.extraPaths 指向插件包
│   └── tasks.json                  # pytest / ruff / 一致性校验 / 市场预检
├── .github/workflows/
│   ├── verify.yml                   # CI：ruff + pytest + 清单 / i18n 一致性 + 官方市场检查
│   └── release.yml                  # 打 tag 后：全量闸门 → 官方市场发布流水线 → 写入 Release 说明
└── LICENSE                          # AGPL-3.0
```

## 开发与校验

仅依赖 Python 标准库；测试用 `pytest`，静态检查用 `ruff`。

```powershell
python -m pytest -q
python -m ruff check .
python scripts/check_consistency.py
```

## 打包与安装

- 源码目录名、插件 `id`、`entry` 包名均为 `neko_tavern`；市场打包的插件目录为 `neko_tavern/`。
- 交付物 `neko_tavern.neko-plugin` 由 Release 工作流调用 N.E.K.O 官方市场发布流水线生成：推送 `v<版本>` 标签 → 仓库全量闸门（ruff / 一致性 / pytest）→ 挂载进 N.E.K.O 源码树做市场发布检查、打包与签名 → 创建 GitHub Release（附件：`neko_tavern.neko-plugin`、市场检查报告、`market-evidence.json`）。版本号以 `neko_tavern/plugin.toml` 为准，标签必须等于 `v` + 版本号。
- 安装：在 N.E.K.O 插件市场安装，或在插件中心导入 Release 中的 `neko_tavern.neko-plugin`。
- 本地预检（需本机有 N.E.K.O 源码检出）：在 N.E.K.O 源码目录执行 `uv run python -m plugin.neko_plugin_cli.cli precheck <本仓库>/neko_tavern`，与市场 CI 的三道门一致。`scripts/package_source.py` 仅用于打源码归档备份，Release 不再附带源码 ZIP（GitHub 每个标签自动提供源码归档）。
- 开发期可按宿主的「源码目录 / 开发者模式」加载 `neko_tavern/` 目录，改完在插件详情页 Reload。

## 文档

- [使用指南](./neko_tavern/docs/guide.md)
- [设计说明](./neko_tavern/docs/design.md)
- [自研小剧场落地计划](./neko_tavern/docs/plan-self-theater.md)
- [自研小剧场调研备忘](./neko_tavern/docs/research-self-theater.md)
- [变更记录](./CHANGELOG.md)
- [路线图](./PLAN.md)
- [未完成事项](./UNVERIFIED.md)

## 验证状态

- ✅ 本机与 CI：`ruff check`、`pytest`（纯逻辑 / 仓库 / 导入 / 插件链路）通过。
- ⚠️ 真实 N.E.K.O 宿主端到端加载、面板交互、入口触发尚未在真机验证，详见 [UNVERIFIED.md](./UNVERIFIED.md)。

## License

Released under the **GNU AGPL-3.0** license. See [LICENSE](./LICENSE) for the full text.
