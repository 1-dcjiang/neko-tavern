/**
 * Toolbox — SillyTavern multi-tab extension skeleton.
 *
 * Copyright (C) 2026 1-dcjiang
 * Licensed under the GNU AGPL-3.0 license; see LICENSE for details.
 *
 * 第一版只负责把扩展入口、侧边抽屉、标签页和设置项打通；
 * 记忆、角色/世界书、聊天辅助三个模块的具体能力后续在对应面板内接入。
 */

const EXTENSION_NAME = 'Toolbox';
const EXTENSION_DIR = 'sillytavern-toolbox';
const SETTINGS_KEY = 'SillyTavernToolbox';

const DEFAULT_SETTINGS = Object.freeze({
  enabled: true,
  compactMode: false,
  debugMode: false,
  panelWidth: 360,
});

const TABS = [
  {
    id: 'memory',
    label: '记忆',
    icon: '🧠',
    description: '分层记忆、总结归档与召回辅助。',
    placeholder: '记忆模块尚未接入。这里后续会展示条目、来源和召回状态。',
  },
  {
    id: 'library',
    label: '角色 / 世界书',
    icon: '📚',
    description: '角色卡、世界书条目与预设整理。',
    placeholder: '角色与世界书模块尚未接入。这里后续会提供导入导出和批量管理入口。',
  },
  {
    id: 'tools',
    label: '聊天辅助',
    icon: '🛠️',
    description: '快捷输入、变量统计与对话工具。',
    placeholder: '聊天辅助模块尚未接入。这里后续会放常用工具和状态统计。',
  },
];

let settings = { ...DEFAULT_SETTINGS };
let panelCreated = false;
let activeTabId = TABS[0].id;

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

function loadSettings() {
  const context = getContext();
  const stored = context?.extensionSettings?.[SETTINGS_KEY];
  if (stored && typeof stored === 'object') {
    settings = { ...DEFAULT_SETTINGS, ...stored };
  } else {
    settings = { ...DEFAULT_SETTINGS };
  }
}

function saveSettings() {
  const context = getContext();
  if (!context?.extensionSettings) {
    return;
  }
  context.extensionSettings[SETTINGS_KEY] = { ...settings };
  if (typeof context.saveSettingsDebounced === 'function') {
    context.saveSettingsDebounced();
  }
}

function debugLog(...args) {
  if (settings.debugMode) {
    console.log(`[${EXTENSION_NAME}]`, ...args);
  }
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function ensurePanel() {
  if (panelCreated) return;

  const host = document.body;

  const toggle = el('button', 'st-toolbox-toggle', '🧰');
  toggle.id = 'st-toolbox-toggle';
  toggle.type = 'button';
  toggle.title = '打开 Toolbox';
  toggle.setAttribute('aria-label', '打开 Toolbox');
  toggle.addEventListener('click', () => togglePanel());

  const drawer = el('aside', 'st-toolbox-drawer');
  drawer.id = 'st-toolbox-drawer';
  drawer.setAttribute('aria-hidden', 'true');

  const header = el('header', 'st-toolbox-header');
  const title = el('div', 'st-toolbox-title');
  const titleText = el('strong', '', EXTENSION_NAME);
  const subtitle = el('span', 'st-toolbox-subtitle', '多标签工具箱骨架');
  title.append(titleText, subtitle);
  const closeButton = el('button', 'st-toolbox-close', '×');
  closeButton.type = 'button';
  closeButton.title = '关闭面板';
  closeButton.setAttribute('aria-label', '关闭面板');
  closeButton.addEventListener('click', closePanel);
  header.append(title, closeButton);

  const nav = el('nav', 'st-toolbox-tabs');
  nav.setAttribute('role', 'tablist');
  TABS.forEach((tab) => {
    const button = el('button', 'st-toolbox-tab', `${tab.icon} ${tab.label}`);
    button.type = 'button';
    button.dataset.tabId = tab.id;
    button.setAttribute('role', 'tab');
    button.addEventListener('click', () => switchTab(tab.id));
    nav.append(button);
  });

  const body = el('section', 'st-toolbox-body');
  body.id = 'st-toolbox-body';

  const footer = el('footer', 'st-toolbox-footer');
  const compactLabel = el('label', 'st-toolbox-setting');
  const compactInput = document.createElement('input');
  compactInput.type = 'checkbox';
  compactInput.checked = settings.compactMode;
  compactInput.addEventListener('change', () => {
    settings.compactMode = compactInput.checked;
    saveSettings();
    applyPanelSettings();
  });
  compactLabel.append(compactInput, el('span', '', '紧凑模式'));

  const debugLabel = el('label', 'st-toolbox-setting');
  const debugInput = document.createElement('input');
  debugInput.type = 'checkbox';
  debugInput.checked = settings.debugMode;
  debugInput.addEventListener('change', () => {
    settings.debugMode = debugInput.checked;
    saveSettings();
  });
  debugLabel.append(debugInput, el('span', '', '调试日志'));

  const widthLabel = el('label', 'st-toolbox-setting st-toolbox-width');
  const widthInput = document.createElement('input');
  widthInput.type = 'range';
  widthInput.min = 300;
  widthInput.max = 480;
  widthInput.step = 10;
  widthInput.value = settings.panelWidth;
  widthInput.addEventListener('input', () => {
    settings.panelWidth = Number(widthInput.value);
    saveSettings();
    applyPanelSettings();
  });
  widthLabel.append(el('span', '', '面板宽度'), widthInput);

  footer.append(compactLabel, debugLabel, widthLabel);

  drawer.append(header, nav, body, footer);
  host.append(toggle, drawer);

  panelCreated = true;
  renderBody();
  applyPanelSettings();
}

function renderBody() {
  const body = document.getElementById('st-toolbox-body');
  if (!body) return;
  body.replaceChildren();

  const tab = TABS.find((item) => item.id === activeTabId) ?? TABS[0];

  const intro = el('div', 'st-toolbox-intro');
  const introTitle = el('h2', '', tab.label);
  const introDesc = el('p', '', tab.description);
  intro.append(introTitle, introDesc);

  const placeholder = el('div', 'st-toolbox-placeholder', tab.placeholder);

  const cards = el('div', 'st-toolbox-cards');
  TABS.forEach((item) => {
    const card = el('button', 'st-toolbox-card');
    card.type = 'button';
    card.dataset.tabId = item.id;
    const cardIcon = el('div', 'st-toolbox-card-icon', item.icon);
    const cardTitle = el('div', 'st-toolbox-card-title', item.label);
    const cardDesc = el('div', 'st-toolbox-card-desc', item.description);
    card.append(cardIcon, cardTitle, cardDesc);
    card.addEventListener('click', () => switchTab(item.id));
    cards.append(card);
  });

  body.append(intro, placeholder, cards);
}

function switchTab(tabId) {
  if (!TABS.some((item) => item.id === tabId)) return;
  activeTabId = tabId;
  document.querySelectorAll('.st-toolbox-tab').forEach((button) => {
    const selected = button.dataset.tabId === tabId;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-selected', String(selected));
  });
  renderBody();
  debugLog('switched tab', tabId);
}

function applyPanelSettings() {
  const drawer = document.getElementById('st-toolbox-drawer');
  if (!drawer) return;
  drawer.style.setProperty('--st-toolbox-width', `${settings.panelWidth}px`);
  drawer.classList.toggle('compact', settings.compactMode);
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
  if (drawer?.classList.contains('open')) {
    closePanel();
  } else {
    openPanel();
  }
}

function init() {
  loadSettings();
  ensurePanel();

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closePanel();
  });

  debugLog('initialized', settings);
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
  getSettings: () => ({ ...settings }),
};
