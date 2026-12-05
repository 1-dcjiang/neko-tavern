# 未完成事项与阻塞说明（待审）

> **状态：待审** — 本文只陈述「哪些没做、为什么、需要什么条件」，不把任何一项标记为已通过、已豁免或可接受，也不冒充实测。
> 对应版本：`0.2.6`（N.E.K.O 插件形态）

## 0. 结论先看

本机可跑的静态检查、纯逻辑 / 仓库 / 导入 / 插件链路测试已经跑通；**没做的是需要真实 N.E.K.O 宿主实例与官方打包工具链才能成立的端到端验证**。测试证明的是「纯逻辑正确、插件入口与面板动作链路在假 SDK 下成立」，不证明「插件在真实宿主里加载、面板可交互、配置跨刷新保留、产物包可被宿主安装」。

## 1. 已完成，不要误列为缺口

| 事项 | 实际执行 | 结果 |
|---|---|---|
| 静态检查 | `python -m ruff check .` | 通过 |
| 纯逻辑测试 | `pytest tests/test_model.py`：定界、标签白名单、人设装配、搜索 | 通过 |
| 仓库层测试 | `pytest tests/test_store.py`：dict CRUD、档案、话术、上限、解绑 | 通过 |
| 导入测试 | `pytest tests/test_importer.py`：V1/V2/V3 JSON、PNG tEXt 内嵌卡、错误分支 | 通过 |
| 插件链路测试 | `pytest tests/test_smoke.py`：生命周期、入口链路、面板动作、设置、破坏性确认、面板上下文 | 通过 |

**这些不能替代什么**：假 SDK 只模拟了 `Ok/Err`、`store`、`config`、`ui` 等最小接口；真实宿主如何扫描 `plugin.toml`、加载入口类、注入 SDK 属性、渲染 hosted-tsx 面板、持久化 `store`，只有在真实运行时里才能暴露。

## 2. 未完成事项总表

| 编号 | 事项 | 分类 | 是否尝试过 | 结论 |
|---|---|---|---|---|
| U-01 | 真实 N.E.K.O 宿主加载、面板打开、入口触发、档案回读 | A 环境未跑 | 未在真机走完整会话 | 当前不可宣称通过 |
| U-02 | `.neko-plugin` 产物打包：内部布局、`metadata.toml` sha256 口径、`plugin.meta.json` 生成 | A 工具链缺失 | 已逆向本地样本包；hash 计算范围 / 算法未核实，本地无 `neko-plugin` CLI | 打包脚本未落地，产物未验证 |
| U-03 | i18n 双语键一致性自动校验 | 工程缺口 | 已接入 `scripts/check_consistency.py` 并在 CI 执行 | 已关闭（0.2.1） |
| U-04 | V3 角色卡额外字段（别名 / 资产 / 分组开场白等）映射 | 范围裁剪 | 已在导入层记入 `meta.skipped_fields` | 未映射，见 v0.2.0 路线图 |
| U-05 | 向 N.E.K.O 官方市场提交收录 | C 外部副作用 | 未尝试 | 由仓库所有者本人处理；提交前需先解除 U-01 / U-02 |
| U-06 | 剧场补齐层：插件进程内经面板动作真实出站 + 真实模型回合 | A 环境未跑 | 后端直连 import / 反向读取 / 清理已通过；插件进程内出站与 start→input→end 回合未在宿主内触发 | 当前不可宣称面板链路与演绎回合通过 |
| U-07 | CI 第三方 Action 固定到 commit SHA | C 工程加固 | 当前仅用官方 Action（checkout / setup-python / action-gh-release），按 major 版本引用；固定 SHA 需联网核实各 Action commit 哈希 | 留待后续 CI 加固，本轮不引入未核实哈希 |
| U-08 | 「改内存 + 持久化」入口的并发交错 | A 待核实 | 未核实宿主是否并发调度同一插件入口；当前按单入口串行假设，快照回滚已覆盖写盘失败 | 若证实并发，需用 `asyncio.Lock` 包住修改 + 持久化临界区，避免写盘失败回滚丢掉他人在途改动 |

分类口径：**A** = 本机缺宿主 / 工具链或尚未在真机执行；**C** = 有外部副作用或不可逆，主动不做，与能力无关。

## 3. 逐条说明

### U-01 真实宿主加载与交互

- **要验证什么**：宿主扫描 `plugin.toml` 后无异常；面板在 dashboard 上下文可见；角色卡增删改 / 激活、档案好感度与备注、话术增删、设置保存刷新后回读；导入一张真实 ST 卡组后字段落库。
- **为什么测试不够**：假 SDK 未覆盖真实的模块加载、装饰器扫描、UI 组件渲染、`store` 序列化与宿主模型通道装配。
- **阻塞事实**：本轮未在运行中的 N.E.K.O 便携版里以源码目录或产物包方式安装并观察会话；本机未安装 `neko-plugin` CLI，REST 开发接口需经宿主 WS/鉴权通道，未在未授权重启宿主的情况下直连。
- **已做的替代**：插件层在假 SDK 下跑通生命周期与全部入口 / 动作；字段读取做防御式定界与上限钳制；`plugin.toml` / SDK 属性 / 装饰器 / `tone` / 动作 id 已对照本机已装插件源码与宿主二进制字符串逐条核对。0.2.1 起另对照真实插件源码核实两条契约并修正：① `store.get/set` 返回 Result（`is_ok()` / `value`，见 `better_web_search`），假 store 已改为同形态；② `@ui.action` 必须叠加 `@plugin_entry` 才会被宿主注册（官方指南 39 与 `card_master` / `better_web_search` 均如此），已全量补齐并由一致性脚本 AST 校验。
- **真机加载路径（已逆向，待执行）**：开发者模式注册源码目录，配置文件为用户数据目录 `plugin-development.json`，结构 `{"enabled": true, "registrations": [...]}`；每条记录字段为 `registration_id` / `plugin_id` / `source_dir` / `revision`（可选），`source_dir` 必须是绝对路径，未知字段拒收、`plugin_id` 重复拒收；源码目录名须与 `plugin.id`、`entry` 包名一致（本插件均为 `neko_tavern`）。等价入口为后端 `POST /plugins/development/registrations`（body `{source_dir, registration_id?, revision?}`）。注册后在插件详情页 Reload，必要时重启宿主。
- **解除条件**：一个可运行的 N.E.K.O 实例；以源码目录开发者注册或 `.neko-plugin` 产物加载本插件；一次可观察的会话。
- **通过判据**：① 宿主日志无加载异常；② 面板可见且五标签可切换；③ 新增卡片 / 备注刷新后仍在；④ 导入卡组字段正确落库；⑤ 设置项回显新值。

### U-02 `.neko-plugin` 打包口径

- **要核实什么**：官方构建器生成的 `manifest.toml` / `metadata.toml` / `payload/dependencies.toml` / `payload/profiles/default.toml` / `plugin.meta.json` 布局；`metadata.toml` 中 `hash` 的确切计算范围与算法；`plugin.meta.json` 是构建期生成还是宿主安装时重建。
- **阻塞事实**：本机未安装 `neko-plugin` CLI（`Get-Command neko-plugin` 为空）；SDK 编译在 `projectneko_server.exe` 内，未暴露独立打包器。已逆向本地样本包确认目录布局，但纯文件字节拼接 / 路径+字节 / 路径+换行+字节三种排序拼接口径的 sha256 均不等于样本目标值。
- **解除条件**：在装有官方 CLI 的环境执行 `neko-plugin build`，或从宿主 / SDK 源码确认 hash 与 meta 生成规则后再写仓库内打包脚本。
- **当前处置**：Release 先以源码包交付；不凭猜测手搓可能被宿主拒绝的 `.neko-plugin`。

### U-03 i18n 键一致性

- **要验证什么**：`zh-CN.json` 与 `en.json` 键集合完全一致，无空值；面板 / 入口引用的 key 都存在。
- **当前处置**：键集合比对、空值校验、代码 `tr()` 引用键存在性、每个入口引用对应键，均已由 `scripts/check_consistency.py` 覆盖并进入 verify CI。遗留项：面板 `panel.tsx` 的静态文案目前硬编码中文，尚未经 `useI18n` / `props.t` 接 i18n 字典，英文语言下面板仍显示中文。

### U-04 V3 额外字段

- **现状**：V3 的 `nickname`、`assets`、`group_only_greetings` 等未映射进角色卡；解析时进入 `meta.skipped_fields`，不报错、不丢主字段。PNG 的 `ccv3` 块自 unreleased 起优先读取（此前只读 `chara`），但块内 V3 额外字段同样只记入 `skipped_fields`。
- **解除条件**：v0.2.0 按宿主角色卡模型扩展字段后补映射与测试。

### U-05 官方市场收录

- **分工约定**：本仓的 GitHub Release 打包由助手完成；向官方市场提交收录属于外部副作用，由仓库所有者本人处理。
- **提交前阻塞**：U-01 / U-02 未在真机与产物层面验证之前提交，存在被拒或后续返工风险。

### U-06 剧场补齐层真机出站与演绎回合

- **已做的替代（不替代真机面板链路）**：离线用后端 `NumericV2Compiler` 对满卡 / 空卡生成包编译均 `ALL_OK`；在线直连 `theater-numeric` 后端：`packages/import` 返回 `ok=true`，`stories` / `memory/stories` 反向读取回包结构同构，`DELETE` 清理成功；插件进程重载后三入口 `send_to_theater` / `theater_stories` / `remember_theater_summary` 已注册，启动日志无 WARNING / ERROR。
- **尚未验证**：① 在插件进程内由面板动作真实触发 `TheaterClient` 出站（代理 / 沙箱 / CSRF 在插件进程语境下是否放行，仅后端直连不能证明）；② 剧场会话 `start → input → end` 真实模型回合在本机弱模型下跑通并归档；③ 写请求遇 403 清缓存重取 token 的重试路径、重新送入的破坏性执行与失败清映射，目前仅有离线单测，未在宿主面板实机点过。
- **解除条件**：在运行中的宿主面板「小剧场」标签页点一次「送入小剧场」与「读取剧场剧本」，回显映射与剧本列表正常；再从原生剧场页面进入一次会话，确认开场、玩家输入、结局归档闭环。
- **通过判据**：① 面板动作返回 `ok`，无出站 / CSRF 报错；② 送入后 `stories` 出现对应剧本；③ 反向读取能列出剧本标题与角色身份；④ 一次会话可开场、可输入、可结束并归档。

### U-07 CI Action 固定 SHA

- **现状**：`verify.yml` / `release.yml` 仅引用 GitHub 官方 Action（`actions/checkout@v4`、`actions/setup-python@v5`、`softprops/action-gh-release@v2`），按 major 版本标签引用，未钉到具体 commit SHA。
- **取舍**：官方 Action 供应链风险低；固定 SHA 需联网核实每个 Action 当前 commit 哈希并随上游更新维护。本轮不引入未经核实的哈希，留作后续 CI 加固项。

### U-08 写入口并发交错与持久化锁

- **潜在问题**：`_persist` 在 `await store.set` 期间会让出事件循环；若宿主并发调度同一插件入口，A 写盘失败回滚快照时，可能把 B 在这期间落进内存的修改一并丢掉；B 随后成功写入又会让 `_last_persisted` 与内存不一致。
- **现状**：快照回滚已覆盖单入口串行下的写盘失败（新建 / 更新均有回归测试）；宿主是否并发分发入口尚未核实。A2300 复核报告 #5 独立指出了同一路径，同样列为「可能」；本版未改，仍以核实并发模型为前提。
- **解除条件**：确认宿主插件入口的并发模型；若存在并发，再给「修改内存 + 持久化」整体加一把 `asyncio.Lock`，而不是只锁 `_persist`。

## 4. 维护约定

- 每个版本变更后复核本清单：已完成的项移入 §1 并附上命令与结果；新发现的缺口补编号，不直接删行。
- 本文与 `CHANGELOG.md` / `PLAN.md` 同属说明性文档；判定插件写法时以当前 N.E.K.O 官方文档与真实运行时为准。
