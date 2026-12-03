/**
 * Toolbox — SillyTavern multi-tab extension.
 *
 * Copyright (C) 2026 1-dcjiang
 * Licensed under the GNU AGPL-3.0 license; see LICENSE for details.
 *
 * 原生 JavaScript + CSS，无构建步骤。面板包含：
 * - 记忆条目：本地记录、搜索、固定、删除与 JSON 导出；
 * - 角色 / 世界书概览：读取当前 ST 上下文里可用的角色与条目；
 * - 聊天辅助：快捷回复与当前对话统计。
 */

(() => {
const EXTENSION_NAME = 'Toolbox';
const SETTINGS_KEY = 'SillyTavernToolbox';

const MAX_MEMORY_TEXT = 5000;
const MAX_SNIPPET = 1000;
const MAX_TAG = 30;
const PANEL_WIDTH_MIN = 300;
const PANEL_WIDTH_MAX = 480;
const LANGUAGE_OPTIONS = ['auto', 'zh-CN', 'en'];

const DEFAULT_SETTINGS = Object.freeze({
  compactMode: false,
  debugMode: false,
  panelWidth: 360,
  confirmDestructive: true,
  language: 'auto',
});

const DEFAULT_STATE = Object.freeze({
  settings: { ...DEFAULT_SETTINGS },
  memories: [],
  quickReplies: [],
});

const I18N = {
  'zh-CN': {
    subtitle: '多标签工具箱',
    memory: '记忆',
    library: '角色 / 世界书',
    tools: '聊天辅助',
    add: '添加',
    search: '搜索标签或内容…',
    tag: '标签',
    source: '来源',
    text: '记忆内容',
    pinned: '已固定',
    delete: '删除',
    export: '导出 JSON',
    clearAll: '清空全部',
    emptyMemory: '还没有记忆条目。先记录一条偏好、事实或约定。',
    characterCount: '角色数量',
    worldInfoCount: '世界书条目',
    noContext: '当前无法读取角色或世界书上下文。',
    quickReply: '快捷回复',
    replyLabel: '名称',
    replySnippet: '发送内容',
    addReply: '添加回复',
    emptyReply: '还没有快捷回复。',
    chatStats: '当前对话统计',
    messageCount: '消息总数',
    userCount: '用户消息',
    assistantCount: '角色消息',
    roughTokens: '粗略 Token 估算',
    compact: '紧凑模式',
    debug: '调试日志',
    width: '面板宽度',
    confirmDelete: '删除前确认',
    confirmMemoryDelete: '确定删除这条记忆吗？',
    confirmClearAll: '确定清空全部记忆吗？此操作不可撤销。',
    sourceUser: '用户',
    sourceAssistant: '角色',
    sourceCharacter: '角色卡',
    sourceScript: '脚本',
    close: '关闭',
    language: '语言',
    auto: '自动',
  },
  en: {
    subtitle: 'Multi-tab toolbox',
    memory: 'Memory',
    library: 'Characters / World Info',
    tools: 'Chat tools',
    add: 'Add',
    search: 'Search tags or content…',
    tag: 'Tag',
    source: 'Source',
    text: 'Memory text',
    pinned: 'Pinned',
    delete: 'Delete',
    export: 'Export JSON',
    clearAll: 'Clear all',
    emptyMemory: 'No memory entries yet. Record a preference, fact, or agreement first.',
    characterCount: 'Characters',
    worldInfoCount: 'World Info entries',
    noContext: 'Character or World Info context is unavailable right now.',
    quickReply: 'Quick replies',
    replyLabel: 'Label',
    replySnippet: 'Message',
    addReply: 'Add reply',
    emptyReply: 'No quick replies yet.',
    chatStats: 'Current chat stats',
    messageCount: 'Messages',
    userCount: 'User messages',
    assistantCount: 'Character messages',
    roughTokens: 'Rough token estimate',
    compact: 'Compact mode',
    debug: 'Debug log',
    width: 'Panel width',
    confirmDelete: 'Confirm destructive actions',
    confirmMemoryDelete: 'Delete this memory?',
    confirmClearAll: 'Delete all memories? This cannot be undone.',
    sourceUser: 'User',
    sourceAssistant: 'Character',
    sourceCharacter: 'Character card',
    sourceScript: 'Script',
    close: 'Close',
    language: 'Language',
    auto: 'Auto',
  },
};

let state = cloneState(DEFAULT_STATE);
let panelCreated = false;
let activeTabId = 'memory';

const TABS = [
  { id: 'memory', icon: '🧠', labelKey: 'memory' },
  { id: 'library', icon: '📚', labelKey: 'library' },
  { id: 'tools', icon: '🛠️', labelKey: 'tools' },
];

function cloneState(source) {
  return {
    settings: { ...source.settings },
    memories: source.memories.map((item) => ({ ...item })),
    quickReplies: source.quickReplies.map((item) => ({ ...item })),
  };
}

function getContext() {
  if (typeof SillyTavern === 'undefined' || typeof SillyTavern.getContext !== 'function') {
    return null;
  }
  try {
    return SillyTavern.getContext();
  } catch (error) {
    console.warn(`${EXTENSION_NAME}: getContext() failed`, error);
    return null;
  }
}

function mergeSettings(stored, defaults) {
  const base = { ...defaults };
  if (stored && typeof stored === 'object') {
    for (const key of Object.keys(base)) {
      if (Object.prototype.hasOwnProperty.call(stored, key)) {
        base[key] = stored[key];
      }
    }
  }
  return base;
}

function clampPanelWidth(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return DEFAULT_SETTINGS.panelWidth;
  const stepped = Math.round(n / 10) * 10;
  return Math.min(PANEL_WIDTH_MAX, Math.max(PANEL_WIDTH_MIN, stepped));
}

function normalizeSettings(stored) {
  const base = mergeSettings(stored?.settings, DEFAULT_SETTINGS);
  const language = LANGUAGE_OPTIONS.includes(base.language) ? base.language : 'auto';
  return {
    compactMode: Boolean(base.compactMode),
    debugMode: Boolean(base.debugMode),
    panelWidth: clampPanelWidth(base.panelWidth),
    confirmDestructive: base.confirmDestructive === undefined ? true : Boolean(base.confirmDestructive),
    language,
  };
}

function normalizeMemoryEntry(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const text = sanitizeText(raw.text, MAX_MEMORY_TEXT);
  if (!text) return null;
  return {
    id: typeof raw.id === 'string' && raw.id ? raw.id : uid(),
    text,
    tag: sanitizeText(raw.tag, MAX_TAG),
    source: sanitizeText(raw.source, MAX_TAG) || 'user',
    createdAt: Number(raw.createdAt) || Date.now(),
    updatedAt: Number(raw.updatedAt) || Date.now(),
    pinned: Boolean(raw.pinned),
  };
}

function normalizeQuickReply(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const label = sanitizeText(raw.label, MAX_TAG);
  const snippet = sanitizeText(raw.snippet, MAX_SNIPPET);
  if (!label || !snippet) return null;
  return {
    id: typeof raw.id === 'string' && raw.id ? raw.id : uid(),
    label,
    snippet,
    createdAt: Number(raw.createdAt) || Date.now(),
  };
}

function sanitizeText(value, limit = MAX_MEMORY_TEXT) {
  const text = String(value ?? '').replace(/\s+/g, ' ').trim();
  return text.slice(0, limit);
}

function uid() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `id-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function loadState() {
  const context = getContext();
  const stored = context?.extensionSettings?.[SETTINGS_KEY];
  const memories = Array.isArray(stored?.memories)
    ? stored.memories.map(normalizeMemoryEntry).filter(Boolean)
    : [];
  const quickReplies = Array.isArray(stored?.quickReplies)
    ? stored.quickReplies.map(normalizeQuickReply).filter(Boolean)
    : [];
  state = {
    settings: normalizeSettings(stored),
    memories,
    quickReplies,
  };
}

function persist() {
  const context = getContext();
  if (!context?.extensionSettings) return;
  context.extensionSettings[SETTINGS_KEY] = {
    settings: { ...state.settings },
    memories: state.memories.map((item) => ({ ...item })),
    quickReplies: state.quickReplies.map((item) => ({ ...item })),
  };
  if (typeof context.saveSettingsDebounced === 'function') {
    context.saveSettingsDebounced();
  }
}

function debugLog(...args) {
  if (state.settings.debugMode) {
    console.log(`[${EXTENSION_NAME}]`, ...args);
  }
}

function detectLanguage() {
  const chosen = state.settings.language;
  if (chosen && chosen !== 'auto') return chosen;
  const navigatorLanguage = typeof navigator !== 'undefined' ? navigator.language : 'en';
  return navigatorLanguage.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en';
}

function t(key) {
  const lang = detectLanguage();
  return I18N[lang]?.[key] ?? I18N['zh-CN'][key] ?? key;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(label, className, onClick) {
  const node = el('button', className, label);
  node.type = 'button';
  if (typeof onClick === 'function') node.addEventListener('click', onClick);
  return node;
}

function label(text, className) {
  const node = el('label', className);
  node.append(el('span', '', text));
  return node;
}

function createMemoryEntry({ text, tag, source }) {
  const now = Date.now();
  return {
    id: uid(),
    text: sanitizeText(text, MAX_MEMORY_TEXT),
    tag: sanitizeText(tag, MAX_TAG),
    source: sanitizeText(source, MAX_TAG) || 'user',
    createdAt: now,
    updatedAt: now,
    pinned: false,
  };
}

function filterEntries(entries, query) {
  const needle = sanitizeText(query, 100).toLowerCase();
  if (!needle) return [...entries];
  return entries.filter((entry) => {
    const haystack = `${entry.text} ${entry.tag} ${entry.source}`.toLowerCase();
    return haystack.includes(needle);
  });
}

function sortPinnedFirst(entries) {
  return [...entries].sort((a, b) => Number(b.pinned) - Number(a.pinned));
}

function countChatStats(messages) {
  if (!Array.isArray(messages)) {
    return { messages: 0, user: 0, assistant: 0, roughTokens: 0 };
  }
  let user = 0;
  let assistant = 0;
  let characters = 0;

  for (const message of messages) {
    const role = message?.role ?? (message?.is_user ? 'user' : 'assistant');
    const text = typeof message?.mes === 'string' ? message.mes : typeof message?.content === 'string' ? message.content : '';
    characters += text.length;
    if (role === 'user') user += 1;
    else assistant += 1;
  }

  return {
    messages: messages.length,
    user,
    assistant,
    roughTokens: Math.ceil(characters / 4),
  };
}

function getMessages() {
  const context = getContext();
  return Array.isArray(context?.chat) ? context.chat : Array.isArray(context?.messages) ? context.messages : [];
}

function listCharacters() {
  const context = getContext();
  const characters = context?.characters;
  if (!characters) return [];
  if (Array.isArray(characters)) {
    return characters.map((item) => item?.name ?? item?.avatar_url ?? t('sourceCharacter'));
  }
  return Object.values(characters).map((item) => item?.name ?? t('sourceCharacter'));}

function listWorldInfo() {
  const context = getContext();
  const worldInfo = context?.worldInfo;
  const entries = worldInfo?.entries ?? worldInfo;
  if (!entries) return [];
  if (Array.isArray(entries)) {
    return entries.map((item) => item?.comment ?? item?.key ?? t('worldInfoCount'));
  }
  return Object.values(entries).map((item) => item?.comment ?? item?.key ?? t('worldInfoCount'));
}

function renderMemory() {
  const body = document.getElementById('st-toolbox-body');
  body.replaceChildren();

  const intro = el('div', 'st-toolbox-intro');
  intro.append(el('h2', '', t('memory')), el('p', '', t('emptyMemory')));

  const form = el('div', 'st-toolbox-form');
  const textarea = el('textarea', 'st-toolbox-input');
  textarea.placeholder = t('text');
  textarea.maxLength = MAX_MEMORY_TEXT;

  const row = el('div', 'st-toolbox-form-row');
  const tagInput = el('input', 'st-toolbox-input');
  tagInput.placeholder = t('tag');
  tagInput.maxLength = MAX_TAG;

  const sourceSelect = el('select', 'st-toolbox-input');
  for (const [value, labelKey] of [
    ['user', 'sourceUser'],
    ['assistant', 'sourceAssistant'],
    ['character', 'sourceCharacter'],
    ['script', 'sourceScript'],
  ]) {
    const option = el('option', '', t(labelKey));
    option.value = value;
    sourceSelect.append(option);
  }

  const addButton = button(t('add'), 'st-toolbox-primary', () => {
    const text = sanitizeText(textarea.value);
    if (!text) return;
    state.memories.unshift(createMemoryEntry({ text, tag: tagInput.value, source: sourceSelect.value }));
    persist();
    renderMemory();
    document.querySelector('#st-toolbox-body textarea')?.focus();
  });

  row.append(tagInput, sourceSelect);
  form.append(textarea, row, addButton);

  const searchInput = el('input', 'st-toolbox-input');
  searchInput.placeholder = t('search');
  searchInput.addEventListener('input', () => renderMemoryList(searchInput.value));

  const list = el('div', 'st-toolbox-list');
  const footer = el('div', 'st-toolbox-list-footer');
  const exportButton = button(t('export'), 'st-toolbox-secondary', () => exportJson('toolbox-memories', state.memories));
  const clearButton = button(t('clearAll'), 'st-toolbox-danger', () => {
    if (state.settings.confirmDestructive && !window.confirm(t('confirmClearAll'))) return;
    state.memories = [];
    persist();
    renderMemory();
  });
  footer.append(exportButton, clearButton);

  body.append(intro, form, searchInput, list, footer);
  renderMemoryList('');
}

function renderMemoryList(query) {
  const list = document.querySelector('#st-toolbox-body .st-toolbox-list');
  if (!list) return;
  list.replaceChildren();

  const entries = filterEntries(state.memories, query);
  if (entries.length === 0) {
    list.append(el('div', 'st-toolbox-empty', t('emptyMemory')));
    return;
  }
  const sorted = sortPinnedFirst(entries);

  for (const entry of sorted) {
    const card = el('article', 'st-toolbox-card-row');
    const main = el('div', 'st-toolbox-card-main');
    const text = el('div', 'st-toolbox-card-text', entry.text);
    const meta = el('div', 'st-toolbox-card-meta', `${entry.source} · ${entry.tag || '—'}`);
    main.append(text, meta);

    const actions = el('div', 'st-toolbox-card-actions');
    const pinButton = button(entry.pinned ? t('pinned') : '📌', 'st-toolbox-icon-button', () => {
      entry.pinned = !entry.pinned;
      entry.updatedAt = Date.now();
      persist();
      renderMemoryList(query);
    });
    pinButton.setAttribute('aria-label', t('pinned'));
    const deleteButton = button(t('delete'), 'st-toolbox-icon-button st-toolbox-danger-text', () => {
      if (state.settings.confirmDestructive && !window.confirm(t('confirmMemoryDelete'))) return;
      state.memories = state.memories.filter((item) => item.id !== entry.id);
      persist();
      renderMemoryList(query);
    });
    deleteButton.setAttribute('aria-label', t('delete'));
    actions.append(pinButton, deleteButton);
    card.append(main, actions);
    list.append(card);
  }
}

function renderLibrary() {
  const body = document.getElementById('st-toolbox-body');
  body.replaceChildren();

  const intro = el('div', 'st-toolbox-intro');
  intro.append(el('h2', '', t('library')), el('p', '', t('noContext')));

  const stats = el('div', 'st-toolbox-stats');
  const characters = listCharacters();
  const worldInfo = listWorldInfo();
  stats.append(statCard(t('characterCount'), characters.length), statCard(t('worldInfoCount'), worldInfo.length));

  const lists = el('div', 'st-toolbox-two-column');
  lists.append(nameList(t('characterCount'), characters.slice(0, 20)));
  lists.append(nameList(t('worldInfoCount'), worldInfo.slice(0, 20)));

  body.append(intro, stats, lists);
}

function statCard(label, value) {
  const card = el('div', 'st-toolbox-stat');
  card.append(el('div', 'st-toolbox-stat-value', String(value)), el('div', 'st-toolbox-stat-label', label));
  return card;
}

function nameList(title, names) {
  const wrap = el('div', 'st-toolbox-name-list');
  wrap.append(el('h3', '', title));
  if (names.length === 0) {
    wrap.append(el('div', 'st-toolbox-empty', '—'));
    return wrap;
  }
  for (const name of names) {
    wrap.append(el('div', 'st-toolbox-name-item', name));
  }
  return wrap;
}

function buildChatStats() {
  const stats = countChatStats(getMessages());
  const wrap = el('div', 'st-toolbox-stats');
  wrap.dataset.statsWrap = 'true';
  wrap.append(
    statCard(t('messageCount'), stats.messages),
    statCard(t('userCount'), stats.user),
    statCard(t('assistantCount'), stats.assistant),
    statCard(t('roughTokens'), stats.roughTokens),
  );
  return wrap;
}

function refreshChatStats() {
  const body = document.getElementById('st-toolbox-body');
  if (!body) return;
  const existing = body.querySelector('[data-stats-wrap]');
  const next = buildChatStats();
  if (existing) existing.replaceWith(next);
  else body.append(next);
}

function renderTools() {
  const body = document.getElementById('st-toolbox-body');
  body.replaceChildren();

  const intro = el('div', 'st-toolbox-intro');
  intro.append(el('h2', '', t('tools')), el('p', '', t('quickReply')));

  const form = el('div', 'st-toolbox-form');
  const labelInput = el('input', 'st-toolbox-input');
  labelInput.placeholder = t('replyLabel');
  const snippetInput = el('textarea', 'st-toolbox-input');
  snippetInput.placeholder = t('replySnippet');
  snippetInput.maxLength = MAX_SNIPPET;

  const addButton = button(t('addReply'), 'st-toolbox-primary', () => {
    const label = sanitizeText(labelInput.value, MAX_TAG);
    const snippet = sanitizeText(snippetInput.value, MAX_SNIPPET);
    if (!label || !snippet) return;
    state.quickReplies.unshift({ id: uid(), label, snippet, createdAt: Date.now() });
    persist();
    renderTools();
    document.querySelector('#st-toolbox-body input')?.focus();
  });

  form.append(labelInput, snippetInput, addButton);

  const replies = el('div', 'st-toolbox-list');
  if (state.quickReplies.length === 0) {
    replies.append(el('div', 'st-toolbox-empty', t('emptyReply')));
  } else {
    for (const reply of state.quickReplies) {
      const card = el('article', 'st-toolbox-card-row');
      const main = el('div', 'st-toolbox-card-main');
      main.append(el('div', 'st-toolbox-card-text', reply.label));
      main.append(el('div', 'st-toolbox-card-meta', reply.snippet));
      const actions = el('div', 'st-toolbox-card-actions');
      const useButton = button('↩', 'st-toolbox-icon-button', () => insertQuickReply(reply));
      useButton.setAttribute('aria-label', t('replyLabel'));
      const deleteButton = button(t('delete'), 'st-toolbox-icon-button st-toolbox-danger-text', () => {
        state.quickReplies = state.quickReplies.filter((item) => item.id !== reply.id);
        persist();
        renderTools();
      });
      deleteButton.setAttribute('aria-label', t('delete'));
      actions.append(useButton, deleteButton);
      card.append(main, actions);
      replies.append(card);
    }
  }

  const statsHeading = el('h3', 'st-toolbox-section-title', t('chatStats'));
  const statsWrap = buildChatStats();

  body.append(intro, form, replies, statsHeading, statsWrap);
}

function insertQuickReply(reply) {
  const input = document.querySelector('#send_textarea') ?? document.querySelector('#chat-textarea') ?? document.querySelector('#chat-input');
  if (input) {
    input.value = reply.snippet;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    input.focus();
    return;
  }
  const context = getContext();
  if (typeof context?.sendChatMessage === 'function') {
    context.sendChatMessage(reply.snippet);
  }
  debugLog('quick reply inserted', reply.label);
}

function renderActiveTab() {
  if (activeTabId === 'library') renderLibrary();
  else if (activeTabId === 'tools') renderTools();
  else renderMemory();
}

function buildPanel() {
  const toggle = button('🧰', 'st-toolbox-toggle');
  toggle.id = 'st-toolbox-toggle';
  toggle.title = EXTENSION_NAME;
  toggle.setAttribute('aria-label', EXTENSION_NAME);
  toggle.addEventListener('click', togglePanel);

  const drawer = el('aside', 'st-toolbox-drawer');
  drawer.id = 'st-toolbox-drawer';
  drawer.setAttribute('aria-hidden', 'true');

  const header = el('header', 'st-toolbox-header');
  const titleWrap = el('div', 'st-toolbox-title');
  titleWrap.append(el('strong', '', EXTENSION_NAME), el('span', 'st-toolbox-subtitle', t('subtitle')));
  const closeButton = button('×', 'st-toolbox-close');
  closeButton.title = t('close');
  closeButton.setAttribute('aria-label', t('close'));
  closeButton.addEventListener('click', closePanel);
  header.append(titleWrap, closeButton);

  const nav = el('nav', 'st-toolbox-tabs');
  nav.setAttribute('role', 'tablist');
  for (const tab of TABS) {
    const navButton = button(`${tab.icon} ${t(tab.labelKey)}`, 'st-toolbox-tab', () => switchTab(tab.id));
    navButton.dataset.tabId = tab.id;
    navButton.setAttribute('role', 'tab');
    nav.append(navButton);
  }

  const body = el('section', 'st-toolbox-body');
  body.id = 'st-toolbox-body';

  const footer = el('footer', 'st-toolbox-footer');
  footer.append(settingsRowCheckbox(t('compact'), state.settings.compactMode, (checked) => {
    state.settings.compactMode = checked;
    persist();
    applyPanelSettings();
  }));
  footer.append(settingsRowCheckbox(t('debug'), state.settings.debugMode, (checked) => {
    state.settings.debugMode = checked;
    persist();
  }));
  footer.append(settingsRowCheckbox(t('confirmDelete'), state.settings.confirmDestructive, (checked) => {
    state.settings.confirmDestructive = checked;
    persist();
  }));

  const languageRow = el('label', 'st-toolbox-setting');
  const languageSelect = document.createElement('select');
  languageSelect.className = 'st-toolbox-input';
  for (const value of LANGUAGE_OPTIONS) {
    const option = el('option', '', value === 'auto' ? t('auto') : value);
    option.value = value;
    if (state.settings.language === value) option.selected = true;
    languageSelect.append(option);
  }
  languageSelect.addEventListener('change', () => {
    state.settings.language = languageSelect.value;
    persist();
    renderActiveTab();
    debugLog('language changed', state.settings.language);
  });
  languageRow.append(el('span', '', t('language')), languageSelect);
  footer.append(languageRow);

  const widthRow = el('label', 'st-toolbox-setting st-toolbox-width');
  const widthInput = document.createElement('input');
  widthInput.type = 'range';
  widthInput.min = PANEL_WIDTH_MIN;
  widthInput.max = PANEL_WIDTH_MAX;
  widthInput.step = 10;
  widthInput.value = state.settings.panelWidth;
  widthInput.addEventListener('input', () => {
    state.settings.panelWidth = Number(widthInput.value);
    persist();
    applyPanelSettings();
  });
  widthRow.append(el('span', '', t('width')), widthInput);
  footer.append(widthRow);

  drawer.append(header, nav, body, footer);
  document.body.append(toggle, drawer);
  panelCreated = true;
}

function settingsRowCheckbox(labelText, checked, onChange) {
  const row = el('label', 'st-toolbox-setting');
  const input = document.createElement('input');
  input.type = 'checkbox';
  input.checked = checked;
  input.addEventListener('change', () => onChange(input.checked));
  row.append(input, el('span', '', labelText));
  return row;
}

function renderNav() {
  document.querySelectorAll('.st-toolbox-tab').forEach((node) => {
    const selected = node.dataset.tabId === activeTabId;
    node.classList.toggle('active', selected);
    node.setAttribute('aria-selected', String(selected));
  });
}

function switchTab(tabId) {
  if (!TABS.some((item) => item.id === tabId)) return;
  activeTabId = tabId;
  renderNav();
  renderActiveTab();
  debugLog('switched tab', tabId);
}

function applyPanelSettings() {
  const drawer = document.getElementById('st-toolbox-drawer');
  if (!drawer) return;
  drawer.style.setProperty('--st-toolbox-width', `${state.settings.panelWidth}px`);
  drawer.classList.toggle('compact', state.settings.compactMode);
}

function openPanel() {
  ensurePanel();
  const drawer = document.getElementById('st-toolbox-drawer');
  drawer.classList.add('open');
  drawer.setAttribute('aria-hidden', 'false');
  debugLog('panel opened');
}

function closePanel() {
  const drawer = document.getElementById('st-toolbox-drawer');
  if (!drawer) return;
  drawer.classList.remove('open');
  drawer.setAttribute('aria-hidden', 'true');
  debugLog('panel closed');
}

function togglePanel() {
  const drawer = document.getElementById('st-toolbox-drawer');
  if (drawer?.classList.contains('open')) closePanel();
  else openPanel();
}

function ensurePanel() {
  if (!panelCreated) {
    buildPanel();
  }
  renderNav();
  renderActiveTab();
  applyPanelSettings();
}

function exportJson(filename, rows) {
  const blob = new Blob([JSON.stringify(rows, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `${filename}-${Date.now()}.json`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function registerEvents() {
  const context = getContext();
  if (!context?.eventSource || !context?.event_types) return;
  const { eventSource, event_types } = context;
  if (typeof eventSource.on !== 'function') return;

  const subscribe = (typeKey, handler) => {
    if (event_types[typeKey]) {
      eventSource.on(event_types[typeKey], handler);
    }
  };

  subscribe('MESSAGE_RECEIVED', () => {
    debugLog('message received, refreshing tools');
    if (activeTabId === 'tools') refreshChatStats();
  });
  subscribe('MESSAGE_SENT', () => {
    debugLog('message sent, refreshing tools');
    if (activeTabId === 'tools') refreshChatStats();
  });
  subscribe('CHAT_CHANGED', () => {
    debugLog('chat changed, refreshing active panel');
    renderActiveTab();
  });
  subscribe('WORLDINFO_UPDATED', () => {
    debugLog('world info updated');
    if (activeTabId === 'library') renderLibrary();
  });
}

function init() {
  if (document.getElementById('st-toolbox-drawer')) {
    debugLog('panel already initialized, skipping duplicate bootstrap');
    return;
  }
  loadState();
  ensurePanel();
  registerEvents();
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closePanel();
  });
  debugLog('initialized', state.settings);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}

window.ToolboxExtension = {
  open: openPanel,
  close: closePanel,
  toggle: togglePanel,
  getSettings: () => ({ ...state.settings }),
  _internals: {
    sanitizeText,
    createMemoryEntry,
    filterEntries,
    countChatStats,
    mergeSettings,
    normalizeSettings,
    normalizeMemoryEntry,
    normalizeQuickReply,
    clampPanelWidth,
    sortPinnedFirst,
    LANGUAGE_OPTIONS,
    getState: () => cloneState(state),
  },
};
})();
