import {
  Page,
  Card,
  Section,
  Stack,
  Grid,
  Text,
  Divider,
  Switch,
  Input,
  Textarea,
  Select,
  StatCard,
  Field,
  Alert,
  Inline,
  EmptyState,
  FileDownload,
  useLocalState,
} from "@neko/plugin-ui"
import type { HostedAction, PluginSurfaceProps } from "@neko/plugin-ui"

type Brief = {
  id: string
  name: string
  tags: string[]
  source: string
  affection: number
  note_count: number
  worldbook_count: number
}

type Note = {
  id: string
  text: string
  tag: string
  pinned: boolean
  created_at: number
}

type Card = {
  id: string
  name: string
  description: string
  personality: string
  scenario: string
  first_mes: string
  mes_example: string
  system_prompt: string
  tags: string[]
  greetings: string[]
  worldbook: { id: string; keys: string[]; content: string; comment: string; constant: boolean; order: number }[]
  session: { affection: number; summary: string; notes: Note[]; updated_at: number }
}

type Snippet = {
  id: string
  label: string
  snippet: string
  card_id: string | null
}

type State = {
  config: {
    enabled: boolean
    confirm_destructive: boolean
    include_worldbook_in_persona: boolean
    include_example_in_persona: boolean
    max_cards: number
    max_notes_per_card: number
    max_snippets: number
  }
  active_card_id: string | null
  cards: Brief[]
  active: Card | null
  snippets: Snippet[]
  theater_links: { card_id: string; story_id: string; title: string; updated_at: number }[]
  theater_url: string
  status: { ready: boolean; enabled: boolean }
}

type TheaterStory = {
  story_id: string
  title: string
  author: string
  memory_only: boolean
  background: string
  catgirl_identity: string
  player_identity: string
}

type CastInfo = {
  supported: boolean
  enabled: boolean
  characterId: string
  characters: { character_id: string; name: string }[]
}

const TABS = [
  { value: "cards", label: "角色卡" },
  { value: "session", label: "会话档案" },
  { value: "snippets", label: "话术" },
  { value: "theater", label: "小剧场" },
  { value: "settings", label: "设置" },
]

// 次级操作用原生按钮（官方参考 §9 写法），主操作走 ActionButton
const secondaryBtn = {
  padding: "4px 10px",
  borderRadius: 6,
  border: "1px solid #d4d4d8",
  background: "#fafafa",
  cursor: "pointer",
  fontSize: 12,
}

const primaryBtn = {
  padding: "8px 14px",
  borderRadius: 8,
  border: "1px solid #2563eb",
  background: "#2563eb",
  color: "#ffffff",
  cursor: "pointer",
  fontSize: 13,
  fontWeight: 600,
}

const tabBtn = {
  padding: "6px 14px",
  borderRadius: 8,
  border: "1px solid #d4d4d8",
  background: "#fafafa",
  cursor: "pointer",
  fontSize: 13,
  color: "#52525b",
}

const tabBtnActive = {
  ...tabBtn,
  background: "#2563eb",
  borderColor: "#2563eb",
  color: "#ffffff",
  fontWeight: 600,
}

// 宿主在插件刚加载完的数秒里可能还没把 entry 注册表发布出去，此时面板手里
// 已有的 action 一旦调用就会被后端以 404「is not a plugin entry」拒绝。这类失败是
// 瞬时的（entry 随后就会注册上），直接退避重试即可，不该让用户看到控件错误。
// 冷启动注册表异步刷新窗口可能持续数秒，退避要覆盖到这个量级；非「未就绪」错误
// （参数错误、后端执行失败等）不重试，立即抛出。
const ACTION_RETRY_DELAYS = [200, 500, 1000, 2000, 4000]

function isActionNotReady(err: unknown): boolean {
  const msg = String((err as Error)?.message ?? err ?? "")
  return /not a plugin entry|PLUGIN_UI_ACTION_NOT_FOUND|ACTION_NOT_FOUND|尚未就绪|未注册/i.test(msg)
}

function fallbackAction(id: string): HostedAction {
  return {
    id,
    call: async () => {
      throw new Error("插件还在加载，请稍等片刻再点一次")
    },
  } as HostedAction
}

export default function Panel(props: PluginSurfaceProps<State>) {
  const { state, actions } = props

  const [cachedActions, setCachedActions] = useLocalState("ca", () => [] as HostedAction[])
  if (actions.length > 0 && actions.length !== cachedActions.length) {
    setCachedActions(actions)
  }
  const effectiveActions = cachedActions.length > 0 ? cachedActions : actions

  // 统一调用出口：按钮包装路径与直连 api.call 路径都走这里，共享同一套未就绪退避重试。
  const callAction = async (actionId: string, args?: Record<string, unknown>) => {
    let lastError: unknown
    for (let attempt = 0; attempt <= ACTION_RETRY_DELAYS.length; attempt += 1) {
      try {
        return await props.api.call(actionId, args)
      } catch (err) {
        lastError = err
        if (!isActionNotReady(err) || attempt === ACTION_RETRY_DELAYS.length) throw err
        await new Promise((resolve) => setTimeout(resolve, ACTION_RETRY_DELAYS[attempt]))
      }
    }
    throw lastError
  }

  // 宿主桥接自己抛的是浏览器英文异常（它的 postMessage 抛 DOMException 就是这种），
  // 直接摊在面板上既看不懂，也会让人误以为数据没保存。统一翻成能照着做的中文。
  const describeBridgeError = (err: unknown): string => {
    const raw = String((err as Error)?.message ?? err ?? "").trim()
    if (/could not be cloned/i.test(raw)) {
      return "宿主桥接没能转交这次数据（浏览器无法复制面板里的对象）。动作可能已经保存，请重载面板后核对。"
    }
    if (/Hosted surface request timed out/i.test(raw)) {
      return "宿主长时间没有回应（桥接超时）。动作可能已经保存，请重载面板后核对。"
    }
    return raw
  }

  // 刷新宿主上下文只是锦上添花：动作已经落库，刷新失败绝不能把「保存成功」显示成失败。
  // 返回空串＝刷新成功；否则返回一句可直接展示的告警，由调用方决定挂到哪个提示位。
  const refreshPanel = async (): Promise<string> => {
    try {
      await props.api.refresh()
      return ""
    } catch (err) {
      return describeBridgeError(err) || "面板刷新失败，可重载面板后核对结果。"
    }
  }

  const retryAction = (action: HostedAction): HostedAction => {
    const flag = "__nekoRetryWrapped"
    if ((action as unknown as Record<string, unknown>)[flag]) return action
    return {
      ...action,
      call: (...args: unknown[]) => callAction(action.id, args?.[0] as Record<string, unknown> | undefined),
      [flag]: true,
    } as HostedAction
  }

  const findAction = (id: string): HostedAction | undefined => {
    const found = effectiveActions.find((a: HostedAction) => a.id === id)
    return found ? retryAction(found) : undefined
  }

  // 宿主 ActionButton 只直连 api.call，不经过 callAction 的「未就绪退避重试」：插件刚加载
  // 的数秒里删除 / 保存 / 送入都会 404 且无法原地重试。这里统一自绘动作按钮，一律走 callAction，
  // 并把失败原因显示在按钮下方，用户可以再点一次（不用重载面板）。
  // 忙碌状态按 slot 收成集合：删一张卡时，不能让列表里每一行的删除按钮都显示「处理中…」；
  // 错误提示同理按行 id 分槽，失败原因才不会同时挂在所有行上。
  const [btnBusy, setBtnBusy] = useLocalState("btn_busy", () => [] as string[])
  const [btnError, setBtnError] = useLocalState("btn_err", () => ({ slot: "", msg: "" }))
  const actionBtn = (
    slot: string,
    action: HostedAction | undefined,
    values: Record<string, unknown>,
    label: string,
    opts: { tone?: string; onResult?: (res: any) => void } = {},
  ) => {
    const busy = btnBusy.includes(slot)
    const run = async () => {
      if (busy) return
      setBtnBusy((prev: string[]) => (prev.includes(slot) ? prev : [...prev, slot]))
      setBtnError(() => ({ slot: "", msg: "" }))
      try {
        const res = await callAction(action?.id ?? slot, values)
        // 宿主 ActionButton 调完 api.call 会自己 api.refresh()；自绘按钮必须补上这一步。
        // 少了它，后端已经落库、列表 / 表单还是旧的，用户会重复点（多出导入卡、备注、话术），
        // 「载入当前角色到表单」再保存还会把刚写的内容覆盖回旧值。
        const refreshWarn = await refreshPanel()
        opts.onResult?.(res)
        // 刷新失败不改变「动作成功」的结论，只提醒列表可能还是旧的。
        if (refreshWarn) setBtnError(() => ({ slot, msg: refreshWarn }))
      } catch (err) {
        setBtnError(() => ({
          slot,
          msg: describeBridgeError(err) || "调用失败，请再点一次",
        }))
      } finally {
        setBtnBusy((prev: string[]) => prev.filter((item: string) => item !== slot))
      }
    }
    return (
      <span style={{ display: "inline-flex", flexDirection: "column", gap: 4 }}>
        <button
          type="button"
          disabled={busy}
          style={opts.tone === "primary" ? primaryBtn : secondaryBtn}
          onClick={run}
        >
          {busy ? "处理中…" : label}
        </button>
        {btnError.slot === slot && btnError.msg ? (
          <Text color="secondary">{btnError.msg}</Text>
        ) : null}
      </span>
    )
  }

  const [tab, setTab] = useLocalState("tab", () => "cards")

  const active = state.active

  // ── 角色卡表单：loadedFor 为表单当前承载的卡片 id；"" 表示新建 ──────────
  const [loadedFor, setLoadedFor] = useLocalState("lf", () => active?.id ?? "")
  const [name, setName] = useLocalState("f_name", () => active?.name ?? "")
  const [description, setDescription] = useLocalState("f_desc", () => active?.description ?? "")
  const [personality, setPersonality] = useLocalState("f_pers", () => active?.personality ?? "")
  const [scenario, setScenario] = useLocalState("f_scn", () => active?.scenario ?? "")
  const [firstMes, setFirstMes] = useLocalState("f_first", () => active?.first_mes ?? "")
  const [mesExample, setMesExample] = useLocalState("f_ex", () => active?.mes_example ?? "")
  const [systemPrompt, setSystemPrompt] = useLocalState("f_sys", () => active?.system_prompt ?? "")
  const [tagsText, setTagsText] = useLocalState("f_tags", () => (active?.tags ?? []).join(", "))
  const [importJson, setImportJson] = useLocalState("f_import", () => "")
  const [importPath, setImportPath] = useLocalState("f_ipath", () => "")

  const clearForm = () => {
    setLoadedFor("")
    setName("")
    setDescription("")
    setPersonality("")
    setScenario("")
    setFirstMes("")
    setMesExample("")
    setSystemPrompt("")
    setTagsText("")
  }

  const loadActiveIntoForm = () => {
    if (!active) return
    setLoadedFor(active.id)
    setName(active.name)
    setDescription(active.description)
    setPersonality(active.personality)
    setScenario(active.scenario)
    setFirstMes(active.first_mes)
    setMesExample(active.mes_example)
    setSystemPrompt(active.system_prompt)
    setTagsText((active.tags ?? []).join(", "))
  }

  // 会话档案表单：useLocalState 的 useState 槽位不随 key 重置，单纯换 key 仍会残留旧卡草稿。
  // 草稿连同绑定角色 id、起草时的服务端值（base）一起存：切卡或该字段被外部（模型工具 / 剧场回写）
  // 改动后，渲染值回落当前卡档案；而备注增删、好感度更新等不相关操作不会误伤未保存的摘要草稿。
  const serverAffection = Number(active?.session?.affection ?? 0)
  const serverSummary = active?.session?.summary ?? ""
  const activeKey = active?.id ?? ""
  // 备注与剧场摘要没有可比对的服务端值，只绑定角色 id：切卡后渲染值为空，不会把 A 卡的草稿写进 B 卡。
  const [noteDraft, setNoteDraft] = useLocalState("f_note_draft", () => ({ cardId: activeKey, text: "", tag: "" }))
  // 好感度草稿按字符串承载：数字输入框输入「-」的中间态是空串，转成 0 回填会把负号吃掉。
  const [affDraft, setAffDraft] = useLocalState("f_aff_draft", () => ({
    cardId: activeKey,
    value: String(serverAffection),
    base: serverAffection,
  }))
  const [sumDraft, setSumDraft] = useLocalState("f_sum_draft", () => ({
    cardId: activeKey,
    value: serverSummary,
    base: serverSummary,
  }))

  const affStale = affDraft.cardId !== activeKey || affDraft.base !== serverAffection
  const sumStale = sumDraft.cardId !== activeKey || sumDraft.base !== serverSummary
  const affectionText = affStale ? String(serverAffection) : affDraft.value
  const summary = sumStale ? serverSummary : sumDraft.value
  const noteText = noteDraft.cardId === activeKey ? noteDraft.text : ""
  const noteTag = noteDraft.cardId === activeKey ? noteDraft.tag : ""
  const setAffection = (v: string) =>
    setAffDraft(() => ({ cardId: activeKey, value: v, base: serverAffection }))
  const setSummary = (v: string) =>
    setSumDraft(() => ({ cardId: activeKey, value: v, base: serverSummary }))
  const setNoteText = (v: string) => setNoteDraft(() => ({ cardId: activeKey, text: v, tag: noteTag }))
  const setNoteTag = (v: string) => setNoteDraft(() => ({ cardId: activeKey, text: noteText, tag: v }))

  // 话术表单
  const [snLabel, setSnLabel] = useLocalState("f_snlabel", () => "")
  const [snText, setSnText] = useLocalState("f_sntext", () => "")
  const [snGlobal, setSnGlobal] = useLocalState("f_snglobal", () => false)

  // 设置表单
  const [cfgEnabled, setCfgEnabled] = useLocalState("c_enabled", () => state.config?.enabled ?? true)
  const [cfgConfirm, setCfgConfirm] = useLocalState("c_confirm", () => state.config?.confirm_destructive ?? true)
  // confirm_destructive 开关仍作用于后端确认闸口；前端破坏性按钮不再走宿主确认弹窗，直接带 confirmed=true 调用。
  const [cfgWorld, setCfgWorld] = useLocalState("c_world", () => state.config?.include_worldbook_in_persona ?? true)
  const [cfgExample, setCfgExample] = useLocalState("c_example", () => state.config?.include_example_in_persona ?? false)
  const [theaterStories, setTheaterStories] = useLocalState("th_stories", () => [] as TheaterStory[])
  const [theaterMsg, setTheaterMsg] = useLocalState("th_msg", () => "")
  const [cardMsg, setCardMsg] = useLocalState("card_msg", () => "")
  const [exportedDir, setExportedDir] = useLocalState("exp_dir", () => "")
  const [exportedFile, setExportedFile] = useLocalState("exp_file", () => "")
  const [theaterSummaryDraft, setTheaterSummaryDraft] = useLocalState("th_summary", () => ({ cardId: activeKey, value: "" }))
  const theaterSummary = theaterSummaryDraft.cardId === activeKey ? theaterSummaryDraft.value : ""
  const [theaterPickedId, setTheaterPickedId] = useLocalState("th_picked", () => active?.id ?? "")
  // 登台角色：宿主「指定已安装角色登台」开关的只读投影，null 表示还没读过
  const [castInfo, setCastInfo] = useLocalState("th_cast", () => null as CastInfo | null)
  const [castMsg, setCastMsg] = useLocalState("th_cast_msg", () => "")
  // 登台设置写入：面板显式提交 enabled + 所选角色（宿主唯一一处被插件改动的剧场设置）
  const [castPick, setCastPick] = useLocalState("th_cast_pick", () => "")
  const [castGuideMsg, setCastGuideMsg] = useLocalState("th_cast_guide_msg", () => "")
  // 剧场剧本按哪个角色读取：空串表示跟随当前角色
  const [theaterReadCharacter, setTheaterReadCharacter] = useLocalState("th_read_char", () => "")
  // 这次读取用的是「跟随当前角色」还是「指定角色」；null 表示宿主返回体没标注（旧宿主）
  const [theaterReadCurrent, setTheaterReadCurrent] = useLocalState(
    "th_read_current",
    () => true as boolean | null,
  )
  // 宿主记忆库是否可用（memory_available）：false 时读不到记忆摘要，面板要说清楚
  const [theaterMemoryAvailable, setTheaterMemoryAvailable] = useLocalState(
    "th_mem_avail",
    () => true as boolean | null,
  )
  // 上次读取剧本时实际用的角色 id：回显「按指定角色读取」用它，而不是下拉框的当前值
  const [theaterReadUsed, setTheaterReadUsed] = useLocalState("th_read_used", () => "")
  // 面板主动切卡（设为当前 / 删除当前卡）时丢弃旧卡草稿：草稿绑定的 cardId 置空，
  // 之后无论切到哪张卡都回落服务端值，避免切回原卡时旧草稿「复活」被误保存。
  const resetSessionDrafts = () => {
    setAffDraft(() => ({ cardId: "", value: String(serverAffection), base: serverAffection }))
    setSumDraft(() => ({ cardId: "", value: serverSummary, base: serverSummary }))
    setNoteDraft(() => ({ cardId: "", text: "", tag: "" }))
    setTheaterSummaryDraft(() => ({ cardId: "", value: "" }))
  }

  const saveCard = findAction("save_card")
  const importCard = findAction("import_card")
  const activateCard = findAction("activate_card_ui")
  const deleteCard = findAction("delete_card_ui")
  const addNote = findAction("add_note_ui")
  const deleteNote = findAction("delete_note_ui")
  const setAffectionAct = findAction("set_affection_ui")
  const setSummaryAct = findAction("set_summary_ui")
  const saveSnippet = findAction("save_snippet_ui")
  const deleteSnippet = findAction("delete_snippet_ui")
  const sendToTheater = findAction("send_to_theater")
  const theaterStoriesAct = findAction("theater_stories")
  const rememberSummaryAct = findAction("remember_theater_summary")
  const importTheaterStoryAct = findAction("import_theater_story")
  const castOptionsAct = findAction("theater_cast_options")
  const castApplyAct = findAction("theater_set_cast")
  const exportCardAct = findAction("export_card")
  const saveSettings = findAction("save_settings")

  const cardPayload = {
    card: {
      card_id: loadedFor,
      name,
      description,
      personality,
      scenario,
      first_mes: firstMes,
      mes_example: mesExample,
      system_prompt: systemPrompt,
      // 与后端 normalize_tags 共用一套分隔符（中英文逗号 / 分号 / 顿号），
      // 否则“猫，傲娇”会被当成一条标签送进去、整条被白名单丢弃。
      tags: tagsText.split(/[,，;；、]/).map((s: string) => s.trim()).filter(Boolean),
    },
  }

  const cardName = (id: string | null) => {
    if (!id) return "全局"
    return state.cards.find((c) => c.id === id)?.name ?? id
  }

  // 送入剧场的目标角色卡：面板内显式选择；所选卡不存在（已删除/换卡）时回退当前激活角色。
  const theaterOptions = (state.cards ?? []).map((c) => ({ value: c.id, label: c.name }))
  const theaterTargetId = theaterOptions.some((o) => o.value === theaterPickedId)
    ? theaterPickedId
    : (active?.id ?? "")
  // 送入剧场的卡名，以及宿主已安装角色里的同名项：决定「卡面角色能不能本人登台」
  const theaterTargetName = (state.cards ?? []).find((c) => c.id === theaterTargetId)?.name ?? ""
  const castSameName = (castInfo?.characters ?? []).find((c) => c.name === theaterTargetName)
  // 下拉框回显值与真实状态对齐：值不在候选里就回退。否则浏览器会把「值不在选项内」渲染成第一项、
  // 内部状态却停在旧值——「应用」写的是没显示出来的角色，或永远提示「请先选择」。
  const castRoster = castInfo?.characters ?? []
  const castFallback = castRoster.some((c) => c.character_id === (castInfo?.characterId ?? ""))
    ? (castInfo?.characterId ?? "")
    : (castRoster[0]?.character_id ?? "")
  const castPickValue = castRoster.some((c) => c.character_id === castPick) ? castPick : castFallback
  // 同理：按角色读取的下拉只在「值仍是候选」时回显所选角色，否则回到「跟随当前角色」，
  // 避免关掉登台开关后内部还留着已失效的角色 id（之后每次读取都 409，只能重载面板）。
  const readValue =
    theaterReadCharacter === "" || castRoster.some((c) => c.character_id === theaterReadCharacter)
      ? theaterReadCharacter
      : ""
  // 宿主「可登台名单」不含当前登台角色。按当前角色读到的剧本身份就是当前角色的名字
  // （格式「名字，身份主体」），卡名与之对得上，说明本人已经在登台，不该提示「去装同名角色」。
  const currentCastIdentity =
    theaterReadCurrent === true
      ? (theaterStories.find((s) => (s.catgirl_identity ?? "").trim() !== "")?.catgirl_identity ?? "").trim()
      : ""
  const targetIsCurrentCast =
    !!currentCastIdentity &&
    (currentCastIdentity === theaterTargetName ||
      currentCastIdentity.startsWith(`${theaterTargetName}，`))

  // characterId 省略时按当前下拉值读；关闭登台后必须显式传空串，
  // 否则这次渲染的闭包里还留着刚失效的角色 B，读出来直接 409。
  const loadTheaterStories = async (characterId?: string) => {
    setTheaterMsg("")
    if (!theaterStoriesAct) {
      setTheaterMsg("操作未注册，请重载插件后重试")
      return
    }
    const target = characterId === undefined ? readValue : characterId
    try {
      const res = await callAction("theater_stories", { character_id: target })
      // 宿主桥接回包形状：{ plugin_id, action_id, result: { stories, character_id } }；
      // 兼容旧扁平 / Ok.value 未拆包两种历史形状，逐级回退。
      const result = res?.result ?? res?.value ?? res
      const stories = result?.stories ?? res?.stories ?? []
      setTheaterStories(Array.isArray(stories) ? stories : [])
      // 宿主在新返回体里标明这次是否走的「当前角色」路径；旧宿主没有该字段时记 null（未标注），
      // 不要伪造成「按当前角色」，否则面板会把「缺字段」显示成确定结论。
      const currentFlag = result?.current_character
      setTheaterReadCurrent(currentFlag === true ? true : currentFlag === false ? false : null)
      const memoryFlag = result?.memory_available
      setTheaterMemoryAvailable(memoryFlag === false ? false : memoryFlag === true ? true : null)
      setTheaterReadUsed(target)
    } catch (err) {
      setTheaterMsg(describeBridgeError(err) || "读取剧场剧本失败")
    }
  }

  const rememberTheaterSummary = async () => {
    setTheaterMsg("")
    if (!rememberSummaryAct) {
      setTheaterMsg("操作未注册，请重载插件后重试")
      return
    }
    const summary = theaterSummary.trim()
    if (!summary) {
      setTheaterMsg("摘要内容不能为空")
      return
    }
    try {
      await callAction("remember_theater_summary", { card_id: active?.id ?? "", summary })
      // 摘要已追加到私有档案：不刷新的话，之后在档案页点「保存摘要」会用旧值把刚追加的盖掉。
      const refreshWarn = await refreshPanel()
      setTheaterSummaryDraft(() => ({ cardId: activeKey, value: "" }))
      setTheaterMsg(
        refreshWarn ? `关系摘要已保存到私有档案。（${refreshWarn}）` : "关系摘要已保存到私有档案。",
      )
    } catch (err) {
      setTheaterMsg(describeBridgeError(err) || "保存摘要失败")
    }
  }

  const importStoryToCard = async (story: TheaterStory) => {
    setTheaterMsg("")
    if (!importTheaterStoryAct) {
      setTheaterMsg("操作未注册，请重载插件后重试")
      return
    }
    try {
      // 与读取同源：按「上次真正用来读名单的角色」导入，否则 B 的剧本会落到当前角色上
      // （B 的仅记忆剧本被报不存在、带占位符名字的剧本用当前角色名字建卡）。
      const res = await callAction("import_theater_story", {
        story_id: story.story_id,
        character_id: theaterReadUsed,
      })
      const result = res?.result ?? res?.value ?? res
      const reused = result?.reused === true
      // 后端为避开用户自建卡而另建新卡时会回一句说明，优先显示它。
      const note = typeof result?.note === "string" ? result.note : ""
      const refreshWarn = await refreshPanel()
      const done = note || (reused ? "已更新已有角色卡。" : "已导入为新角色卡。")
      setTheaterMsg(refreshWarn ? `${done}（${refreshWarn}）` : done)
    } catch (err) {
      setTheaterMsg(describeBridgeError(err) || "导入剧场剧本失败")
    }
  }

  const exportCardToJson = async (cardId: string) => {
    setCardMsg("")
    if (!exportCardAct) {
      setCardMsg("操作未注册，请重载插件后重试")
      return
    }
    try {
      const res = await callAction("export_card", { card_id: cardId })
      const dirPath = res?.result?.dir_path ?? res?.dir_path ?? ""
      const fileName = res?.result?.file_name ?? res?.file_name ?? ""
      if (!dirPath) throw new Error("未返回导出目录路径")
      setExportedDir(dirPath)
      setExportedFile(fileName)
      setCardMsg(`已保存角色卡 JSON${fileName ? `：${fileName}` : ""}，点下方入口可直接打开所在文件夹。`)
    } catch (err) {
      setCardMsg(describeBridgeError(err) || "导出角色卡失败")
    }
  }

  const loadCastOptions = async () => {
    setCastMsg("")
    if (!castOptionsAct) {
      setCastMsg("操作未注册，请重载插件后重试")
      return
    }
    try {
      const res = await callAction("theater_cast_options", {})
      // 与剧场剧本同款回包形状：优先 result 层，再回退扁平 / value。
      const result = res?.result ?? res?.value ?? res
      const characters = Array.isArray(result?.characters) ? result.characters : []
      setCastInfo(() => ({
        supported: result?.supported !== false,
        enabled: result?.enabled === true,
        characterId: String(result?.character_id ?? ""),
        characters,
      }))
    } catch (err) {
      setCastMsg(describeBridgeError(err) || "读取登台角色失败")
    }
  }

  const castName = (id: string) =>
    castInfo?.characters.find((c) => c.character_id === id)?.name ?? (id || "—")

  // 写入登台设置：返回一句结果文案，由调用方决定显示在哪张卡片里
  const applyCast = async (enabled: boolean, pick?: string): Promise<string> => {
    if (!castApplyAct) return "操作未注册，请重载插件后重试"
    // 开启但不带角色是宿主的合法中间态：开关关闭时名单为空，只有先写这条才能读到候选，
    // 否则面板永远拿不到名单、也永远开不了开关（死锁）。
    if (enabled && pick === undefined && !castPickValue) {
      // 还没读到名单就发空角色：宿主开关若本来开着并选了人，这一发会把选择清空。
      return "先点「读取登台角色」拿到名单并选一个角色；只想先打开开关，请用「开启开关（先不选角色）」。"
    }
    const target = enabled ? (pick ?? castPickValue) : ""
    try {
      const res = await callAction("theater_set_cast", { enabled, character_id: target })
      const result = res?.result ?? res?.value ?? res
      if (result?.supported === false) {
        return "当前宿主版本还不支持写入登台设置，升级本体小剧场后再试。"
      }
      // 以宿主回执为准（关闭时宿主会把角色清空），不沿用请求参数。
      const applied = enabled ? String(result?.character_id ?? target) : ""
      setCastPick(() => applied)
      if (!enabled) setTheaterReadCharacter("")
      await loadCastOptions()
      // 关闭时按「跟随当前角色」重读：沿用旧 readValue 会继续按刚失效的角色 B 读，直接 409。
      await loadTheaterStories(enabled ? undefined : "")
      if (!enabled) return "已关闭「指定已安装角色登台」，剧场回到跟随当前角色。"
      if (!applied) {
        return "已开启「指定已安装角色登台」开关（暂未指定角色）：点「读取登台角色」拿到名单后再选人。"
      }
      return `已在宿主小剧场设「${castName(applied)}」登台。`
    } catch (err) {
      return describeBridgeError(err) || "写入登台设置失败"
    }
  }

  const applyCastFromCard = async (enabled: boolean, pick?: string) => {
    setCastMsg("")
    setCastMsg(await applyCast(enabled, pick))
  }

  const applyCastFromGuide = async (id: string) => {
    setCastGuideMsg("")
    setCastGuideMsg(await applyCast(true, id))
  }

  return (
    <Page title="酒馆伙伴" subtitle="角色卡 · 会话档案 · 快捷话术">
      <Section>
        <Inline gap={8} wrap>
          {TABS.map((t) => (
            <button
              key={t.value}
              type="button"
              style={tab === t.value ? tabBtnActive : tabBtn}
              onClick={() => setTab(t.value)}
            >
              {t.label}
            </button>
          ))}
        </Inline>
      </Section>

      {tab === "cards" && (
        <Grid>
          <Card title="角色卡列表">
            <Stack>
              {cardMsg && <Alert tone="info">{cardMsg}</Alert>}
              {exportedDir && (
                <Inline gap={8} wrap>
                  <FileDownload path={exportedDir} label="打开导出文件夹" tone="primary" />
                  {exportedFile && <Text color="muted">{exportedFile}</Text>}
                </Inline>
              )}
              {(state.cards ?? []).length === 0 && (
                <EmptyState icon="folder" title="还没有角色卡" description="先在右侧新建一张，或导入酒馆角色卡。" />
              )}
              {(state.cards ?? []).map((c) => (
                <Field key={c.id} label={`${c.name} · 好感 ${c.affection}`}>
                  <Stack>
                    <Text color="muted">
                      {(c.tags ?? []).join(", ") || "无标签"} · 备注 {c.note_count} · 世界书 {c.worldbook_count}
                    </Text>
                    <Inline gap={2} wrap>
                      {actionBtn(
                        `cards.activate:${c.id}`,
                        activateCard ?? fallbackAction("activate_card_ui"),
                        { card_id: c.id },
                        state.active_card_id === c.id ? "当前角色" : "设为当前",
                        {
                          // 只在当前角色真的变化时丢弃草稿；重复点「当前角色」不动未保存内容
                          onResult: () => {
                            if (c.id !== state.active_card_id) resetSessionDrafts()
                          },
                        },
                      )}
                      {actionBtn(
                        `cards.delete:${c.id}`,
                        deleteCard ?? fallbackAction("delete_card_ui"),
                        { card_id: c.id, confirmed: true },
                        "删除",
                        {
                          onResult: () => {
                            // 删掉的正是表单正在编辑的卡：清空表单，否则「保存修改」会报角色卡不存在。
                            if (loadedFor === c.id) clearForm()
                            // 删掉当前角色会自动切到别的卡：会话档案草稿随之丢弃，避免切回时复活
                            if (c.id === state.active_card_id) resetSessionDrafts()
                          },
                        },
                      )}
                      <button
                        type="button"
                        style={secondaryBtn}
                        onClick={() => exportCardToJson(c.id)}
                      >
                        导出 JSON
                      </button>
                    </Inline>
                  </Stack>
                </Field>
              ))}
            </Stack>
          </Card>

          <Card title={loadedFor ? `编辑角色卡：${name || "(未命名)"}` : "新建角色卡"}>
            <Stack>
              <Field label="表单">
                <Stack>
                  <Text color="muted">
                    {loadedFor
                      ? "保存会覆盖这张卡；要建新卡请先点「新建（清空表单）」。"
                      : "保存会在列表新增一张，并自动设为当前角色。"}
                  </Text>
                  <button type="button" style={secondaryBtn} onClick={clearForm}>
                    ＋ 新建（清空表单）
                  </button>
                  <button
                    type="button"
                    style={secondaryBtn}
                    onClick={loadActiveIntoForm}
                    disabled={!active}
                  >
                    ↺ 载入当前角色到表单
                  </button>
                </Stack>
              </Field>
              <Divider />
              <Field label="角色名">
                <Input value={name} onChange={(v: string) => setName(v)} />
              </Field>
              <Field label="角色描述 / 核心设定">
                <Textarea value={description} onChange={(v: string) => setDescription(v)} />
              </Field>
              <Field label="性格概述">
                <Input value={personality} onChange={(v: string) => setPersonality(v)} />
              </Field>
              <Field label="场景 / 世界观">
                <Textarea value={scenario} onChange={(v: string) => setScenario(v)} />
              </Field>
              <Field label="开场白">
                <Textarea value={firstMes} onChange={(v: string) => setFirstMes(v)} />
              </Field>
              <Field label="示例对话">
                <Textarea value={mesExample} onChange={(v: string) => setMesExample(v)} />
              </Field>
              <Field label="附加系统提示">
                <Textarea value={systemPrompt} onChange={(v: string) => setSystemPrompt(v)} />
              </Field>
              <Field label="标签（逗号分隔）">
                <Input value={tagsText} onChange={(v: string) => setTagsText(v)} />
              </Field>
              {actionBtn(
                "form.save",
                saveCard ?? fallbackAction("save_card"),
                cardPayload,
                loadedFor ? "保存修改" : "新建并设为当前角色",
                {
                  tone: "primary",
                  onResult: (res: any) => {
                    const c = res?.result?.card ?? res?.value?.card ?? res?.card
                    if (c?.id) {
                      // 用后端落库值回填表单：超长文本被截断 / 标签被清洗后，表单与存档保持一致，
                      // 避免表单残留未落库的内容、再次保存时又被当作"修改"。
                      setLoadedFor(c.id)
                      if (c.name) setName(c.name)
                      if (typeof c.description === "string") setDescription(c.description)
                      if (typeof c.personality === "string") setPersonality(c.personality)
                      if (typeof c.scenario === "string") setScenario(c.scenario)
                      if (typeof c.first_mes === "string") setFirstMes(c.first_mes)
                      if (typeof c.mes_example === "string") setMesExample(c.mes_example)
                      if (typeof c.system_prompt === "string") setSystemPrompt(c.system_prompt)
                      if (Array.isArray(c.tags)) setTagsText(c.tags.join(", "))
                    }
                  },
                },
              )}
              {loadedFor && actionBtn(
                "form.delete",
                deleteCard ?? fallbackAction("delete_card_ui"),
                { card_id: loadedFor, confirmed: true },
                "删除这张卡",
                { onResult: () => clearForm() },
              )}
              <Divider />
              <Field label="导入酒馆卡：粘贴 JSON 文本">
                <Textarea value={importJson} onChange={(v: string) => setImportJson(v)} />
              </Field>
              <Field label="或填写 .json / .png 文件的绝对路径">
                <Input value={importPath} onChange={(v: string) => setImportPath(v)} />
              </Field>
              {actionBtn(
                "form.import",
                importCard ?? fallbackAction("import_card"),
                { card_json: importJson, file_path: importPath },
                "导入酒馆卡（自动设为当前角色）",
                {
                  // 建卡会按上限截断文本、丢弃超出的世界书条目，后端把这些损失写进 meta.warnings；
                  // 面板不显示就等于静默截断（审核两次提到这条）。
                  onResult: (res: any) => {
                    const meta = res?.result?.meta ?? res?.value?.meta ?? res?.meta
                    const warnings = Array.isArray(meta?.warnings) ? meta.warnings : []
                    if (warnings.length === 0) return
                    setCardMsg(`导入已完成，但内容有损失：${warnings.join("；")}`)
                  },
                },
              )}
            </Stack>
          </Card>
        </Grid>
      )}

      {tab === "session" && (
        <Card title={active ? `会话档案：${active.name}` : "会话档案"}>
          {!active ? (
            <EmptyState icon="settings" title="未激活角色卡" description="先在角色卡页选择并激活一张角色卡。" />
          ) : (
            <Stack>
              <Grid>
                <StatCard label="好感度" value={active.session.affection} />
                <StatCard label="备注数" value={(active.session.notes ?? []).length} />
                <StatCard label="世界书条目" value={(active.worldbook ?? []).length} />
              </Grid>
              <Field label="好感度（-100 ~ 100）">
                <Input value={affectionText} onChange={(v: string) => setAffection(v)} />
              </Field>
              {actionBtn(
                "session.affection",
                setAffectionAct ?? fallbackAction("set_affection_ui"),
                { value: Number(affectionText) || 0, card_id: active.id },
                "更新好感度",
              )}
              <Divider />
              <Field label="档案摘要（当前关系阶段与剧情进展）">
                <Textarea value={summary} onChange={(v: string) => setSummary(v)} />
              </Field>
              {actionBtn(
                "session.summary",
                setSummaryAct ?? fallbackAction("set_summary_ui"),
                { summary, card_id: active.id },
                "保存摘要",
              )}
              <Divider />
              <Field label="备注内容">
                <Textarea value={noteText} onChange={(v: string) => setNoteText(v)} />
              </Field>
              <Field label="备注标签">
                <Input value={noteTag} onChange={(v: string) => setNoteTag(v)} />
              </Field>
              {actionBtn(
                "session.note_add",
                addNote ?? fallbackAction("add_note_ui"),
                { text: noteText, tag: noteTag, card_id: active.id },
                "加入备注",
              )}
              {(active.session.notes ?? []).length === 0 && (
                <Text color="muted">暂无备注。</Text>
              )}
              {(active.session.notes ?? []).map((n) => (
                <Field key={n.id} label={n.tag || "备注"}>
                  <Stack>
                    <Text>{n.text}</Text>
                    {actionBtn(
                      `session.note_del:${n.id}`,
                      deleteNote ?? fallbackAction("delete_note_ui"),
                      { note_id: n.id, card_id: active.id, confirmed: true },
                      "删除备注",
                    )}
                  </Stack>
                </Field>
              ))}
            </Stack>
          )}
        </Card>
      )}

      {tab === "snippets" && (
        <Card title="快捷话术">
          <Stack>
            <Field label="话术标签">
              <Input value={snLabel} onChange={(v: string) => setSnLabel(v)} />
            </Field>
            <Field label="话术正文">
              <Textarea value={snText} onChange={(v: string) => setSnText(v)} />
            </Field>
            <Field label="保存为全局话术（不绑定当前角色）">
              <Switch checked={snGlobal} onChange={(v: boolean) => setSnGlobal(v)} />
            </Field>
            {actionBtn(
              "snippets.save",
              saveSnippet ?? fallbackAction("save_snippet_ui"),
              {
                label: snLabel,
                snippet: snText,
                card_id: snGlobal || !active ? "" : active.id,
              },
              "保存话术",
              { tone: "primary" },
            )}
            <Divider />
            {(state.snippets ?? []).length === 0 && (
              <Text color="muted">暂无话术片段。</Text>
            )}
            {(state.snippets ?? []).map((s) => (
              <Field key={s.id} label={`${s.label} · ${cardName(s.card_id)}`}>
                <Stack>
                  <Text color="secondary">{s.snippet}</Text>
                  {actionBtn(
                    `snippets.delete:${s.id}`,
                    deleteSnippet ?? fallbackAction("delete_snippet_ui"),
                    { snippet_id: s.id, confirmed: true },
                    "删除话术",
                  )}
                </Stack>
              </Field>
            ))}
          </Stack>
        </Card>
      )}

      {tab === "theater" && (
        <Grid>
          <Card title="送入小剧场">
            <Stack>
              <Field label="要送入小剧场的角色卡">
                <Select
                  value={theaterTargetId}
                  onChange={(v: string) => setTheaterPickedId(v)}
                  options={theaterOptions}
                />
              </Field>
              <Text color="muted">
                把所选角色卡转为原生小剧场剧本并导入；演绎流程、会话历史与记忆隔离由剧场原生引擎保证，不写入宿主本体记忆。
              </Text>
              {state.theater_url && (
                <FileDownload href={state.theater_url} label="进入小剧场" tone="primary" />
              )}
              <Inline gap={2} wrap>
                {actionBtn(
                  "theater.send",
                  sendToTheater ?? fallbackAction("send_to_theater"),
                  { card_id: theaterTargetId },
                  "送入小剧场",
                  {
                    tone: "primary",
                    onResult: () => {
                      loadTheaterStories()
                      loadCastOptions()
                    },
                  },
                )}
                {actionBtn(
                  "theater.resend",
                  sendToTheater ?? fallbackAction("send_to_theater"),
                  { card_id: theaterTargetId, force: true, confirmed: true },
                  "重新送入（同步最新设定）",
                  {
                    onResult: () => {
                      loadTheaterStories()
                      loadCastOptions()
                    },
                  },
                )}
              </Inline>
              <Field label="谁登台演绎">
                <Stack>
                  <Text color="muted">
                    默认跟随当前角色：卡面人设作为叠加设定交给当前登台角色演绎。若想让卡面角色本人登台，宿主里需要有同名已安装角色，并开启「指定已安装角色登台」。
                  </Text>
                  {!castInfo && (
                    <Inline gap={2} wrap>
                      <button type="button" style={secondaryBtn} onClick={loadCastOptions}>
                        检查宿主有没有同名角色
                      </button>
                    </Inline>
                  )}
                  {castInfo && castSameName && (
                    <Stack>
                      <Text color="muted">
                        宿主已安装同名角色「{castSameName.name}」，可直接设为登台角色。
                      </Text>
                      <Inline gap={2} wrap>
                        <button
                          type="button"
                          style={secondaryBtn}
                          onClick={() => applyCastFromGuide(castSameName.character_id)}
                        >
                          让「{castSameName.name}」登台
                        </button>
                      </Inline>
                    </Stack>
                  )}
                  {castInfo && !castSameName && !castInfo.enabled && (
                    <Text color="muted">
                      「指定已安装角色登台」当前关闭，宿主此时不返回名单，所以这里还看不出有没有同名角色：先到下面「登台角色（原生剧场）」卡片开启开关、读取名单。
                    </Text>
                  )}
                  {castInfo && !castSameName && castInfo.enabled && targetIsCurrentCast && (
                    <Text color="muted">
                      「{theaterTargetName}」就是当前登台角色：宿主可登台名单本就不含当前角色，所以这里查不到它，本人已经按当前角色登台演绎。
                    </Text>
                  )}
                  {castInfo && !castSameName && castInfo.enabled && !targetIsCurrentCast && (
                    <Text color="muted">
                      宿主可登台名单里没有「{theaterTargetName || "当前角色"}」（该名单不含当前登台角色）：可能名字不完全一致，或宿主里还没装同名角色；仍按叠加设定演绎。要让本人登台，先在 N.E.K.O 里安装同名角色，再回到本页点「读取登台角色」后设置。
                    </Text>
                  )}
                  {castGuideMsg && <Alert tone="info">{castGuideMsg}</Alert>}
                </Stack>
              </Field>
              <Divider />
              <Field label="演绎后关系摘要（存回私有档案，不进本体记忆）">
                <Textarea
                  value={theaterSummary}
                  onChange={(v: string) => setTheaterSummaryDraft(() => ({ cardId: activeKey, value: v }))}
                />
              </Field>
              <Inline gap={2} wrap>
                <button type="button" style={secondaryBtn} onClick={rememberTheaterSummary}>
                  保存关系摘要
                </button>
              </Inline>
              {theaterMsg && <Alert tone="info">{theaterMsg}</Alert>}
              {state.theater_links && state.theater_links.length > 0 && (
                <Field label="已送入的角色">
                  <Stack>
                    {state.theater_links.map((link) => (
                      <Text key={`${link.card_id}:${link.story_id}`} color="muted">
                        {[
                          cardName(link.card_id),
                          // 剧本标题默认取卡名，与卡名重复时只显示一次，别写成「星野汐 · 星野汐」
                          link.title && link.title !== cardName(link.card_id) ? link.title : "",
                          `剧本 ${link.story_id}`,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </Text>
                    ))}
                  </Stack>
                </Field>
              )}
            </Stack>
          </Card>

          <Card title="剧场已有剧本">
            <Stack>
              <Text color="muted">
                读取原生小剧场里已安装的剧本及其角色身份（只读，不改动剧场）。选非当前角色时，需要宿主已开启「指定已安装角色登台」。
              </Text>
              <Field label="按哪个角色读取">
                <Select
                  value={readValue}
                  onChange={(v: string) => setTheaterReadCharacter(v)}
                  options={[
                    { value: "", label: "跟随当前角色" },
                    ...castRoster.map((c) => ({ value: c.character_id, label: c.name })),
                  ]}
                />
              </Field>
              <Inline gap={2} wrap>
                <button type="button" style={secondaryBtn} onClick={loadTheaterStories}>
                  读取剧场剧本
                </button>
              </Inline>
              {theaterStories.length === 0 && (
                <EmptyState icon="folder" title="暂无剧本" description="读取后在此列出小剧场已有剧本与角色身份。" />
              )}
              {theaterStories.map((story) => (
                <Field key={story.story_id} label={story.title || story.story_id}>
                  <Stack>
                    <Text color="muted">角色：{story.catgirl_identity || "—"}</Text>
                    <Text color="muted">玩家：{story.player_identity || "—"}</Text>
                    {story.memory_only && <Text color="muted">仅记忆摘要（剧本包未安装）</Text>}
                    <button
                      type="button"
                      style={secondaryBtn}
                      onClick={() => importStoryToCard(story)}
                    >
                      导入到插件卡
                    </button>
                  </Stack>
                </Field>
              ))}
              {theaterStories.length > 0 && (
                <Text color="muted">
                  {theaterReadCurrent === null
                    ? "本次读取的返回体没有标注角色口径（旧宿主）：剧本身份按当前角色投影。"
                    : theaterReadCurrent
                      ? "本次按当前角色读取剧本与记忆摘要。"
                      : `本次按指定角色读取：${castName(theaterReadUsed)}`}
                </Text>
              )}
              {theaterStories.length > 0 && theaterMemoryAvailable === false && (
                <Text color="muted">
                  宿主记忆库当前不可用（memory_available=false）：只能读到剧本包身份，记忆摘要缺失。
                </Text>
              )}
            </Stack>
          </Card>

          <Card title="登台角色（原生剧场）">
            <Stack>
              <Text color="muted">
                宿主小剧场支持「指定已安装角色登台」：开关打开后，剧本可由所选角色演绎；默认关闭，跟随当前角色。这里的写入只改这一项剧场设置（宿主 cast_options.json），不动本体记忆与其它配置。
              </Text>
              <Inline gap={2} wrap>
                <button type="button" style={secondaryBtn} onClick={loadCastOptions}>
                  读取登台角色
                </button>
              </Inline>
              <Field label="设为登台角色">
                <Select
                  value={castPickValue}
                  onChange={(v: string) => setCastPick(v)}
                  options={castRoster.map((c) => ({
                    value: c.character_id,
                    label: c.name,
                  }))}
                />
              </Field>
              <Inline gap={2} wrap>
                <button
                  type="button"
                  style={secondaryBtn}
                  disabled={!castPickValue}
                  onClick={() => applyCastFromCard(true)}
                >
                  应用（开启登台）
                </button>
                {castInfo && castInfo.supported !== false && !castInfo.enabled && (
                  <button type="button" style={secondaryBtn} onClick={() => applyCastFromCard(true, "")}>
                    开启开关（先不选角色）
                  </button>
                )}
                <button type="button" style={secondaryBtn} onClick={() => applyCastFromCard(false)}>
                  关闭登台（跟随当前角色）
                </button>
              </Inline>
              {castMsg && <Alert tone="info">{castMsg}</Alert>}
              {castInfo && !castInfo.supported && (
                <Text color="muted">当前宿主版本还没有这个能力，升级本体小剧场后即可使用。</Text>
              )}
              {castInfo && castInfo.supported && !castInfo.enabled && (
                <Text color="muted">未开启：跟随当前角色登台。</Text>
              )}
              {castInfo && castInfo.supported && castInfo.enabled && !castInfo.characterId && (
                <Text color="muted">已开启：尚未在剧场页选择演出角色。</Text>
              )}
              {castInfo && castInfo.supported && castInfo.enabled && castInfo.characterId && (
                <Field label="当前登台角色">
                  <Text color="muted">{castName(castInfo.characterId)}</Text>
                </Field>
              )}
              {castInfo && castInfo.supported && castInfo.characters.length > 0 && (
                <Field label="可登台角色">
                  <Stack>
                    {castInfo.characters.map((c) => (
                      <Text key={c.character_id} color="muted">
                        {c.name}
                      </Text>
                    ))}
                  </Stack>
                </Field>
              )}
              {castInfo && castInfo.supported && !castInfo.enabled && (
                <Text color="muted">
                  开关关闭时宿主不返回可登台名单（这是宿主行为，不代表没装角色）：先点「读取登台角色」确认当前开关状态，再点「开启开关（先不选角色）」把开关打开，然后再读一次名单就能选人。
                </Text>
              )}
              {castInfo && castInfo.supported && castInfo.enabled && castInfo.characters.length === 0 && (
                <Text color="muted">
                  开关已开启，但宿主里没有其它已安装角色可登台（名单不含当前角色）。
                </Text>
              )}
            </Stack>
          </Card>
        </Grid>
      )}

      {tab === "settings" && (
        <Card title="设置">
          <Stack>
            <Field label="启用插件">
              <Switch checked={cfgEnabled} onChange={(v: boolean) => setCfgEnabled(v)} />
            </Field>
            <Field label="破坏性操作二次确认">
              <Switch checked={cfgConfirm} onChange={(v: boolean) => setCfgConfirm(v)} />
            </Field>
            <Field label="人设纳入常驻世界书">
              <Switch checked={cfgWorld} onChange={(v: boolean) => setCfgWorld(v)} />
            </Field>
            <Field label="人设纳入示例对话">
              <Switch checked={cfgExample} onChange={(v: boolean) => setCfgExample(v)} />
            </Field>
            <Alert tone="info">
              对话仍走 N.E.K.O 宿主通道；本插件只管理角色卡、档案与人设装配，不另起模型后端。
              数量上限（角色卡 / 每卡备注 / 话术）当前在配置文件 plugin.toml 的 [settings] 中调整。
            </Alert>
            {actionBtn(
              "settings.save",
              saveSettings ?? fallbackAction("save_settings"),
              {
                config: {
                  enabled: cfgEnabled,
                  confirm_destructive: cfgConfirm,
                  include_worldbook_in_persona: cfgWorld,
                  include_example_in_persona: cfgExample,
                },
              },
              "保存设置",
              { tone: "primary" },
            )}
          </Stack>
        </Card>
      )}
    </Page>
  )
}
