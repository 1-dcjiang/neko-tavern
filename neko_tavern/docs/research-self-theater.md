# 自研小剧场可行性调研备忘（#154）

> 状态：仅调研，未改插件代码、`plugin.toml` 或现有文档。
> 背景：宿主原生剧场固定绑定当前猫娘（见上游 issue #4548），本文评估「在本插件内自建一套独立剧场引擎」在 SDK 能力边界内是否可行、缺口与防御机制。
> 调研时间：2026-12-06；本机宿主版本 0.9.1-rc4（FileVersion 0.9.1-rc4）。

## 1. 结论速览

- **可行，且有 SDK 正式通道**：插件可通过 `self.ctx.models.get_client()` 拿到宿主托管的 `AsyncOpenAI` 客户端，在插件私有会话里自拼 messages、跑独立演绎回合，**不进主对话频道、不绑当前猫娘、不写主记忆**。
- **推荐路径**：只走 SDK 公开模型网关；**不要**为了复用宿主模型去 `import` 宿主内部模块（`plugin.sdk.shared.*` / `plugin.core.*` / `plugin.server.*` 为 D 级内部面），也不在插件里自带第三方模型 SDK / 厂商 key。
- **本机当前版本限制**：0.9.1-rc4 已含模型网关，但**尚无 host-follow 跟随能力**；现阶段槽位需手动配置（OpenAI 兼容 / Anthropic Messages 端点、模型、key）或使用内置免费额度。宿主升级到含 host-follow 的版本后，可自动跟随本体 **Agent 任务档**；对话档 `conversation` 模型仍不可跟随（见 §9）。
- **真正的重活不在 UI 或存档**：在演绎回合循环、人格装载、历史压缩与预算、输出容错、最小守卫/红线、归档与遗忘。宿主内置剧场已趟过一遍，自研等于重写大部分引擎。

## 2. SDK 模型网关通道（已核实）

### 2.1 接口写法

在 async 入口处理器内取客户端，用 OpenAI 风格调用：

```python
client = await self.ctx.models.get_client()
response = await client.chat.completions.create(
    model="theater",          # manifest 声明的 usage ID，不是 slot id 或厂商模型名
    messages=[
        {"role": "system", "content": "…虚构剧场设定 / 登台人格…"},
        {"role": "user", "content": "…本轮剧情推进…"},
    ],
    max_completion_tokens=1024,
)
text = response.choices[0].message.content or ""
```

流式：

```python
stream = await client.chat.completions.create(
    model="theater",
    messages=[...],
    stream=True,
    stream_options={"include_usage": True},
)
parts = []
async with stream:            # 提前中断/取消时必须关闭流
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            parts.append(chunk.choices[0].delta.content)
```

要点：
- 客户端指向宿主插件服务的 `/api/models/v1`，持有的是**实例级网关 token**，不是供应商凭证；插件代码里不写 provider URL、key、真实模型名。
- 客户端在当前事件循环内复用；宿主生命周期关闭前会统一释放，**不要**在每次入口调用后自行 close 客户端。
- 模型调用容易超过默认 10 秒入口超时：`@plugin_entry(..., timeout=360)`，给宿主模型预算（上限 300s）和资源清理留出余量。

### 2.2 manifest 声明

在 `plugin.toml` 声明模型用途（usage），用户在 Plugin API 面板把每个 usage 绑定到一个已保存槽位：

```toml
[plugin.models.theater]
label = "剧场演绎"
required = true
capabilities = ["text", "streaming"]
```

- usage ID：稳定小写标识符，≤64 字符。
- capabilities：`text` / `image_input` / `tool_calling` / `streaming`；省略默认 `text`。
- `required` 省略默认 `true`；可选能力（如图片）可标 `required = false`，未绑定时该功能返回显式未绑定错误，宿主不会静默换模型。
- 槽位改名 / 换绑不需要改代码；`model` 参数始终填 usage ID。

### 2.3 隔离性契约（自研剧场的关键前提）

依据上游当前契约文档 `docs/design/plugin-model-slots.md`：

- 网关**不执行工具，也不注入主会话的角色提示（role prompt）、历史或工具**；messages 完全由插件自己拼装。
- 调用**不走主会话、不走 Agent 推理循环**；插件服务有独立事件循环与执行策略。
- 含义：插件可在私有会话里用任意角色人格构造 system + 剧本 + 历史，登台角色由插件决定，不锚定当前猫娘；剧场经历落在插件私有 `store`/`db`，天然不回流主记忆、不污染本体 Persona。

> 待实测：上述「不注入人格/历史」是上游 main 契约；本机 0.9.1-rc4 的实际行为需用最小原型打一次调用确认（见 §8）。

### 2.4 请求字段与传输约束

网关接受的请求字段：`model`、`messages`、`stream`、`stream_options(include_usage)`、`tools`、`tool_choice`、`parallel_tool_calls`、`max_tokens`、`max_completion_tokens`、`temperature`、`top_p`、`stop`、`n`（仅 1）、`response_format`。

- `temperature` 无论传什么都会在发出前丢弃，走供应商默认值。
- 省略输出预算默认 1024 tokens。
- 传输上限：请求/响应 ≤16 MiB，SSE 事件 ≤1 MiB（传输限制，不是 token 预算）。
- 并发：4 个活跃请求 + 16 个排队；溢出 `model_gateway_busy`（429），队列超时 `gateway_timeout`（504）。
- 超时：传输 360s；主槽位 `timeout_seconds` 建立统一 deadline，回退槽位只占三分之二预算。
- 回退：配置了 fallback 槽位时，仅对连接失败 / 上游超时 / 限流 / 服务端失败尝试一次；认证失败、非法输入、重定向、畸形响应不触发回退。
- 能力范围：仅 Chat Completions——文本、图片（有序 user image parts）、普通 function 工具、流式。文件/PDF/音频/视频、文生图、Realtime、Anthropic 特有选项不在范围内。

## 3. 本机版本实测（0.9.1-rc4）

方法：对后端 `projectneko_server.exe` 做只读 ASCII 标记串扫描（非运行时调用）。结论受二进制 stripping/打包影响，作为初筛，最终以运行时实测为准。

### 3.1 已具备（标记命中）

| 能力 | 标记 |
|---|---|
| 网关路由 | `/api/models/v1`、`model-config` |
| SDK 客户端装配 | `PluginModels`、`get_client`、`_model_gateway_base_url`、`_model_gateway_token`、`_model_gateway_closed`、`CapabilityUnavailableError` |
| 槽位协议 | `openai_chat`、`anthropic_messages` |
| 回退 / 计量 | `fallback_slot`、`free-access`、`agent_quota_exceeded`、`plugin_model_usage` |
| 能力声明 | `tool_calling`、`image_input`、`streaming`、`response_format` |
| 存储 | `plugin_models.json` |

### 3.2 缺失（标记 0 命中）

- `host_follow` / `host_api` / `HOST_API` / `agent_advanced` / `agent_small` / `seed_version`：**本机版本尚无 host-follow 跟随主应用模型档位**。
- 即：当前本机不能直接复用主对话已配的模型 / key / 额度；需要在 Plugin API 页单独建手动槽位（或走内置免费额度）。host-follow 属后续宿主版本能力。

### 3.3 错误码对照（落地时可分支处理）

- 未声明 / 未绑定 usage：403；能力不匹配：409。
- 网关满：429 `model_gateway_busy`；队列超时：504 `gateway_timeout`。
- 免费额度耗尽：429 `agent_quota_exceeded`；配置了付费回退槽位时仍可由回退服务。
- 网关不可用（旧宿主 / 上下文关闭）：本地抛 `CapabilityUnavailableError`，码 `MODEL_GATEWAY_UNAVAILABLE`。

## 4. 可复用底座 vs 必须自研

### 4.1 SDK 已提供（直接复用）

| 类别 | 构件 |
|---|---|
| 私有持久化 | `self.store`（KV，JSON 兼容值）、`self.db`（SQLite）、`self.state`（属性快照） |
| 模型调用 | `self.ctx.models.get_client()`（见 §2） |
| 界面 | hosted-tsx 面板 / 静态 UI、`ui.context` / `ui.action`、i18n |
| 入口与事件 | `@plugin_entry`、`@llm_tool`、`@plugin_entry` 动态注册、`@on_event`、`@timer_interval`、`@lifecycle` |
| 本地服务 | `self.service` 本地 HTTP / SSE / WebSocket facade、`include_router` |
| 跨插件 | `self.plugins.call_entry / call_event` |
| 只读观察 | `self.bus.*`（messages/events/conversations/memory）、`MemoryClient`、`query_memory` |
| 推送 | `push_message`（仅当需要把剧场结果回显到对话频道时用；默认不打断主会话） |
| 结果契约 | `Ok / Err`、`SdkError / TransportError / CapabilityUnavailableError` |

### 4.2 必须自研（宿主内置剧场趟过、插件要重写）

1. **演绎回合循环**：system 组装（登台人格 + 剧本设定 + 舞台名 + 历史压缩）、多轮推进、节点 / 分支 / 结局判定。
2. **人格装载**：从角色卡字段（描述 / 性格 / 场景 / 开场白 / 示例对话 / 世界书）构造登台人格；扮演身份归属虚构剧场 scope，不写成插件自身身份。
3. **历史压缩与预算**：长剧历史截断 / 摘要、token 预算分配、轮次上限、超预算降级。
4. **输出容错**：结构化解析、空 content / 空 reasoning_content 兜底、重试 / 降级、finish_reason 与异常分支。
5. **最小守卫 / 红线**：注入扫描、越界拒演、内容合规兜底（宿主内置有 guard / evaluator，自研需自建最小可用版）。
6. **归档与遗忘**：剧名 / 结局标题 / 摘要 / 末段节选；按 `character_id` 隔离；删除剧本或角色时一并清除私有记录；虚构经历不回流主记忆。
7. **会话恢复**：断点续演、草稿保存、并发锁防重复提交、中断资源释放。

## 5. 防御机制清单

结合 SDK 安全加固要求与剧场场景：

**输入边界**
- 所有入口 / 工具参数视为不可信；用 `input_schema` 的 type / enum / format / 长度 / 范围强约束，越界早返 `Err`。
- 角色名、扮演字段纯数据处理：限长、字符白名单、防指令夹带；措辞用「剧中扮演：X」，归属虚构剧场，不进现实 Persona。

**提示注入**
- 外部内容（卡面文本 / 剧本 / 用户输入）当**数据**不当指令；system 指令与外部内容在 prompt 中清晰分隔。
- 注入扫描只信任 system / assistant 角色，扫描 user / tool 角色内容；命中按 log / warn / block 分级，边界 fail-safe。
- 敏感动作（删除归档、清记录、外发）必须二次确认（`confirm=true` 或 UI ConfirmDialog）；外部内容不能提升权限。

**存储与路径**
- 文件操作限 `data_path`，拒绝绝对路径与 `../`；解压条目逐个校验落在受控根目录内（防 Zip Slip）。
- SQL 一律参数化，不拼字符串；`store` 值保持 JSON 兼容。

**凭据与日志**
- 不在源码 / 日志 / 回包里写网关 token 或供应商 key；手动槽位 key 由宿主配置页保管，插件不读不存。
- 对外错误信息笼统，堆栈 / 内部路径 / 密钥片段只进 `self.logger`，不进 `Ok/Err` 输出。

**界面与网络**
- UI 渲染外部内容走文本节点，不把未净化内容当 HTML 注入。
- 模型调用只走网关路由；不自建直连 provider 的旁路（除非经手动槽位由网关代发）。

**隔离红线**
- 不 import D 级内部面（`plugin.sdk.shared.*` / `plugin.core.*` / `plugin.server.*`）。
- 不读写本体角色卡、不改当前猫娘指针；不写主记忆 / 本体 Persona。
- 跨角色、跨会话历史按 `character_id` 隔离，不串用。

## 6. 风险与待实测项

1. **本机无 host-follow**：现阶段需单独配手动槽位或用免费额度；复用主对话模型要等宿主升级。
2. **隔离性需运行时确认**：「网关不注入人格 / 历史 / 工具」以上游 main 契约为准；本机旧版本行为需最小原型实测。
3. **模型能力参差**：tool_calling / JSON 模式 / 图片受所选槽位实际能力约束；声明能力与不符会被网关拒绝。
4. **工作量与维护面**：自研整套剧场引擎远大于现有转换层插件；与现有 `neko_tavern` 可并存（转换层送宿主剧场，自研引擎跑独立会话），但维护成本翻倍。
5. **本地模型方言**：本地 llama.cpp 端点的 thinking / reasoning_content 方言问题（此前 #111 / #112）在自研直连链路仍需自行处理。
6. **网关计量**：内置免费凭证按 `plugin:<plugin_id>:<usage_id>` 计量；付费主对话 key 不免免费额度调用；具体用量以 Plugin API 用量视图为准。

## 7. 建议落地步骤（原型先行，不一次铺开）

1. **最小验证原型**：manifest 声明一个 `theater` usage；一个入口取 `get_client()`，自拼 system + user，完成一次 `chat.completions.create`，回显 content。实测：客户端可达、隔离性成立、本机可用槽位类型。
2. **私有会话存储**：用 `store`/`db` 落剧场会话、角色装载结果、按 `character_id` 隔离的历史。
3. **回合循环与角色装载**：接入现有卡面字段装配登台人格，跑通多轮推进与结局判定。
4. **压缩 / 预算 / 容错**：历史摘要、token 预算、空 content 兜底、异常降级。
5. **归档 / 遗忘 / 守卫**：归档结构、删除联动清理、最小注入守卫。
6. **面板与体验**：剧场列表、进行中会话、流式回显、归档查看。

## 8. 与现有插件及上游 issue 的关系

- 现状 `neko_tavern` 定位：角色卡 + 档案管理，对话走宿主模型通道，不另起模型后端（见 `docs/design.md`）。自研剧场是**备选独立方向**，不覆盖既有承诺；两条线可并存。
- 上游 issue #4548：诉求是宿主原生剧场支持调用指定角色登台。**2027-01-01 已落地**：上游 PR #5010 合入主线，原生剧场提供「指定已安装角色登台」兼容开关（默认关闭），按 `character_id` 绑定已安装角色、会话级生效。结论：插件侧不启动自研引擎，改为复用官方能力——只读开关与名单，并在面板内应用登台设置（见 `plan-self-theater.md` 状态更新）。
- 本文不构成发版计划；是否进入原型开发、是否纳入版本管理，待决策后再定。

## 9. 二轮复核（2026-12-06，对照最新 main 与本机打包版）

第一轮备忘的静态推断在本轮逐条对上游最新源码复核，结论与修正如下：

1. **SDK 公开面无遗漏模型通道**：`SdkContext` 控制 RPC 方法固定为自有配置读写、插件查询、事件触发、系统配置、记忆查询、run 更新、导出推送、finish、push_message、卡片 / 视图、状态更新；模型通道仅 `ctx.models.get_client()`。没有「调用主对话模型补全」「触发主 Agent 回合」「读写主会话历史」的公开入口。
2. **`get_system_config` 不吐凭证**：仅返回 `PUBLIC_SYSTEM_CONFIG_KEYS` 白名单项（插件根目录、市场 / 认证 URL、队列与超时），模型档位 / `base_url` / `api_key` 不在白名单，处理器逐项取值、不回显凭证。
3. **host-follow 档位边界以最新 main 为准**：`HOST_API_MODEL_TYPES` / `HostApi` 仍仅 `agent_advanced` / `agent` / `agent_small`；源码注释明确 chat / memory / voice 归主应用自己。**即便宿主升级到含 host-follow 的版本，插件也跟不到对话档模型**——第一轮「复用主对话模型要等宿主升级 host-follow」的表述需修正：升级只解锁 Agent 档跟随，对话档复用仍是网关层缺口。
4. **进程 / 导入 / 信任边界**：所有插件（含内置）均独立子进程，无同进程分支；子进程 `sys.path` 只注入 repo_root、当前插件根、`vendor/`；本机打包版 `bin/` 无 `utils/` 源码目录（编译进 exe）。信任级别由宿主安装来源与授权快照决定，`plugin.toml` 声明无法提升；开发者模式只改扫描根，不改进程模型与内部面可见性。
5. **后端无隐藏补全路由**：`plugin/server/messaging/handlers/` 全清单中，除模型网关 HTTP 回环外，没有面向插件的 agent / chat / run / completions 端点；messenger 桥是外部平台入站通道，不提供模型代理。
6. **上游进展**：#3741（槽位跟随本体 API + 默认双槽位）已合并；#4548 仍 open、无人工回复；最新 main 未见「插件独立会话补全」入口。
