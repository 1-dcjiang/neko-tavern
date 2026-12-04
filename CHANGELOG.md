# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.2.6] - 2026-12-04

### Fixed

- **加载路径世界书 `order` 脏值导致人设装配崩溃**：存档修复只过滤了非 dict 的世界书条目，没有归一条目内部的 `order` / `keys` / `constant`；手改或旧版本写入的 `"order": "5"` 会让 `get_active_persona` 与剧场包装配在排序处抛 `TypeError`。现加载时逐条归一（不改条目 id、不截断正文），排序键也改为安全 int（对应全盘复查 P1-1）。
- **`theater_links` 值形状未校验导致面板整体不可用**：映射值被手改成字符串等非对象时，面板上下文每次刷新都在 `.get("story_id")` 处崩溃，连设置页都进不去。现修复阶段只保留挂在现存卡片上、含 `story_id` 的对象值，直达路径推导同样加类型守卫（P1-2）。
- **剧场 `intro.background` 预算被 `scenario` 独占**：原先按「场景 → 世界书 → 话术」先到先得累加字节预算，场景一长，世界书与话术几乎永远进不了背景，与设计文档的映射承诺不符。现场景最多占一半预算，剩余预算在其余素材之间均分、短块用不完的余额自动流向后续块；总字节预算不变（P1-3）。
- **面板删除类薄包装默认 `confirmed=True`**：`delete_card_ui` / `delete_note_ui` / `delete_snippet_ui` 不传 `confirmed` 也会绕过破坏性确认闸口。现默认 `False`，与 AI 入口共用同一道闸口；面板已显式传 `true`，交互不变（P2-4）。
- **面板好感度草稿不感知外部更新**：模型工具改了好感度后面板仍显示旧草稿，点「更新好感度」会把旧值写回。现好感度与摘要草稿都记录起草时的服务端值，仅在该值真的变化时回落到服务端（P2-5）。
- **无关操作丢弃未保存的摘要草稿**：0.2.5 用 `session.updated_at` 判断摘要草稿失效，而备注增删、好感度更新都会刷新这个时间戳——打了一段摘要再加一条备注，草稿就被旧摘要替换。现改为按字段值比对（P2-6）。
- **`create_card` 漏 `post_history_instructions`**：`update_card` 可写该字段而 `create_card` 不能；现已补齐白名单与 schema（P2-7）。
- **入口类型防御缺口**：`list_cards(query=非字符串)` 在 `.lower()` 处崩溃；`theater_stories` 假设剧场返回体为对象。现统一转字符串 / 按空处理（P2-10）。
- **切卡后「进入小剧场」直达动作指向旧剧本**：列表动作的 URL 在注册时固化，`activate_card` / `delete_card` 后不重注册。现两处成功落盘后重新注册（P2-11）。
- **送入失败清理映射后不落盘**：失败路径只清了内存映射，要等下一次成功写盘才生效；现清理后立即落盘并刷新直达动作（P2-12）。
- **V3 PNG `ccv3` 块与带 BOM 的 JSON 无法导入**：PNG 只读 `chara` / `chara_char`，不识别 V3 规范的 `ccv3` 块；JSON 用 strict utf-8 解码，Windows 记事本保存的带 BOM 文件直接失败。现优先读 `ccv3`、缺失时回退 `chara`，三条解码路径均容忍 BOM（P2-13）。
- **`normalize_greetings` 产出空字符串 / 数字开场白**：`[None, 42, "ok"]` 原先归一成 `["", "42", "ok"]`；现只保留非空字符串（P2-9）。
- **面板标签只按英文逗号切分**：输入「猫，傲娇」会整条作为一条标签送入并被白名单丢弃。现面板与后端统一按中英文逗号 / 分号 / 顿号切分，列表元素内部同样切分（P3-14）。
- **面板保存角色卡后表单不同步后端值**：超长文本被截断、标签被清洗后表单仍显示原始输入；现保存成功后用落库值回填表单（P3-16）。

### Changed

- **标签白名单扩展到任意语言**：原白名单只含 ASCII 字母、数字与中日韩统一表意文字，日文假名（ツンデレ）、韩文谚文（츤데레）、带变音符的拉丁字母（café）会被静默丢弃。现按 Unicode 字母 / 数字匹配（先做 NFC 归一），空格、符号、emoji 仍拒绝（P2-8）。
- **原值回写不计入更新**：`update_card_fields` 清洗后与原值相同的字段不再计入 `applied`，也不刷新 `updated_at`；世界书按内容签名比较，忽略每次重建生成的条目 id（P3-21）。
- **剧场关系摘要追加幂等**：同一段文本已作为独立一行存在时不再追加，面板双击 / 重复调用不会堆出重复行（P3-16）。
- **清理死配置**：移除未被引用的 i18n 键（`ui.tab.*`、`status.*`）与 `ruff.toml` 中未启用规则集的 ignore；`entry.send_to_theater.description` 补充 `force` / `confirmed` 语义（P3-17 / P3-22）。

## [0.2.5] - 2026-12-04

### Fixed

- **会话档案草稿切卡串数据（修复上一版未生效项）**：0.2.4 仅把 `useLocalState` 的 key 按角色 id 拆分，但宿主 `useState` 槽位不随 key 重置，初始值只在槽位首次创建时取用，切卡后槽位仍是旧卡草稿，串写问题实际未解决。现草稿连同绑定角色 id、后端快照时间一起存放；切卡或后端被外部更新后，渲染值回落到当前卡档案，避免把旧卡好感 / 摘要写进新卡，也避免剧场追加摘要后被旧草稿覆盖（对应深审 1.1 / 1.7）。
- **重新送入未确认即清游玩记录**：`force` 重新送入会级联删除既有剧本的会话、回执与归档，原先面板按钮无确认、后端也不受 `confirm_destructive` 控制。现后端纳入破坏性操作闸口（未确认拒绝），面板按钮改为带二次确认的 `ActionButton`，文案明示会清除剧本游玩记录且不可恢复（对应深审 1.3）。
- **重新送入导入失败留下陈旧映射**：旧剧本已删而新剧本导入失败时，插件侧仍保留指向已删剧本的旧映射，直达链接落空。现导入失败（含后端返回 `ok=false`）时清理该卡陈旧映射并返回明确错误（对应深审 1.4）。
- **送入剧场写盘异常未转 Err**：映射更新与持久化原先在 `try` 之外，写盘失败抛 `StoreError` 而非返回 `Err`；现纳入 `try/except StoreError` 转为可读错误（对应深审 1.5）。
- **世界书关键词脏值抛异常、更新留半截内存**：`normalize_keys` 遇非可迭代值（如 `keys=123`）迭代抛 `TypeError`；`update_card_fields` 先写文本字段再处理世界书，中途异常会留下半截修改。现 `normalize_keys` 补非可迭代兜底；字段先在本地汇总、归一成功后一次性写回卡片（对应深审 1.6）。
- **摘要超限静默丢弃新内容**：追加摘要后按上限 `[:limit]` 截断，截掉的是尾部新内容；旧摘要占满上限后新摘要存不进去却仍返回成功。现超限时保留尾部（新摘要）、截断头部旧摘要（对应深审 1.8）。
- **存档列表脏元素导致装配 / 搜索崩溃**：存档修复原先只保证 `tags` / `greetings` / `worldbook` 是列表，未过滤元素类型；脏条目在人设装配 `e.get("constant")` 或标签拼接时抛 `AttributeError` / `TypeError`。现修复阶段过滤非字符串标签 / 开场白、非字典世界书条目（对应深审 2.2）。
- **剧场客户端断连异常漏网**：原先只捕 `HTTPError` / `URLError`，读超时、连接重置、远端断开等 `OSError` / `http.client.HTTPException` 会裸异常冒泡。现统一兜底转成 `TheaterClientError`；CSRF token 缓存取 / 清加线程锁，避免并发重复取 token（对应深审 2.1 / 2.4）。

### Changed

- **测试补强**：新增 `test_theater_client.py` 覆盖 `_request` 的 CSRF 403 重试一次、后端 reason 透出、剧本 id URL 编码、断连兜底；补 `normalize_keys` 非可迭代、存档列表元素过滤、force 未确认拒绝、force 导入失败清映射等回归用例。
- **文档**：`UNVERIFIED.md` 标签数更正为五标签；补充 CSRF 重试、重新送入确认与失败清映射尚未在真机面板验证的记录。

## [0.2.4] - 2026-12-04

### Fixed

- **删除操作补二次确认**：面板四处删除（角色卡 / 编辑中卡片 / 档案备注 / 话术）原先写死 `confirmed: true`，点一下即删、不可撤销，`confirm_destructive` 设置对面板无效。现跟随「破坏性操作二次确认」开关，删除前弹窗确认并明确删除对象；后端确认闸口保持不变。
- **会话档案表单切卡串数据**：好感度 / 摘要表单状态原先只在首次渲染取当前角色初始值，切换当前角色后不同步，可能把 A 卡内容写入 B 卡。现表单状态按当前角色 id 分 key，切卡后各自回到该卡初始值。
- **CSRF token 失效后持续 403**：宿主重启而插件进程未重载时，进程级 CSRF token 缓存过期，所有写请求（送入剧场）持续 403、读请求正常且难定位。现写请求遇 403 清空缓存 token、重取一次并重试；剧场基址另支持 `NEKO_THEATER_BASE_URL` 环境变量覆盖，剧本 id 路径 / 查询参数做 URL 编码加固。
- **改卡后剧场旧剧本不同步**：送入剧场遇已存在剧本直接复用，revision 固定 `draft_1`，修改角色卡后再送入仍是旧剧本。现 `send_to_theater` 支持 `force` 重新送入：先删除既有剧本、再按最新角色卡重新导入；面板小剧场页新增「重新送入（同步最新设定）」按钮。
- **脏卡导入抛未捕获异常**：世界书 `order` 为字符串 / 列表 / NaN、`tags` 为数字、`greetings` 为字符串等类型异常时，`int()` / 迭代抛 `ValueError` / `TypeError`，导入以未处理异常失败。现模型层做类型归一（安全 int、标签 / 开场白列表归一、非可迭代兜底），入口兜底 `ValueError` / `TypeError` 转为可读错误；存档修复时过滤 `notes` 里的非 dict 元素，避免删除备注时 `n.get` 崩溃。
- **更新角色卡可把名称清空**：`update_card` 原先没有名称非空校验，清空后列表与剧场标题变空名。现更新时空名保留原卡名，不覆盖。
- **剧场关系摘要整段覆盖手写摘要**：`remember_theater_summary` 原先整段覆盖档案摘要，冲掉用户手写内容。现追加到现有摘要后（重复内容去重），超长按上限截断。
- **`create_card` schema 缺字段**：输入 schema 原先缺 `worldbook` / `greetings`，代码却从参数取这两项，按 schema 调用的客户端传不进。现 schema 补齐对应字段定义。
- **写盘失败内存不回滚**：写路径先改内存再持久化，`_persist` 失败返回错误但内存已被改动，下一次成功写入会把这次失败改动一并落盘。现维护上一次成功落盘的深拷贝快照，写盘失败时内存回滚到快照，保持内存与磁盘一致；导入文件读取改为线程内执行，避免在事件循环里同步读最多 20 MB。
- **剧场直达可能跳到别的角色剧情**：当前卡无剧场映射时，直达路径原先回退到任意一张卡的剧本。现无映射时进选剧页，不再跳错角色。

### Changed

- **文档与代码一致性**：README 标签页数量（五标签）、目录树（补 `theater_pack.py` / `theater_client.py` / `test_theater_pack.py` / `scripts/`）；design.md 更正 i18n 一致性已由 `check_consistency.py` 自动校验并进 CI；guide.md 同步删除确认、摘要追加、重新送入语义。

## [0.2.3] - 2026-12-04

### Fixed

- **会话档案按钮依旧无效（hosted-tsx 面板 id/context 解耦）**：0.2.2 仅把面板 `id` 对齐到 `main`，却把 `context` 与 `@ui.context(id=...)` 保留为 `dashboard`。本机对照实测：动作桥按 `panel:<surface_id>` 校验认 `main`（直调 200），但 hosted-tsx 面板的加载路由会按 `panel:<context>` 查找 surface，`dashboard` 未注册即返回 404 `PLUGIN_UI_SURFACE_NOT_FOUND`；context 数据不下发、面板动作无法绑定，会话档案的好感度 / 摘要 / 备注按钮点击后请求根本到不了插件进程。现清单 `id`、清单 `context`、`@ui.context(id=...)` 三者统一为 `main`，与真机正常 hosted-tsx 插件（id 与 context 同名）对齐；补三者同名的一致性回归测试。
  - 真机闭环验证：reload 后 `contexts collected: ['main']`，`set_affection_ui` / `add_note_ui` / `delete_note_ui` 均到达插件进程并执行成功；空摘要仍由后端业务校验拒绝（"摘要内容不能为空"），属正常规则。

## [0.2.2] - 2026-12-04

### Added

- **小剧场补齐层**：复用宿主原生 `theater-numeric` 独立会话引擎完成角色扮演演绎与记忆隔离；插件侧只做 ST 卡 → v2.2 剧本导入、素材映射、反向读取既有剧本角色、结束关系摘要私有回写。**不改动宿主后端与剧场前端页面**，仅调用剧场既有 HTTP 接口。
  - `theater_pack.py`：纯逻辑装配 Numeric v2.2 包（单起始幕 + 亲近 / 距离双宽松结局、隐藏好感度 metric、常驻世界书与话术并入背景）；`summarize_story` 从既有剧本抽取标题与角色身份供面板回显。
  - `theater_client.py`：标准库 urllib 同步客户端，空 `ProxyHandler({})` 绕系统代理；CSRF token 从 `page_config` 取并缓存，写请求带 `X-CSRF-Token` 与同源 `Origin` / `Referer`；覆盖 stories / memory / import / delete / start / resume / input / end / active / session 既有接口。
  - 仓库层增补 `theater_links`（`card_id ↔ {story_id, title, updated_at}`）送入映射；删除角色卡时同步清理对应映射。
  - 三个仅面板动作入口（不挂 `@llm_tool`）：`send_to_theater`（送入剧场）、`theater_stories`（反向读取既有剧本与角色）、`remember_theater_summary`（摘要私有回写）；面板新增「小剧场」标签页；中英 i18n 补齐。
- **直达小剧场入口**：头部列表动作以 `url + same_tab` 注册，由宿主前端在当前窗口整页导航到剧场页；面板「小剧场」标签页另提供「进入小剧场」按钮，经 hosted 消息桥在宿主窗口打开；上下文下发 `theater_url`，送入剧本后直达目标带上对应 `story_id`。

### Fixed

- **面板动作被 surface 拒绝、点击无反应**：面板 surface id 误用 `dashboard`，宿主动作校验按 `panel:main` 归属查找导致 `PLUGIN_UI_SURFACE_NOT_FOUND`，会话档案的好感度 / 摘要 / 备注等按钮收不到后端入口。本轮先把面板 id 对齐宿主惯例 `main`（context 解耦的判断后被 0.2.3 推翻）。
- **面板数组 / 对象空值兜底**：角色卡、备注、世界书、话术等列表读取补 `?? []` / 判空，消除 `Cannot read properties of undefined (reading 'length')` 告警隐患。
- **剧场包作者提示字段超后端 384 token 上限**：背景、猫娘身份、`role_overlay`、开场摘要在长素材下会被后端编译器拒绝（`actor_prompt_field_too_large`）。现按 UTF-8 字节预算 320 在完整字符边界截断，背景逐条累加预算（首块超预算截断、后续块超预算跳过）；新增超长素材不超预算的回归测试。

## [0.2.1] - 2026-12-03

### Fixed

- **严重：重启后角色库读成空并覆盖旧存档。** 真实 SDK 的 `store.get` / `store.set` 返回 Result 对象（`is_ok()` / `value`），而 0.2.0 把返回值当原值直接喂给仓库层，`_repair` 判定非字典后按空库启动；之后任何一次写入都会用空库覆盖磁盘上的旧存档。现按 Result 契约解包（兼容 `is_ok()` 与 `ok` 两种形态），并新增写入保护：
  - 读取失败、状态格式异常、宿主未提供 store 时，标记为「不可信」并**拒绝所有写操作**，错误信息直接说明原因；读入口（列出 / 导出）保持可用，便于抢救数据。
  - `store.set` 失败会作为 `Err` 返回给调用方，不再静默吞掉。
  - 写入口统一走 `_check_writable()`（启用 + 持久化可信），避免内存态与磁盘态分叉后仍显示"保存成功"。
- **严重：11 个面板按钮无入口、点击无反应。** `@ui.action` 装饰的方法没有叠加 `@plugin_entry`，宿主注册入口依赖 `@plugin_entry` 写入的事件元数据，因此这些方法从未被注册。现全部按官方顺序叠加（`@ui.action` 在上、`@plugin_entry(kind="action")` 在下、id 一致），补齐 22 个 i18n 键。
- **测试假 SDK 失真**：原 `FakeStore.get/set` 直接返回原值，与真实 SDK 不符，导致上述数据丢失缺陷在 48 项测试全绿的情况下漏检。现假 store 返回与真实 SDK 一致的 Result 形态，并新增 6 项回归测试（重启读回、读失败拒写且旧存档原样保留、状态格式异常拒写、写失败报错、无 store 拒写、装饰器叠加静态校验）。
- **一致性脚本**新增 AST 级装饰器契约检查：`@ui.action` 必须叠加 `@plugin_entry` 且 id 一致；`@ui.context` 的 id 必须被某个 `[[plugin.ui.panel]]` 引用；入口 id 唯一且形态合法。

## [0.2.0] - 2026-12-03

### Added

- 转型为 N.E.K.O 原生 Python 插件（`neko_tavern`）：`plugin.toml` 清单、`@plugin_entry` 入口、`@ui.context` 面板上下文与 `@ui.action` 面板动作。
- 角色卡模型：描述 / 性格 / 场景 / 开场白 / 示例对话 / 附加系统提示 / 标签 / 备选开场白 / 世界书条目；字段定界、标签白名单、长度与数量上限。
- 会话档案：按角色卡保存好感度（-100 ~ 100）、摘要、备注（标签 / 置顶）。
- 人设装配：描述 → 性格 → 场景 → 常驻世界书条目 →（可选）示例对话；返回人设文本、系统提示、世界书条目与开场白。
- 快捷话术：绑定角色卡或全局，可增删。
- SillyTavern 卡组导入：V1 扁平卡、V2/V3 `data` 包裹卡、PNG `chara` 内嵌卡；世界书 dict / list 条目兼容；不兼容字段进入 `meta.skipped_fields`。
- Hosted-TSX 面板：角色卡 / 会话档案 / 话术 / 设置四标签页。
- 配置项：总开关、破坏性操作确认、是否纳入常驻世界书 / 示例对话、卡片 / 备注 / 话术数量上限。
- 纯标准库持久化（`self.store` 单一 `state` 键），设置读 `self.config`、写回 `self.config.update`。
- 测试：模型纯逻辑、仓库 CRUD / 上限 / 解绑、卡组导入、插件层链路与面板动作；假 SDK 注入，无第三方运行时依赖。
- 内置 zh-CN / en 国际化字典；`ruff` 与 `pytest` 配置；GitHub Actions 校验工作流。

### Fixed / Changed（0.2.0 发版前复查）

- **面板保存覆盖问题**：原面板表单始终携带当前角色 id，导致存在激活卡时永远只能覆盖、无法再新建。现区分「新建（清空表单）」与「载入当前角色到表单 → 保存修改」两种模式；面板新建 / 导入成功后自动设为当前角色。
- **摘要入口缺失**：新增 `set_session_summary` 入口与 `set_summary_ui` 面板动作，面板会话档案页可编辑摘要。
- **持久化容错**：`TavernStore` 启动修复现在会丢弃非对象 / 无 id / 重复 id 的损坏条目，修正字段类型，清理指向不存在卡片的激活引用，并把失效绑定的话术降级为全局。
- **删卡时话术处理**：由「删除绑定话术」改为「降级为全局话术」，避免静默丢失用户内容。
- **ST 卡组导入**：base64 内嵌卡兼容带换行的编码；世界书中标记禁用（`enabled: false` / `disable: true`）的条目自动跳过并计入 `meta.worldbook_disabled`；单文件读取上限 20 MB；`card_json` 与 `file_path` 均缺失时给出明确错误。
- **入口参数校验**：`update_card` / `delete_card` / `delete_session_note` / `delete_snippet` 缺 id 时返回「必须指定…」而不是「不存在：」；`create_snippet` 绑定不存在的卡片时拒绝；备注 / 摘要 / 话术正文为空时拒绝。
- **设置写回**：`save_settings` 对越界 / 非法值忽略单项（与启动加载一致），无有效变更时不写配置；写回加 `timeout=5.0`。
- **i18n 接线与校验**：所有 `@plugin_entry` 名称 / 描述与 `@ui.action` 标签改为 `tr()` 引用；一致性脚本新增「代码引用键必须存在于每个语言文件」与「每个入口必须引用对应 i18n 键」两项检查，并修复了原 `flatten()` 从不收集键、导致键集合比对空转的缺陷。
- **面板**：话术列表显示归属（角色名 / 全局）并提供「保存为全局话术」开关；导入支持文件绝对路径；好感度改为 number 输入；删除按钮文案明确为「删除这张卡」。
- **CI**：Release 工作流仅在 tag 推送时创建 GitHub Release。

### 说明

- 本仓库早期曾按 SillyTavern 浏览器扩展形态发布过 v0.1.0 / v0.1.1（旧 JS/CSS 产物）；本次起以 N.E.K.O 插件契约为准，旧 ST 扩展代码已移除。
- 本插件首个对外版本取 **0.2.0**，以避开远端已占用的旧 ST v0.1.0 / v0.1.1 标签；与早期 ST 扩展无版本继承关系。
