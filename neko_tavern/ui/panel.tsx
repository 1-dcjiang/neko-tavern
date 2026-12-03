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
  StatCard,
  ActionButton,
  Field,
  Alert,
  Select,
  EmptyState,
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
  status: { ready: boolean; enabled: boolean }
}

const TABS = [
  { value: "cards", label: "角色卡" },
  { value: "session", label: "会话档案" },
  { value: "snippets", label: "话术" },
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

function fallbackAction(id: string): HostedAction {
  return { id, call: async () => {} } as HostedAction
}

export default function Panel(props: PluginSurfaceProps<State>) {
  const { state, actions } = props

  const [cachedActions, setCachedActions] = useLocalState("ca", () => [] as HostedAction[])
  if (actions.length > 0 && actions.length !== cachedActions.length) {
    setCachedActions(actions)
  }
  const effectiveActions = cachedActions.length > 0 ? cachedActions : actions

  const findAction = (id: string): HostedAction | undefined =>
    effectiveActions.find((a: HostedAction) => a.id === id)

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

  // 会话档案表单
  const [noteText, setNoteText] = useLocalState("f_note", () => "")
  const [noteTag, setNoteTag] = useLocalState("f_notetag", () => "")
  const [affection, setAffection] = useLocalState("f_aff", () => Number(active?.session?.affection ?? 0))
  const [summary, setSummary] = useLocalState("f_summary", () => active?.session?.summary ?? "")

  // 话术表单
  const [snLabel, setSnLabel] = useLocalState("f_snlabel", () => "")
  const [snText, setSnText] = useLocalState("f_sntext", () => "")
  const [snGlobal, setSnGlobal] = useLocalState("f_snglobal", () => false)

  // 设置表单
  const [cfgEnabled, setCfgEnabled] = useLocalState("c_enabled", () => state.config?.enabled ?? true)
  const [cfgConfirm, setCfgConfirm] = useLocalState("c_confirm", () => state.config?.confirm_destructive ?? true)
  const [cfgWorld, setCfgWorld] = useLocalState("c_world", () => state.config?.include_worldbook_in_persona ?? true)
  const [cfgExample, setCfgExample] = useLocalState("c_example", () => state.config?.include_example_in_persona ?? false)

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
      tags: tagsText.split(",").map((s: string) => s.trim()).filter(Boolean),
    },
  }

  const cardName = (id: string | null) => {
    if (!id) return "全局"
    return state.cards.find((c) => c.id === id)?.name ?? id
  }

  return (
    <Page title="酒馆伙伴" subtitle="角色卡 · 会话档案 · 快捷话术">
      <Section>
        <Field label="面板">
          <Select
            value={tab}
            onChange={(v: string) => setTab(v)}
            options={TABS}
          />
        </Field>
      </Section>

      {tab === "cards" && (
        <Grid>
          <Card title="角色卡列表">
            <Stack>
              {state.cards.length === 0 && (
                <EmptyState icon="folder" title="还没有角色卡" description="先在右侧新建一张，或导入酒馆角色卡。" />
              )}
              {state.cards.map((c) => (
                <Field key={c.id} label={`${c.name} · 好感 ${c.affection}`}>
                  <Stack>
                    <Text color="muted">
                      {(c.tags ?? []).join(", ") || "无标签"} · 备注 {c.note_count} · 世界书 {c.worldbook_count}
                    </Text>
                    <ActionButton
                      action={activateCard ?? fallbackAction("activate_card_ui")}
                      values={{ card_id: c.id }}
                    >
                      {state.active_card_id === c.id ? "当前角色" : "设为当前"}
                    </ActionButton>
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
              <ActionButton
                action={saveCard ?? fallbackAction("save_card")}
                values={cardPayload}
                tone="primary"
              >
                {loadedFor ? "保存修改" : "新建并设为当前角色"}
              </ActionButton>
              {loadedFor && (
                <ActionButton
                  action={deleteCard ?? fallbackAction("delete_card_ui")}
                  values={{ card_id: loadedFor, confirmed: true }}
                >
                  删除这张卡
                </ActionButton>
              )}
              <Divider />
              <Field label="导入酒馆卡：粘贴 JSON 文本">
                <Textarea value={importJson} onChange={(v: string) => setImportJson(v)} />
              </Field>
              <Field label="或填写 .json / .png 文件的绝对路径">
                <Input value={importPath} onChange={(v: string) => setImportPath(v)} />
              </Field>
              <ActionButton
                action={importCard ?? fallbackAction("import_card")}
                values={{ card_json: importJson, file_path: importPath }}
              >
                导入酒馆卡（自动设为当前角色）
              </ActionButton>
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
                <StatCard title="好感度" value={active.session.affection} />
                <StatCard title="备注数" value={active.session.notes.length} />
                <StatCard title="世界书条目" value={active.worldbook.length} />
              </Grid>
              <Field label="好感度（-100 ~ 100）">
                <Input
                  type="number"
                  value={affection}
                  onChange={(v: number) => setAffection(Number(v))}
                  min={-100}
                  max={100}
                  step={1}
                />
              </Field>
              <ActionButton
                action={setAffectionAct ?? fallbackAction("set_affection_ui")}
                values={{ value: Number(affection) || 0, card_id: active.id }}
              >
                更新好感度
              </ActionButton>
              <Divider />
              <Field label="档案摘要（当前关系阶段与剧情进展）">
                <Textarea value={summary} onChange={(v: string) => setSummary(v)} />
              </Field>
              <ActionButton
                action={setSummaryAct ?? fallbackAction("set_summary_ui")}
                values={{ summary, card_id: active.id }}
              >
                保存摘要
              </ActionButton>
              <Divider />
              <Field label="备注内容">
                <Textarea value={noteText} onChange={(v: string) => setNoteText(v)} />
              </Field>
              <Field label="备注标签">
                <Input value={noteTag} onChange={(v: string) => setNoteTag(v)} />
              </Field>
              <ActionButton
                action={addNote ?? fallbackAction("add_note_ui")}
                values={{ text: noteText, tag: noteTag, card_id: active.id }}
              >
                加入备注
              </ActionButton>
              {active.session.notes.length === 0 && (
                <Text color="muted">暂无备注。</Text>
              )}
              {active.session.notes.map((n) => (
                <Field key={n.id} label={n.tag || "备注"}>
                  <Stack>
                    <Text>{n.text}</Text>
                    <ActionButton
                      action={deleteNote ?? fallbackAction("delete_note_ui")}
                      values={{ note_id: n.id, card_id: active.id, confirmed: true }}
                    >
                      删除备注
                    </ActionButton>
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
            <ActionButton
              action={saveSnippet ?? fallbackAction("save_snippet_ui")}
              values={{
                label: snLabel,
                snippet: snText,
                card_id: snGlobal || !active ? "" : active.id,
              }}
              tone="primary"
            >
              保存话术
            </ActionButton>
            <Divider />
            {state.snippets.length === 0 && (
              <Text color="muted">暂无话术片段。</Text>
            )}
            {state.snippets.map((s) => (
              <Field key={s.id} label={`${s.label} · ${cardName(s.card_id)}`}>
                <Stack>
                  <Text color="secondary">{s.snippet}</Text>
                  <ActionButton
                    action={deleteSnippet ?? fallbackAction("delete_snippet_ui")}
                    values={{ snippet_id: s.id, confirmed: true }}
                  >
                    删除话术
                  </ActionButton>
                </Stack>
              </Field>
            ))}
          </Stack>
        </Card>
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
            <Alert variant="info" title="提示">
              对话仍走 N.E.K.O 宿主通道；本插件只管理角色卡、档案与人设装配，不另起模型后端。
              数量上限（角色卡 / 每卡备注 / 话术）当前在配置文件 plugin.toml 的 [settings] 中调整。
            </Alert>
            <ActionButton
              action={saveSettings ?? fallbackAction("save_settings")}
              values={{
                config: {
                  enabled: cfgEnabled,
                  confirm_destructive: cfgConfirm,
                  include_worldbook_in_persona: cfgWorld,
                  include_example_in_persona: cfgExample,
                },
              }}
              tone="primary"
            >
              保存设置
            </ActionButton>
          </Stack>
        </Card>
      )}
    </Page>
  )
}
