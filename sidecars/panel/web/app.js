/**
 * FlowQueue · 灵流队列 — Frontend Controller (`app.js` — v1.1.0)
 *
 * Capabilities:
 * - Whole-card 60fps pointer drag-and-drop reordering & 1-click Pin to #1
 * - Multimodal image & file attachments (Clipboard ⌘V paste, Finder drag-drop, File picker, Lightbox)
 * - Left-chat inline command & attachment echo staging (`stage_echo` + `PreInvocation` `user_markdown`)
 * - Zero-flicker optimistic updates, Claude Code `↑` recall, fence-safe batch split, and live i18n (中/EN)
 */

(() => {
  'use strict';

  // ==========================================================================
  // 1. Bilingual Dictionary (zh-CN / en-US)
  // ==========================================================================

  const BUILTIN_RECIPE_I18N = {
    rcp_test: {
      zh: {
        label: '🧪 跑测修错',
        prompt: '请运行当前项目相关的测试套件；若发现失败或报错，请定位根因并修复，直到测试全部通过。',
      },
      en: {
        label: '🧪 Run & Fix Tests',
        prompt: 'Run the relevant test suite for this project; if any tests fail or error out, diagnose the root cause and fix them until all tests pass.',
      },
    },
    rcp_review: {
      zh: {
        label: '🔍 边界自查',
        prompt: '请仔细审查刚才修改的代码：排查潜在的空值/边界条件异常、并发竞争、权限漏洞或性能退化，并直接修复发现的问题。',
      },
      en: {
        label: '🔍 Edge-Case Audit',
        prompt: 'Carefully review the recent changes for null/edge-case bugs, race conditions, permission issues, or performance regressions, and fix any issues found.',
      },
    },
    rcp_docs: {
      zh: {
        label: '📝 同步文档',
        prompt: '请根据刚才的代码变更同步更新相关的 README、注释或接口文档，确保说明与最新实现完全一致。',
      },
      en: {
        label: '📝 Sync Docs',
        prompt: 'Update relevant README sections, comments, or API docs to stay fully synchronized with the recent code changes.',
      },
    },
    rcp_clean: {
      zh: {
        label: '🧹 精简重构',
        prompt: '在不改变外部行为的前提下，清理刚才改动中多余的调试日志、死代码或重复逻辑，保持实现干净清晰。',
      },
      en: {
        label: '🧹 Clean Refactor',
        prompt: 'Without changing external behavior, clean up leftover debug logs, dead code, or duplicated logic from the recent changes.',
      },
    },
    rcp_commit: {
      zh: {
        label: '📦 变更总结',
        prompt: '请汇总本轮所有改动点与验证结果，并拟定一条清晰规范的 Git Commit Message（暂不自动 push）。',
      },
      en: {
        label: '📦 Prep Commit',
        prompt: 'Summarize all changes and verification results from this session and draft a clean conventional Git commit message (do not push yet).',
      },
    },
  };

  const I18N = {
    zh: {
      brandTitle: '灵流队列',
      autoActive: '自动续接',
      autoPaused: '已暂停',
      togglePauseTip: '点击切换当前队列「自动续接」开关',
      langBtnLabel: '中',
      langBtnTip: '切换为英文界面 (Switch to English)',
      themeTip: '切换深浅外观 (自动 / 深色 / 浅色)',
      settingsTip: '智能护栏与续接策略设置',
      settingsHeader: '智能护栏与续接策略',
      setEchoName: '在左侧主对话中显示投喂内容',
      setEchoDesc: '投喂或自动续接时，在主对话流内嵌显示指令正文与附件链接',
      setPauseErrName: '异常 / 中断时自动暂停队列',
      setPauseErrDesc: '上一轮报错或手动取消时暂停连发，防止污染错误上下文',
      setIdleName: '等待后台子任务全部空闲',
      setIdleDesc: '存在运行中的后台终端或 Subagent 时延后续接',
      setGlobalName: '会话队列空时自动消费全局池',
      setGlobalDesc: '自动从「全局共享池」拉取就绪任务继续执行',
      tabSession: '💬 会话队列',
      tabGlobal: '🌐 全局池',
      tabHistory: '🕒 历史',
      targetSessionLabel: '目标会话',
      newSessionOpt: '✨ 投喂时新建独立会话 (New Session)',
      currentHostTag: '当前面板会话',
      sessionRunning: '⚡ Agent 执行中 · 本轮结束将自动续接 #1',
      sessionIdle: '● 会话空闲 · 点击「投喂首条」即可启动连发',
      sessionNewMode: '✨ 新会话模式 · 投喂时将自动开启新对话',
      pausedDefaultBanner: '⏸ 当前队列已暂停自动续接（排队顺序与草稿仍可自由调整）',
      resumeBtn: '▶ 恢复连发',
      dispatchFirstBtn: '▶ 立即投喂首条 (#1)',
      dispatchNewBtn: '🚀 新会话启动首条 (#1)',
      noReadyBtn: '⏸ 暂无就绪项 (全暂挂)',
      allReadyBtn: '▶ 全部就绪',
      allHoldBtn: '⏸ 全部暂挂',
      exportMdBtn: '📋 导出',
      exportMdTip: '复制整个队列为 Markdown 任务清单',
      reverseBtn: '⇅ 倒序',
      clearBtn: '清空',
      clearHistoryBtn: '清空历史',
      emptyQueueTitle: '在这里排队，支持拖拽换序与附图附件',
      emptyQueueDesc: '在本面板底部输入指令（支持直接 ⌘V 粘贴截图或拖入文件）：按住卡片即可上下拖拽调序、置顶插队、单条暂挂，投喂后同步显示在左侧主对话中。',
      trySampleBtn: '✨ 生成 3 条示例任务（立即体验拖拽换序）',
      emptyHistoryTitle: '暂无投喂历史',
      emptyHistoryDesc: '自动续接或手动直发的提示词与附件都会记录在此，支持一键重新入队。',
      nextTag: 'NEXT · 下一条执行',
      heldTag: '⏸ 已暂挂',
      prioNormal: '● 普通',
      prioHigh: '🔥 优先',
      prioCheck: '🧪 验证',
      prioHighShort: '🔥 优先',
      prioCheckShort: '🧪 验证',
      actSteer: '⚡ 直发',
      actSteerTip: '绕过等待，立即发送到目标会话',
      actNewSess: '🚀 新会话',
      actNewSessTip: '在全新的独立对话中启动此任务',
      actPinTop: '⤒ 置顶',
      actPinTopTip: '一键移至队列 #1 最优先位置',
      actHold: '⏸ 暂挂',
      actResume: '▶ 就绪',
      actHoldTip: '暂挂此条：保留排队位置但跳过自动连发',
      actEdit: '✎ 编辑',
      actRecall: '↙ 撤回框内',
      actRecallTip: '连同附件一起撤回下方输入框编辑 (同 Claude Code ↑)',
      actCopy: '📋',
      actCopyTip: '复制提示词全文',
      actMoveGlobal: '⇄ 移至全局',
      actMoveSession: '⇄ 移至会话',
      actDeleteTip: '删除此项 (可撤销)',
      expandMore: (n) => `展开全文 (${n} 行) ▾`,
      collapseLess: '收起长文 ▴',
      saveBtn: '保存',
      cancelBtn: '取消',
      editNotePh: '备注说明（可选）',
      editAddAttBtn: '📎 添加附件',
      newRecipeTitle: '保存当前输入框内容为快捷模板',
      recipeNamePh: '模板名称（如：🚀 部署前自检）',
      addTemplateBtn: '＋模板',
      addTemplateTip: '将输入框中的提示词保存为顶部快捷胶囊',
      recipeClickTip: '点击填入输入框 · 按住 Shift 点击直接入队',
      modeSingle: '单条编排',
      modeBatch: '📑 批量拆条',
      attachBtn: '📎 附图/文件',
      attachBtnTip: '添加图片或文件附件（也支持直接在输入框 ⌘V 粘贴截图或拖入文件）',
      dropFilesHint: '松开鼠标添加图片或文件附件',
      holdCheck: '暂挂',
      holdCheckTip: '以「暂挂 Hold」状态入队，排好顺序后再点就绪',
      promptSinglePh: '输入指令或直接 ⌘V 粘贴截图… (Enter 入队 · ⌥Enter 置顶 · ⌘Enter 直发 · ↑ 撤回)',
      promptBatchPh: '粘贴多步计划（支持 1. 2. 编号、- [ ] 清单、空行或 --- 分隔），一键拆成多条有序卡片…',
      notePh: '可选附注（如：只改后端接口 / 完成后跑单元测试）',
      shortcutSingle: '<kbd>Enter</kbd> 入队 · <kbd>⌥Enter</kbd> 置顶 · <kbd>⌘Enter</kbd> 直发 · <kbd>⌘V</kbd> 贴图',
      shortcutBatch: (n) => `已智能识别为 <strong>${n}</strong> 条有序任务 · <kbd>⌘Enter</kbd> 批量入队`,
      steerBtn: '⚡ 直发',
      pinTopBtn: '⤒ 置顶',
      enqueueBtn: '＋ 入队',
      enqueueBatchBtn: (n) => `＋ 拆为 ${n} 条入队`,
      requeueEnd: '↺ 重新入队',
      requeueTop: '⤒ 置顶重排',
      viaStopHook: '⚡ 回合结束自动续接',
      viaUiSend: '▶ 面板手动投喂',
      viaSteer: '⚡ 立即插队直发',
      viaNewSession: '🚀 新建独立会话',
      undoLabel: '撤销',
      toastAdded: (n, top) => (top ? `已置顶加入 ${n} 条任务 (#1)` : `已加入队列 (${n} 条)`),
      toastSteered: '⚡ 已立即发送并在主对话同步显示',
      toastNewSession: '🚀 已在全新独立会话中启动任务',
      toastDispatchedFirst: '▶ 已投喂首条任务，后续就绪项将在回合结束后自动续接',
      toastDeleted: (n) => `已移除 ${n} 条任务`,
      toastUndone: '已恢复刚才移除的任务',
      toastCopied: '已复制到剪贴板',
      toastRecalled: '已撤回末条任务到输入框',
      toastRecipeNeedText: '请先在输入框中填写要保存为模板的提示词内容',
      toastRecipeSaved: '快捷模板已保存',
      toastEmptyInput: '请输入提示词或添加图片/文件附件',
      toastUploading: (n) => `正在上传 ${n} 个附件…`,
      toastUploaded: (n) => `已添加 ${n} 个附件`,
      toastNeedRestartForUpload: '已更新至支持附件的新版本，请重启一次 Antigravity 窗口使后台附件服务生效',
      toastThemeChanged: (m) => `外观切换：${m === 'auto' ? '跟随宿主' : m === 'dark' ? '深色模式' : '浅色模式'}`,
      dragGripTip: '按住卡片任意位置上下拖拽调序',
    },
    en: {
      brandTitle: 'FlowQueue',
      autoActive: 'Auto-Run',
      autoPaused: 'Paused',
      togglePauseTip: 'Toggle automatic turn-by-turn queue dispatch',
      langBtnLabel: 'EN',
      langBtnTip: '切换为简体中文 (Switch to Chinese)',
      themeTip: 'Cycle Theme (Auto / Dark / Light)',
      settingsTip: 'Safety Guardrails & Auto-Dispatch Settings',
      settingsHeader: 'Smart Guardrails & Dispatch Policy',
      setEchoName: 'Echo dispatched commands in main chat',
      setEchoDesc: 'Renders queued prompts & attachment links inline in the left conversation',
      setPauseErrName: 'Auto-pause queue on error or cancel',
      setPauseErrDesc: 'Halts auto-dispatch if a turn errors or is canceled to protect context',
      setIdleName: 'Wait for background tasks to finish',
      setIdleDesc: 'Holds dispatch while background commands or subagents are still active',
      setGlobalName: 'Fallback to Global Pool when empty',
      setGlobalDesc: 'Pulls ready tasks from Global Pool once session queue finishes',
      tabSession: '💬 Session',
      tabGlobal: '🌐 Global',
      tabHistory: '🕒 History',
      targetSessionLabel: 'Target',
      newSessionOpt: '✨ Start in New Conversation',
      currentHostTag: 'Active Pane',
      sessionRunning: '⚡ Agent Busy · #1 ready task will auto-chain on stop',
      sessionIdle: '● Session Idle · Click "Send #1" to kick off the queue',
      sessionNewMode: '✨ New Session Mode · Dispatch spawns a fresh chat',
      pausedDefaultBanner: '⏸ Auto-dispatch is paused (you can freely reorder, edit, or stage items)',
      resumeBtn: '▶ Resume',
      dispatchFirstBtn: '▶ Send #1 Now',
      dispatchNewBtn: '🚀 Run #1 in New Chat',
      noReadyBtn: '⏸ All Held (No Ready Item)',
      allReadyBtn: '▶ All Ready',
      allHoldBtn: '⏸ Hold All',
      exportMdBtn: '📋 Export',
      exportMdTip: 'Copy queue as Markdown checklist',
      reverseBtn: '⇅ Reverse',
      clearBtn: 'Clear',
      clearHistoryBtn: 'Clear History',
      emptyQueueTitle: 'Queue with Drag-Reorder & Attachments',
      emptyQueueDesc: 'Type below, paste screenshots (⌘V), or drop files: drag any card to reorder, pin to #1, hold drafts, and echo prompts visibly in the main chat.',
      trySampleBtn: '✨ Load 3 Sample Tasks (Try Drag Reordering)',
      emptyHistoryTitle: 'No dispatched prompts yet',
      emptyHistoryDesc: 'Prompts & attachments sent via auto-continue or steer appear here for 1-click re-queue.',
      nextTag: 'NEXT · Auto-Run',
      heldTag: '⏸ Held',
      prioNormal: '● Normal',
      prioHigh: '🔥 High',
      prioCheck: '🧪 Verify',
      prioHighShort: '🔥 High',
      prioCheckShort: '🧪 Verify',
      actSteer: '⚡ Steer',
      actSteerTip: 'Bypass queue wait and send to target conversation immediately',
      actNewSess: '🚀 New Chat',
      actNewSessTip: 'Launch this prompt in a brand-new parallel conversation',
      actPinTop: '⤒ Top',
      actPinTopTip: 'Move straight to #1 priority slot',
      actHold: '⏸ Hold',
      actResume: '▶ Ready',
      actHoldTip: 'Hold item in place without auto-running until marked Ready',
      actEdit: '✎ Edit',
      actRecall: '↙ Recall',
      actRecallTip: 'Pull prompt & attachments back into composer (Claude Code ↑ style)',
      actCopy: '📋',
      actCopyTip: 'Copy prompt text',
      actMoveGlobal: '⇄ To Global',
      actMoveSession: '⇄ To Session',
      actDeleteTip: 'Remove item (with Undo)',
      expandMore: (n) => `Show all (${n} lines) ▾`,
      collapseLess: 'Collapse ▴',
      saveBtn: 'Save',
      cancelBtn: 'Cancel',
      editNotePh: 'Optional note…',
      editAddAttBtn: '📎 Attach',
      newRecipeTitle: 'Save current prompt as Quick Template',
      recipeNamePh: 'Template label (e.g. 🚀 Pre-deploy Check)',
      addTemplateBtn: '+Template',
      addTemplateTip: 'Save current composer text as a reusable 1-click chip',
      recipeClickTip: 'Click to fill composer · Shift+Click to enqueue immediately',
      modeSingle: 'Single',
      modeBatch: '📑 Batch Split',
      attachBtn: '📎 Attach',
      attachBtnTip: 'Attach images or files (or ⌘V paste screenshots / drag files here)',
      dropFilesHint: 'Drop images or files to attach',
      holdCheck: 'Hold',
      holdCheckTip: 'Enqueue in Held state (draft mode) until you unpause it',
      promptSinglePh: 'Next prompt or ⌘V screenshot… (Enter queue · ⌥Enter top · ⌘Enter steer · ↑ recall)',
      promptBatchPh: 'Paste a multi-step list (1. 2., - [ ], blank lines, or --- dividers) to split into ordered cards…',
      notePh: 'Optional note (e.g. backend only / run pytest when done)',
      shortcutSingle: '<kbd>Enter</kbd> Queue · <kbd>⌥Enter</kbd> Top · <kbd>⌘Enter</kbd> Steer · <kbd>⌘V</kbd> Paste Image',
      shortcutBatch: (n) => `Will split into <strong>${n}</strong> ordered tasks · <kbd>⌘Enter</kbd> Enqueue all`,
      steerBtn: '⚡ Steer',
      pinTopBtn: '⤒ Top',
      enqueueBtn: '+ Queue',
      enqueueBatchBtn: (n) => `+ Split (${n})`,
      requeueEnd: '↺ Re-queue',
      requeueTop: '⤒ Pin #1',
      viaStopHook: '⚡ Auto-Chained on Stop',
      viaUiSend: '▶ Manual Dispatch',
      viaSteer: '⚡ Immediate Steer',
      viaNewSession: '🚀 New Conversation',
      undoLabel: 'Undo',
      toastAdded: (n, top) => (top ? `Pinned ${n} task(s) to #1` : `Queued ${n} task(s)`),
      toastSteered: '⚡ Sent immediately & echoed in main chat',
      toastNewSession: '🚀 Launched in a new conversation',
      toastDispatchedFirst: '▶ Sent #1! Remaining ready items will chain automatically',
      toastDeleted: (n) => `Removed ${n} item(s)`,
      toastUndone: 'Restored deleted item(s)',
      toastCopied: 'Copied to clipboard',
      toastRecalled: 'Recalled last queued item into composer',
      toastRecipeNeedText: 'Type a prompt in the composer first before saving as a template',
      toastRecipeSaved: 'Quick template saved',
      toastEmptyInput: 'Please enter a prompt or attach an image/file',
      toastUploading: (n) => `Uploading ${n} attachment(s)…`,
      toastUploaded: (n) => `Attached ${n} file(s)`,
      toastNeedRestartForUpload: 'FlowQueue updated to v1.1.0! Restart Antigravity once to activate the attachment service',
      toastThemeChanged: (m) => `Theme: ${m === 'auto' ? 'Auto (Host)' : m === 'dark' ? 'Dark' : 'Light'}`,
      dragGripTip: 'Drag anywhere on card to reorder',
    },
  };

  // ==========================================================================
  // 2. State & DOM References
  // ==========================================================================

  let appState = null;
  let hostConversationId = null;
  let selectedSessionId = '';
  let activeTab = 'session';
  let composerMode = 'single';
  let stagedAttachments = []; // Pending attachments in bottom composer
  let editingItemId = null;
  let dragState = null;
  let flashItemId = null;
  let filePickCallback = null;
  const expandedCardIds = new Set();
  const blobUrlCache = new Map(); // attId -> objectURL (authenticated via window.sidecar.fetch)

  let mutationEpoch = 0;
  let inFlightMutations = 0;
  let lastRenderedSignature = '';
  let toastTimer = null;

  const $ = (id) => document.getElementById(id);

  const fileDropOverlay = $('fq-file-drop-overlay');
  const lightboxEl = $('fq-lightbox');
  const lightboxImg = $('fq-lightbox-img');
  const lightboxCaption = $('fq-lightbox-caption');

  const elSessionStatus = $('fq-session-status');
  const btnTogglePause = $('btn-toggle-pause');
  const lblPauseState = $('lbl-pause-state');
  const btnLang = $('btn-lang');
  const btnTheme = $('btn-theme');
  const btnSettings = $('btn-settings');
  const settingsDrawer = $('fq-settings-drawer');
  const chkEchoChat = $('chk-echo-chat');
  const chkPauseOnError = $('chk-pause-on-error');
  const chkRequireIdle = $('chk-require-idle');
  const chkConsumeGlobal = $('chk-consume-global');

  const badgeSessionCount = $('badge-session-count');
  const badgeGlobalCount = $('badge-global-count');
  const badgeHistoryCount = $('badge-history-count');
  const selSession = $('sel-session');
  const btnRefresh = $('btn-refresh');

  const alertBanner = $('fq-alert-banner');
  const alertText = $('fq-alert-text');
  const btnResumeBanner = $('btn-resume-banner');

  const toolbar = $('fq-toolbar');
  const btnDispatchNext = $('btn-dispatch-next');
  const lblDispatchNext = $('lbl-dispatch-next');
  const btnToggleAllHold = $('btn-toggle-all-hold');
  const btnExportMd = $('btn-export-md');
  const btnReverse = $('btn-reverse');
  const btnClearAll = $('btn-clear-all');

  const viewport = $('fq-list-viewport');

  const recipeDrawer = $('fq-recipe-drawer');
  const txtRecipeLabel = $('txt-recipe-label');
  const btnSaveRecipe = $('btn-save-recipe');
  const btnCancelRecipe = $('btn-cancel-recipe');
  const recipesList = $('fq-recipes-list');
  const btnAddRecipe = $('btn-add-recipe');

  const composerDock = $('fq-composer-dock');
  const filePicker = $('file-picker');
  const btnModeSingle = $('mode-single');
  const btnModeBatch = $('mode-batch');
  const badgeBatchPreview = $('badge-batch-preview');
  const batchPreviewBox = $('fq-batch-preview-box');
  const btnAttach = $('btn-attach');
  const composerAttStrip = $('fq-composer-attachments');
  const selPriority = $('sel-priority');
  const chkEnqueueHeld = $('chk-enqueue-held');
  const txtPrompt = $('txt-prompt');
  const txtNote = $('txt-note');
  const shortcutHint = $('fq-shortcut-hint');
  const btnSteerNow = $('btn-steer-now');
  const btnPinTop = $('btn-pin-top');
  const btnEnqueue = $('btn-enqueue');

  const toastEl = $('fq-toast');
  const toastMsg = $('fq-toast-msg');
  const toastActionBtn = $('fq-toast-action');

  // ==========================================================================
  // 3. Bridge, Fetch, Attachment Loader & Helpers
  // ==========================================================================

  function isImeComposing(e) {
    return Boolean(e.isComposing || e.keyCode === 229);
  }

  function currentLang() {
    const pref = appState?.settings?.lang || 'auto';
    if (pref === 'zh' || pref === 'en') return pref;
    const nav = (navigator.language || 'zh-CN').toLowerCase();
    return nav.startsWith('zh') ? 'zh' : 'en';
  }

  function t(key, ...args) {
    const dict = I18N[currentLang()] || I18N.zh;
    const val = dict[key] ?? I18N.zh[key] ?? key;
    return typeof val === 'function' ? val(...args) : val;
  }

  function formatBytes(bytes) {
    const n = Number(bytes || 0);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function getRawFetch() {
    return window.sidecar?.fetch
      ? window.sidecar.fetch.bind(window.sidecar)
      : window.fetch.bind(window);
  }

  async function apiFetch(urlPath, options = {}) {
    const headers = { ...(options.headers || {}) };
    if (options.body && !headers['Content-Type']) {
      headers['Content-Type'] = 'application/json';
    }
    const res = await getRawFetch()(urlPath, { ...options, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data?.error) {
      throw new Error(data?.error || `HTTP ${res.status}`);
    }
    return data;
  }

  async function loadAttachmentBlobUrl(attId) {
    if (!attId) return '';
    if (blobUrlCache.has(attId)) return blobUrlCache.get(attId);
    try {
      const res = await getRawFetch()(`/api/attachment?id=${encodeURIComponent(attId)}`);
      if (!res.ok) return '';
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      blobUrlCache.set(attId, objUrl);
      return objUrl;
    } catch {
      return '';
    }
  }

  function openLightbox(srcUrl, caption = '') {
    if (!srcUrl) return;
    lightboxImg.src = srcUrl;
    lightboxCaption.textContent = caption;
    lightboxEl.classList.remove('hidden');
  }

  function readFileAsDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ''));
      reader.onerror = () => reject(new Error(`Failed to read ${file.name}`));
      reader.readAsDataURL(file);
    });
  }

  async function uploadFilesToServer(fileList) {
    const files = [...(fileList || [])].filter((f) => f && f.size > 0);
    if (!files.length) return [];

    showToast(t('toastUploading', files.length), { duration: 6000 });
    const uploaded = [];

    for (const file of files) {
      const dataBase64 = await readFileAsDataUrl(file);
      const safeName =
        file.name && file.name !== 'image.png'
          ? file.name
          : `clipboard_${new Date().toISOString().replace(/[:.]/g, '-')}.png`;
      try {
        const res = await apiFetch('/api/action', {
          method: 'POST',
          body: JSON.stringify({
            action: 'upload_attachment',
            filename: safeName,
            mimeType: file.type || '',
            dataBase64,
          }),
        });
        if (res?.attachment) {
          uploaded.push(res.attachment);
        }
      } catch (err) {
        if (String(err.message).includes('upload_attachment')) {
          throw new Error(t('toastNeedRestartForUpload'));
        }
        throw err;
      }
    }

    showToast(t('toastUploaded', uploaded.length), { duration: 2200 });
    return uploaded;
  }

  async function runMutation(payload, { optimisticUpdater = null } = {}) {
    mutationEpoch += 1;
    inFlightMutations += 1;
    if (optimisticUpdater && appState) {
      optimisticUpdater(appState);
      renderAll({ force: true });
    }
    try {
      const res = await apiFetch('/api/action', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      if (res?.state) {
        appState = res.state;
      }
      return res;
    } finally {
      inFlightMutations = Math.max(0, inFlightMutations - 1);
      renderAll({ force: true });
    }
  }

  function getActiveScope() {
    if (activeTab === 'global') return 'global';
    if (selectedSessionId && selectedSessionId !== '__new__') {
      return selectedSessionId;
    }
    return 'global';
  }

  function getQueueForScope(scope) {
    if (!appState?.queues) {
      return { scope, paused: false, pauseReason: '', items: [] };
    }
    return (
      appState.queues[scope] || {
        scope,
        title: scope === 'global' ? 'Global' : scope.slice(0, 8),
        paused: false,
        pauseReason: '',
        items: [],
      }
    );
  }

  function splitBatchClient(rawText) {
    const text = String(rawText || '').replace(/\r\n/g, '\n').trim();
    if (!text) return [];

    const codeBlocks = [];
    const masked = text.replace(/```[\s\S]*?```/g, (m) => {
      const idx = codeBlocks.length;
      codeBlocks.push(m);
      return `__FQ_CODE_BLOCK_${idx}__`;
    });
    const unmask = (str) => {
      let out = str;
      codeBlocks.forEach((blk, idx) => {
        out = out.split(`__FQ_CODE_BLOCK_${idx}__`).join(blk);
      });
      return out;
    };

    const hrParts = masked
      .split(/\n\s*---+\s*\n/)
      .map((s) => unmask(s).trim())
      .filter(Boolean);
    if (hrParts.length > 1) return hrParts;

    const lines = masked.split('\n');
    const checklistRe = /^\s*[-*+]\s*\[[ xX]?\]\s+(.+)$/;
    if (lines.filter((ln) => checklistRe.test(ln)).length >= 2) {
      const out = [];
      let cur = [];
      for (const ln of lines) {
        const m = ln.match(checklistRe);
        if (m) {
          if (cur.length) out.push(unmask(cur.join('\n')).trim());
          cur = [m[1].trim()];
        } else if (cur.length && ln.trim()) {
          cur.push(ln.trim());
        }
      }
      if (cur.length) out.push(unmask(cur.join('\n')).trim());
      return out.filter(Boolean);
    }

    const numberedRe = /^\s*(\d+)[.)、]\s+(.+)$/;
    if (lines.filter((ln) => numberedRe.test(ln)).length >= 2) {
      const out = [];
      let cur = [];
      for (const ln of lines) {
        const m = ln.match(numberedRe);
        if (m) {
          if (cur.length) out.push(unmask(cur.join('\n')).trim());
          cur = [m[2].trim()];
        } else if (cur.length) {
          cur.push(ln);
        }
      }
      if (cur.length) out.push(unmask(cur.join('\n')).trim());
      return out.filter(Boolean);
    }

    const bulletRe = /^\s*[-*•]\s+(.+)$/;
    if (lines.filter((ln) => bulletRe.test(ln)).length >= 2) {
      const out = [];
      let cur = [];
      for (const ln of lines) {
        const m = ln.match(bulletRe);
        if (m) {
          if (cur.length) out.push(unmask(cur.join('\n')).trim());
          cur = [m[1].trim()];
        } else if (cur.length && ln.trim()) {
          cur.push(ln.trim());
        }
      }
      if (cur.length) out.push(unmask(cur.join('\n')).trim());
      return out.filter(Boolean);
    }

    const paras = masked
      .split(/\n\s*\n/)
      .map((p) => unmask(p).trim())
      .filter(Boolean);
    if (paras.length > 1) return paras;

    if (codeBlocks.length > 0) return [text];

    const nonEmpty = lines.map((l) => l.trim()).filter(Boolean);
    return nonEmpty.length > 1 ? nonEmpty : [text];
  }

  function showToast(message, { actionLabel = '', onAction = null, duration = 4200 } = {}) {
    if (toastTimer) clearTimeout(toastTimer);
    toastMsg.textContent = message;
    if (actionLabel && typeof onAction === 'function') {
      toastActionBtn.textContent = actionLabel;
      toastActionBtn.classList.remove('hidden');
      toastActionBtn.onclick = () => {
        toastEl.classList.add('hidden');
        onAction();
      };
    } else {
      toastActionBtn.classList.add('hidden');
      toastActionBtn.onclick = null;
    }
    toastEl.classList.remove('hidden');
    toastTimer = setTimeout(() => {
      toastEl.classList.add('hidden');
    }, duration);
  }

  function buildClientFallbackDispatchText(promptText, attachments) {
    const base = String(promptText || '').trim();
    const atts = attachments || [];
    if (!atts.length) return base;
    const lines = [
      '<ATTACHED_FILES>',
      '用户随本条指令附带了以下本地图片/附件文件，请先调用 `read_file` 工具查看内容后再回答：',
      ...atts.map((a) => `- [${a.isImage ? '图片' : '附件'}: ${a.name}]: ${a.path}`),
      '</ATTACHED_FILES>',
    ];
    return base ? `${base}\n\n${lines.join('\n')}` : lines.join('\n');
  }

  /**
   * 3-Step Deterministic Dispatch:
   * 1. Stage left-chat inline visual echo (`stage_echo`) & materialize attachments BEFORE sending
   * 2. Dispatch prompt + `<ATTACHED_FILES>` to host (`window.sidecar.agent.sendMessage` or `agentapi`)
   * 3. If dispatch fails, roll back `stage_echo` cleanly (`cancel_echo`)
   */
  async function stageAndDispatchToHost({
    promptText = '',
    note = '',
    attachments = [],
    via = 'ui_send',
    forceNewSession = false,
  }) {
    const cleaned = String(promptText || '').trim();
    const atts = Array.isArray(attachments) ? attachments : [];
    if (!cleaned && atts.length === 0) {
      throw new Error(t('toastEmptyInput'));
    }

    const targetId =
      forceNewSession || !selectedSessionId || selectedSessionId === '__new__'
        ? ''
        : selectedSessionId;

    let echoId = '';
    let dispatchText = buildClientFallbackDispatchText(cleaned, atts);
    let materializedAtts = atts;

    if (targetId) {
      try {
        const staged = await apiFetch('/api/action', {
          method: 'POST',
          body: JSON.stringify({
            action: 'stage_echo',
            targetSessionId: targetId,
            prompt: cleaned || '请查看附带的图片/文件并处理。',
            note,
            attachments: atts,
            via,
          }),
        });
        echoId = staged?.echoId || '';
        if (staged?.dispatchText) dispatchText = staged.dispatchText;
        if (Array.isArray(staged?.attachments)) materializedAtts = staged.attachments;
      } catch {
        // Fallback smoothly if running older sidecar process before window reload
      }
    }

    try {
      if (!targetId) {
        await apiFetch('/api/action', {
          method: 'POST',
          body: JSON.stringify({
            action: 'dispatch_agentapi',
            mode: 'new-conversation',
            prompt: dispatchText,
            title: (cleaned || atts[0]?.name || 'Task').slice(0, 40),
          }),
        });
        return { mode: 'new-conversation', sessionId: '', attachments: materializedAtts };
      }

      if (window.sidecar?.agent?.sendMessage) {
        await window.sidecar.agent.sendMessage(dispatchText, targetId);
        return { mode: 'sidecar_bridge', sessionId: targetId, attachments: materializedAtts };
      }

      await apiFetch('/api/action', {
        method: 'POST',
        body: JSON.stringify({
          action: 'dispatch_agentapi',
          mode: 'send-message',
          targetSessionId: targetId,
          prompt: dispatchText,
        }),
      });
      return { mode: 'agentapi', sessionId: targetId, attachments: materializedAtts };
    } catch (err) {
      if (echoId && targetId) {
        await apiFetch('/api/action', {
          method: 'POST',
          body: JSON.stringify({
            action: 'cancel_echo',
            targetSessionId: targetId,
            echoId,
          }),
        }).catch(() => {});
      }
      throw err;
    }
  }

  // ==========================================================================
  // 4. Attachment Chip Renderer (Shared across Composer, Cards & History)
  // ==========================================================================

  function createAttachmentChipEl(att, { onRemove = null } = {}) {
    const chip = document.createElement('div');
    chip.className = 'fq-att-chip';
    chip.title = `${att.name} (${formatBytes(att.size)})`;

    if (att.isImage) {
      const img = document.createElement('img');
      img.className = 'fq-att-thumb';
      img.alt = att.name;
      void loadAttachmentBlobUrl(att.id).then((url) => {
        if (url) {
          img.src = url;
          img.addEventListener('click', (e) => {
            e.stopPropagation();
            openLightbox(url, `${att.name} (${formatBytes(att.size)})`);
          });
        }
      });
      chip.appendChild(img);
    } else {
      const icon = document.createElement('span');
      icon.className = 'fq-att-icon';
      icon.textContent = att.mimeType?.includes('pdf') ? '📕' : '📄';
      chip.appendChild(icon);
    }

    const info = document.createElement('div');
    info.className = 'fq-att-info';

    const nameEl = document.createElement('span');
    nameEl.className = 'fq-att-name';
    nameEl.textContent = att.name;

    const sizeEl = document.createElement('span');
    sizeEl.className = 'fq-att-size';
    sizeEl.textContent = formatBytes(att.size);

    info.appendChild(nameEl);
    info.appendChild(sizeEl);
    chip.appendChild(info);

    if (typeof onRemove === 'function') {
      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.className = 'fq-att-remove';
      rmBtn.textContent = '✕';
      rmBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        onRemove();
      });
      chip.appendChild(rmBtn);
    }

    return chip;
  }

  function renderComposerAttachments() {
    composerAttStrip.innerHTML = '';
    if (!stagedAttachments.length) {
      composerAttStrip.classList.add('hidden');
      return;
    }
    composerAttStrip.classList.remove('hidden');
    stagedAttachments.forEach((att, idx) => {
      composerAttStrip.appendChild(
        createAttachmentChipEl(att, {
          onRemove: () => {
            stagedAttachments.splice(idx, 1);
            renderComposerAttachments();
          },
        })
      );
    });
  }

  // ==========================================================================
  // 5. Theme & Static i18n
  // ==========================================================================

  function applyTheme() {
    const pref = appState?.settings?.theme || 'auto';
    document.body.classList.remove('theme-dark', 'theme-light');
    if (pref === 'dark') {
      document.documentElement.classList.add('dark');
      document.body.classList.add('theme-dark');
    } else if (pref === 'light') {
      document.documentElement.classList.remove('dark');
      document.body.classList.add('theme-light');
    } else {
      const prefersDark =
        window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      if (!document.documentElement.classList.contains('dark') && prefersDark) {
        document.body.classList.add('theme-dark');
      }
    }
  }

  function applyStaticI18n() {
    const lang = currentLang();
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';

    document.querySelectorAll('[data-i18n]').forEach((node) => {
      const key = node.getAttribute('data-i18n');
      if (key) node.textContent = t(key);
    });

    btnTogglePause.title = t('togglePauseTip');
    btnLang.textContent = t('langBtnLabel');
    btnLang.title = t('langBtnTip');
    btnTheme.title = t('themeTip');
    btnSettings.title = t('settingsTip');
    btnAddRecipe.title = t('addTemplateTip');
    btnAttach.title = t('attachBtnTip');
    txtRecipeLabel.placeholder = t('recipeNamePh');

    const curPrio = selPriority.value || 'normal';
    selPriority.innerHTML = '';
    for (const [val, labelKey] of [
      ['normal', 'prioNormal'],
      ['high', 'prioHigh'],
      ['check', 'prioCheck'],
    ]) {
      const opt = document.createElement('option');
      opt.value = val;
      opt.textContent = t(labelKey);
      selPriority.appendChild(opt);
    }
    selPriority.value = curPrio;

    chkEnqueueHeld.parentElement.title = t('holdCheckTip');
    txtNote.placeholder = t('notePh');
    updateComposerModeUI();
  }

  function updateComposerModeUI() {
    btnModeSingle.classList.toggle('active', composerMode === 'single');
    btnModeBatch.classList.toggle('active', composerMode === 'batch');

    if (composerMode === 'batch') {
      txtPrompt.placeholder = t('promptBatchPh');
      const parts = splitBatchClient(txtPrompt.value);
      badgeBatchPreview.textContent = String(parts.length);
      badgeBatchPreview.classList.toggle('hidden', parts.length === 0);
      shortcutHint.innerHTML = t('shortcutBatch', parts.length);
      btnEnqueue.textContent = parts.length > 1 ? t('enqueueBatchBtn', parts.length) : t('enqueueBtn');
      if (parts.length > 1) {
        batchPreviewBox.innerHTML = '';
        parts.forEach((p, idx) => {
          const row = document.createElement('div');
          row.className = 'fq-batch-preview-item';
          row.textContent = `#${idx + 1}  ${p.replace(/\s+/g, ' ')}`;
          batchPreviewBox.appendChild(row);
        });
        batchPreviewBox.classList.remove('hidden');
      } else {
        batchPreviewBox.classList.add('hidden');
      }
    } else {
      txtPrompt.placeholder = t('promptSinglePh');
      badgeBatchPreview.classList.add('hidden');
      batchPreviewBox.classList.add('hidden');
      shortcutHint.innerHTML = t('shortcutSingle');
      btnEnqueue.textContent = t('enqueueBtn');
    }
  }

  // ==========================================================================
  // 6. Rendering Engine
  // ==========================================================================

  function computeRenderSignature() {
    return JSON.stringify({
      u: appState?.updatedAt,
      tab: activeTab,
      sess: selectedSessionId,
      lang: currentLang(),
      theme: appState?.settings?.theme,
      edit: editingItemId,
      exp: Array.from(expandedCardIds),
    });
  }

  function renderSessionSelector() {
    const sessionsMap = appState?.sessions || {};
    const list = Object.values(sessionsMap).sort((a, b) =>
      String(b.updatedAt || '').localeCompare(String(a.updatedAt || ''))
    );

    if (!selectedSessionId) {
      if (hostConversationId) {
        selectedSessionId = hostConversationId;
      } else if (list.length > 0) {
        selectedSessionId = list[0].id;
      } else {
        selectedSessionId = '__new__';
      }
    }

    selSession.innerHTML = '';
    const seen = new Set();

    if (hostConversationId) {
      const meta = sessionsMap[hostConversationId];
      const opt = document.createElement('option');
      opt.value = hostConversationId;
      const dot = meta?.status === 'running' ? '⚡ ' : '● ';
      const title = meta?.title || `Session ${hostConversationId.slice(0, 8)}`;
      opt.textContent = `${dot}${title} (${t('currentHostTag')})`;
      selSession.appendChild(opt);
      seen.add(hostConversationId);
    }

    for (const s of list) {
      if (seen.has(s.id)) continue;
      const qCount = appState?.queues?.[s.id]?.items?.length || 0;
      const opt = document.createElement('option');
      opt.value = s.id;
      const dot = s.status === 'running' ? '⚡ ' : '● ';
      const suffix = qCount > 0 ? ` [${qCount}]` : '';
      opt.textContent = `${dot}${s.title || s.id.slice(0, 8)}${suffix}`;
      selSession.appendChild(opt);
      seen.add(s.id);
    }

    const newOpt = document.createElement('option');
    newOpt.value = '__new__';
    newOpt.textContent = t('newSessionOpt');
    selSession.appendChild(newOpt);

    if ([...selSession.options].some((o) => o.value === selectedSessionId)) {
      selSession.value = selectedSessionId;
    } else {
      selectedSessionId = selSession.options[0]?.value || '__new__';
      selSession.value = selectedSessionId;
    }

    if (selectedSessionId === '__new__') {
      elSessionStatus.textContent = t('sessionNewMode');
    } else {
      const sessMeta = sessionsMap[selectedSessionId];
      elSessionStatus.textContent =
        sessMeta?.status === 'running' ? t('sessionRunning') : t('sessionIdle');
    }
  }

  function renderRecipes() {
    recipesList.innerHTML = '';
    const lang = currentLang();
    const recipes = appState?.settings?.recipes || [];

    for (const r of recipes) {
      const localized = BUILTIN_RECIPE_I18N[r.id]?.[lang];
      const label = localized ? localized.label : r.label;
      const prompt = localized ? localized.prompt : r.prompt;

      const pill = document.createElement('button');
      pill.type = 'button';
      pill.className = 'fq-recipe-pill';
      pill.title = t('recipeClickTip');

      const textSpan = document.createElement('span');
      textSpan.textContent = label;
      pill.appendChild(textSpan);

      if (!BUILTIN_RECIPE_I18N[r.id]) {
        const delSpan = document.createElement('span');
        delSpan.className = 'fq-recipe-del';
        delSpan.textContent = '✕';
        delSpan.addEventListener('click', async (ev) => {
          ev.stopPropagation();
          const nextRecipes = (appState?.settings?.recipes || []).filter((x) => x.id !== r.id);
          await runMutation({ action: 'settings', recipes: nextRecipes });
        });
        pill.appendChild(delSpan);
      }

      pill.addEventListener('click', async (ev) => {
        if (ev.shiftKey) {
          await enqueuePrompts([prompt], { position: 'end', source: 'recipe' });
        } else {
          txtPrompt.value = txtPrompt.value.trim()
            ? `${txtPrompt.value.trim()}\n${prompt}`
            : prompt;
          autoResizePrompt();
          updateComposerModeUI();
          txtPrompt.focus();
        }
      });

      recipesList.appendChild(pill);
    }
  }

  function renderQueueCards(scope) {
    const q = getQueueForScope(scope);
    const items = q.items || [];
    viewport.innerHTML = '';

    if (items.length === 0) {
      toolbar.classList.add('hidden');
      const empty = document.createElement('div');
      empty.className = 'fq-empty';
      empty.innerHTML = `
        <div class="fq-empty-icon">✦</div>
        <div class="fq-empty-title"></div>
        <div class="fq-empty-desc"></div>
        <button type="button" class="fq-chip-btn is-accent" style="margin-top:12px; padding:5px 11px; font-size:11.5px;"></button>
      `;
      empty.querySelector('.fq-empty-title').textContent = t('emptyQueueTitle');
      empty.querySelector('.fq-empty-desc').textContent = t('emptyQueueDesc');
      const sampleBtn = empty.querySelector('button');
      sampleBtn.textContent = t('trySampleBtn');
      sampleBtn.addEventListener('click', async () => {
        const samples =
          currentLang() === 'en'
            ? [
                '1. Review current module architecture and list edge cases',
                '2. Implement unit tests for core logic',
                '3. Update README documentation with usage examples',
              ]
            : [
                '第一步：梳理当前模块边界条件与异常处理逻辑',
                '第二步：为核心函数补充单元测试并运行验证',
                '第三步：同步更新 README 接口说明文档',
              ];
        await runMutation({
          action: 'add',
          scope,
          prompts: samples,
          status: 'held',
          source: 'sample',
        });
      });
      viewport.appendChild(empty);
      return;
    }

    toolbar.classList.remove('hidden');
    const firstReadyIdx = items.findIndex((it) => it.status === 'ready');
    const allHeld = firstReadyIdx === -1;
    btnToggleAllHold.textContent = allHeld ? t('allReadyBtn') : t('allHoldBtn');
    btnExportMd.title = t('exportMdTip');

    if (allHeld) {
      btnDispatchNext.disabled = true;
      lblDispatchNext.textContent = t('noReadyBtn');
    } else {
      btnDispatchNext.disabled = false;
      lblDispatchNext.textContent =
        selectedSessionId === '__new__' ? t('dispatchNewBtn') : t('dispatchFirstBtn');
    }

    items.forEach((item, idx) => {
      const isNext = idx === firstReadyIdx && !q.paused;
      const isHeld = item.status === 'held';
      const isFlashing = flashItemId === item.id;
      const card = document.createElement('article');
      card.className = `fq-card${isNext ? ' is-next' : ''}${isHeld ? ' is-held' : ''}${isFlashing ? ' is-flashing' : ''}`;
      card.dataset.id = item.id;
      card.dataset.index = String(idx);
      card.tabIndex = 0;

      card.addEventListener('pointerdown', (ev) => {
        if (ev.target.closest('button, input, textarea, select, a, img')) return;
        startPointerDrag(ev, card, scope);
      });

      if (editingItemId === item.id) {
        renderInlineEditor(card, scope, item);
        viewport.appendChild(card);
        return;
      }

      card.addEventListener('keydown', (ev) => {
        if (ev.target !== card || isImeComposing(ev)) return;
        if (ev.altKey && ev.key === 'ArrowUp' && idx > 0) {
          ev.preventDefault();
          void moveCard(scope, item.id, 'up');
        } else if (ev.altKey && ev.key === 'ArrowDown' && idx < items.length - 1) {
          ev.preventDefault();
          void moveCard(scope, item.id, 'down');
        } else if (ev.altKey && ev.key === 'Home' && idx > 0) {
          ev.preventDefault();
          void moveCard(scope, item.id, 'top');
        } else if (ev.key === 'e' || ev.key === 'Enter') {
          ev.preventDefault();
          editingItemId = item.id;
          renderAll({ force: true });
        } else if (ev.key === ' ') {
          ev.preventDefault();
          void toggleHoldCard(scope, item);
        } else if (ev.key === 'Backspace' || ev.key === 'Delete') {
          ev.preventDefault();
          void deleteCard(scope, item.id);
        }
      });

      const topRow = document.createElement('div');
      topRow.className = 'fq-card-top';

      const badges = document.createElement('div');
      badges.className = 'fq-card-badges';

      const grip = document.createElement('span');
      grip.className = 'fq-drag-handle';
      grip.textContent = '⋮⋮';
      grip.title = t('dragGripTip');
      badges.appendChild(grip);

      const rank = document.createElement('span');
      rank.className = 'fq-rank-pill';
      rank.textContent = `#${idx + 1}`;
      badges.appendChild(rank);

      if (isNext) {
        const nextPill = document.createElement('span');
        nextPill.className = 'fq-next-tag';
        nextPill.textContent = t('nextTag');
        badges.appendChild(nextPill);
      } else if (isHeld) {
        const heldPill = document.createElement('span');
        heldPill.className = 'fq-held-tag';
        heldPill.textContent = t('heldTag');
        badges.appendChild(heldPill);
      }

      if (item.priority === 'high') {
        const pTag = document.createElement('span');
        pTag.className = 'fq-prio-tag fq-prio-high';
        pTag.textContent = t('prioHighShort');
        badges.appendChild(pTag);
      } else if (item.priority === 'check') {
        const pTag = document.createElement('span');
        pTag.className = 'fq-prio-tag fq-prio-check';
        pTag.textContent = t('prioCheckShort');
        badges.appendChild(pTag);
      }

      const quickActs = document.createElement('div');
      quickActs.className = 'fq-card-actions';

      if (idx > 0) {
        quickActs.appendChild(makeActBtn('↑', '', () => moveCard(scope, item.id, 'up')));
      }
      if (idx < items.length - 1) {
        quickActs.appendChild(makeActBtn('↓', '', () => moveCard(scope, item.id, 'down')));
      }

      quickActs.appendChild(
        makeActBtn(t('actCopy'), t('actCopyTip'), async () => {
          try {
            await navigator.clipboard.writeText(item.prompt);
            showToast(t('toastCopied'), { duration: 2000 });
          } catch {
            // ignore
          }
        })
      );

      quickActs.appendChild(
        makeActBtn('✕', t('actDeleteTip'), () => deleteCard(scope, item.id), 'is-delete')
      );

      topRow.appendChild(badges);
      topRow.appendChild(quickActs);
      card.appendChild(topRow);

      // Prompt Text
      const lineCount = item.prompt.split('\n').length;
      const isLong = lineCount > 4 || item.prompt.length > 220;
      const isExpanded = expandedCardIds.has(item.id);

      const promptDiv = document.createElement('div');
      promptDiv.className = `fq-card-prompt${isLong && !isExpanded ? ' is-clamped' : ''}`;
      promptDiv.textContent = item.prompt;
      promptDiv.addEventListener('dblclick', () => {
        editingItemId = item.id;
        renderAll({ force: true });
      });
      card.appendChild(promptDiv);

      if (isLong) {
        const expBtn = document.createElement('button');
        expBtn.type = 'button';
        expBtn.className = 'fq-expand-btn';
        expBtn.textContent = isExpanded ? t('collapseLess') : t('expandMore', lineCount);
        expBtn.addEventListener('click', () => {
          if (expandedCardIds.has(item.id)) expandedCardIds.delete(item.id);
          else expandedCardIds.add(item.id);
          renderAll({ force: true });
        });
        card.appendChild(expBtn);
      }

      // Attachments Gallery on Card
      if (Array.isArray(item.attachments) && item.attachments.length > 0) {
        const attWrap = document.createElement('div');
        attWrap.className = 'fq-card-attachments';
        for (const att of item.attachments) {
          attWrap.appendChild(createAttachmentChipEl(att));
        }
        card.appendChild(attWrap);
      }

      if (item.note) {
        const noteDiv = document.createElement('div');
        noteDiv.className = 'fq-card-note';
        noteDiv.textContent = `📌 ${item.note}`;
        card.appendChild(noteDiv);
      }

      // Card Footer
      const footer = document.createElement('div');
      footer.className = 'fq-card-footer';

      const fLeft = document.createElement('div');
      fLeft.className = 'fq-footer-left';

      fLeft.appendChild(
        makeChipBtn(t('actSteer'), t('actSteerTip'), () => steerSpecificItem(scope, item), 'is-accent')
      );

      if (idx > 0) {
        fLeft.appendChild(
          makeChipBtn(t('actPinTop'), t('actPinTopTip'), () => moveCard(scope, item.id, 'top'))
        );
      }

      fLeft.appendChild(
        makeChipBtn(
          isHeld ? t('actResume') : t('actHold'),
          t('actHoldTip'),
          () => toggleHoldCard(scope, item)
        )
      );

      const fRight = document.createElement('div');
      fRight.className = 'fq-footer-right';

      fRight.appendChild(
        makeChipBtn(t('actEdit'), '', () => {
          editingItemId = item.id;
          renderAll({ force: true });
        })
      );

      fRight.appendChild(
        makeChipBtn(t('actRecall'), t('actRecallTip'), () => recallCardToComposer(scope, item))
      );

      if (scope === 'global' && selectedSessionId && selectedSessionId !== '__new__') {
        fRight.appendChild(
          makeChipBtn(t('actMoveSession'), '', () =>
            transferCardScope(scope, item.id, selectedSessionId)
          )
        );
      } else if (scope !== 'global') {
        fRight.appendChild(
          makeChipBtn(t('actMoveGlobal'), '', () => transferCardScope(scope, item.id, 'global'))
        );
      }

      footer.appendChild(fLeft);
      footer.appendChild(fRight);
      card.appendChild(footer);

      viewport.appendChild(card);
    });
  }

  function renderInlineEditor(card, scope, item) {
    const box = document.createElement('div');
    box.className = 'fq-edit-box';

    let editAttachments = [...(item.attachments || [])];

    const ta = document.createElement('textarea');
    ta.className = 'fq-edit-textarea';
    ta.value = item.prompt;

    const editAttStrip = document.createElement('div');
    editAttStrip.className = 'fq-att-strip';
    const refreshEditAttStrip = () => {
      editAttStrip.innerHTML = '';
      editAttStrip.classList.toggle('hidden', editAttachments.length === 0);
      editAttachments.forEach((att, i) => {
        editAttStrip.appendChild(
          createAttachmentChipEl(att, {
            onRemove: () => {
              editAttachments.splice(i, 1);
              refreshEditAttStrip();
            },
          })
        );
      });
    };
    refreshEditAttStrip();

    // Support ⌘V image paste inside inline editor too!
    ta.addEventListener('paste', async (ev) => {
      const files = [...(ev.clipboardData?.files || [])];
      if (!files.length) return;
      ev.preventDefault();
      try {
        const added = await uploadFilesToServer(files);
        editAttachments.push(...added);
        refreshEditAttStrip();
      } catch (err) {
        showToast(err.message);
      }
    });

    const metaRow = document.createElement('div');
    metaRow.className = 'fq-edit-row';

    const prioSel = document.createElement('select');
    prioSel.className = 'fq-meta-select';
    for (const [val, key] of [
      ['normal', 'prioNormal'],
      ['high', 'prioHigh'],
      ['check', 'prioCheck'],
    ]) {
      const opt = document.createElement('option');
      opt.value = val;
      opt.textContent = t(key);
      prioSel.appendChild(opt);
    }
    prioSel.value = item.priority || 'normal';

    const noteIn = document.createElement('input');
    noteIn.type = 'text';
    noteIn.className = 'fq-edit-note';
    noteIn.placeholder = t('editNotePh');
    noteIn.value = item.note || '';

    const addAttBtn = makeChipBtn(t('editAddAttBtn'), '', () => {
      filePickCallback = (uploaded) => {
        editAttachments.push(...uploaded);
        refreshEditAttStrip();
      };
      filePicker.click();
    });

    metaRow.appendChild(prioSel);
    metaRow.appendChild(noteIn);
    metaRow.appendChild(addAttBtn);

    const actRow = document.createElement('div');
    actRow.className = 'fq-edit-actions';

    const cancelBtn = makeChipBtn(t('cancelBtn'), '', () => {
      editingItemId = null;
      renderAll({ force: true });
    });

    const saveEdit = async () => {
      const nextPrompt = ta.value.trim();
      if (!nextPrompt && editAttachments.length === 0) {
        showToast(t('toastEmptyInput'));
        return;
      }
      editingItemId = null;
      await runMutation(
        {
          action: 'update',
          scope,
          itemId: item.id,
          prompt: nextPrompt,
          note: noteIn.value.trim(),
          priority: prioSel.value,
          attachments: editAttachments,
        },
        {
          optimisticUpdater: (s) => {
            const target = s.queues?.[scope]?.items?.find((x) => x.id === item.id);
            if (target) {
              target.prompt = nextPrompt || target.prompt;
              target.note = noteIn.value.trim();
              target.priority = prioSel.value;
              target.attachments = editAttachments;
            }
          },
        }
      );
    };

    const saveBtn = makeChipBtn(t('saveBtn'), '', saveEdit, 'is-accent');

    ta.addEventListener('keydown', (ev) => {
      if (isImeComposing(ev)) return;
      if (ev.key === 'Escape') {
        ev.preventDefault();
        editingItemId = null;
        renderAll({ force: true });
      } else if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey || !ev.shiftKey)) {
        ev.preventDefault();
        void saveEdit();
      }
    });

    actRow.appendChild(cancelBtn);
    actRow.appendChild(saveBtn);

    box.appendChild(ta);
    box.appendChild(editAttStrip);
    box.appendChild(metaRow);
    box.appendChild(actRow);
    card.appendChild(box);

    requestAnimationFrame(() => {
      ta.focus();
      ta.setSelectionRange(ta.value.length, ta.value.length);
    });
  }

  function renderHistory() {
    viewport.innerHTML = '';
    const history = appState?.history || [];

    if (history.length === 0) {
      toolbar.classList.add('hidden');
      const empty = document.createElement('div');
      empty.className = 'fq-empty';
      empty.innerHTML = `
        <div class="fq-empty-icon">🕒</div>
        <div class="fq-empty-title"></div>
        <div class="fq-empty-desc"></div>
      `;
      empty.querySelector('.fq-empty-title').textContent = t('emptyHistoryTitle');
      empty.querySelector('.fq-empty-desc').textContent = t('emptyHistoryDesc');
      viewport.appendChild(empty);
      return;
    }

    toolbar.classList.add('hidden');
    const clearRow = document.createElement('div');
    clearRow.style.cssText = 'display:flex; justify-content:flex-end; margin-bottom:2px;';
    const clearHistBtn = document.createElement('button');
    clearHistBtn.type = 'button';
    clearHistBtn.className = 'fq-ghost-btn is-danger';
    clearHistBtn.textContent = t('clearHistoryBtn');
    clearHistBtn.addEventListener('click', async () => {
      await runMutation({ action: 'clear_history' });
    });
    clearRow.appendChild(clearHistBtn);
    viewport.appendChild(clearRow);

    for (const h of history) {
      const card = document.createElement('article');
      card.className = 'fq-card';

      const top = document.createElement('div');
      top.className = 'fq-card-top';

      const meta = document.createElement('div');
      meta.className = 'fq-history-meta';

      const viaSpan = document.createElement('span');
      viaSpan.className = 'fq-via-pill';
      viaSpan.textContent =
        h.dispatchedVia === 'stop_hook'
          ? t('viaStopHook')
          : h.dispatchedVia === 'new_session'
          ? t('viaNewSession')
          : h.dispatchedVia === 'steer_now'
          ? t('viaSteer')
          : t('viaUiSend');
      meta.appendChild(viaSpan);

      if (h.dispatchedAt) {
        const tm = document.createElement('span');
        tm.textContent = new Date(h.dispatchedAt).toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        });
        meta.appendChild(tm);
      }

      top.appendChild(meta);
      card.appendChild(top);

      const promptDiv = document.createElement('div');
      promptDiv.className = 'fq-card-prompt is-clamped';
      promptDiv.textContent = h.prompt;
      card.appendChild(promptDiv);

      if (Array.isArray(h.attachments) && h.attachments.length > 0) {
        const attWrap = document.createElement('div');
        attWrap.className = 'fq-card-attachments';
        for (const att of h.attachments) {
          attWrap.appendChild(createAttachmentChipEl(att));
        }
        card.appendChild(attWrap);
      }

      const footer = document.createElement('div');
      footer.className = 'fq-card-footer';
      const fLeft = document.createElement('div');
      fLeft.className = 'fq-footer-left';

      const targetScope =
        selectedSessionId && selectedSessionId !== '__new__' ? selectedSessionId : 'global';

      fLeft.appendChild(
        makeChipBtn(
          t('requeueEnd'),
          '',
          async () => {
            await runMutation({
              action: 'requeue_history',
              scope: targetScope,
              historyId: h.id,
              position: 'end',
            });
            activeTab = targetScope === 'global' ? 'global' : 'session';
            showToast(t('toastAdded', 1, false));
          },
          'is-accent'
        )
      );

      fLeft.appendChild(
        makeChipBtn(t('requeueTop'), '', async () => {
          await runMutation({
            action: 'requeue_history',
            scope: targetScope,
            historyId: h.id,
            position: 'top',
          });
          activeTab = targetScope === 'global' ? 'global' : 'session';
          showToast(t('toastAdded', 1, true));
        })
      );

      fLeft.appendChild(
        makeChipBtn(t('actNewSess'), t('actNewSessTip'), async () => {
          await stageAndDispatchToHost({
            promptText: h.prompt,
            note: h.note || '',
            attachments: h.attachments || [],
            via: 'new_session',
            forceNewSession: true,
          });
          showToast(t('toastNewSession'));
        })
      );

      footer.appendChild(fLeft);
      card.appendChild(footer);
      viewport.appendChild(card);
    }
  }

  function renderAll({ force = false } = {}) {
    if (!appState || dragState) return;

    const sig = computeRenderSignature();
    if (!force && sig === lastRenderedSignature) return;
    lastRenderedSignature = sig;

    applyTheme();
    applyStaticI18n();
    renderSessionSelector();

    chkEchoChat.checked = Boolean(appState.settings?.echoToChat ?? true);
    chkPauseOnError.checked = Boolean(appState.settings?.pauseOnError ?? true);
    chkRequireIdle.checked = Boolean(appState.settings?.requireFullyIdle ?? true);
    chkConsumeGlobal.checked = Boolean(appState.settings?.consumeGlobalQueue ?? true);

    const sessScope =
      selectedSessionId && selectedSessionId !== '__new__' ? selectedSessionId : null;
    const sessItems = sessScope ? getQueueForScope(sessScope).items : [];
    const globalItems = getQueueForScope('global').items;

    badgeSessionCount.textContent = String(sessItems.length);
    badgeGlobalCount.textContent = String(globalItems.length);
    badgeHistoryCount.textContent = String((appState.history || []).length);

    document.querySelectorAll('.fq-tab').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.tab === activeTab);
    });

    const effectiveScope = getActiveScope();
    const activeQ = getQueueForScope(effectiveScope);

    const isPaused = Boolean(activeQ.paused);
    btnTogglePause.classList.toggle('is-active', !isPaused);
    btnTogglePause.classList.toggle('is-paused', isPaused);
    lblPauseState.textContent = isPaused ? t('autoPaused') : t('autoActive');

    if (activeTab !== 'history' && isPaused) {
      alertBanner.classList.remove('hidden');
      alertText.textContent = activeQ.pauseReason || t('pausedDefaultBanner');
    } else {
      alertBanner.classList.add('hidden');
    }

    renderRecipes();

    if (activeTab === 'history') {
      renderHistory();
    } else {
      renderQueueCards(effectiveScope);
    }
  }

  function makeActBtn(label, title, onClick, extraClass = '') {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `fq-act-btn ${extraClass}`.trim();
    b.textContent = label;
    if (title) b.title = title;
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      onClick();
    });
    return b;
  }

  function makeChipBtn(label, title, onClick, extraClass = '') {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `fq-chip-btn ${extraClass}`.trim();
    b.textContent = label;
    if (title) b.title = title;
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      onClick();
    });
    return b;
  }

  // ==========================================================================
  // 7. Whole-Card 60fps Pointer Drag-and-Drop Engine
  // ==========================================================================

  function startPointerDrag(ev, cardEl, scope) {
    if (ev.button !== 0 || editingItemId) return;
    const items = getQueueForScope(scope).items || [];
    if (items.length < 2) return;

    const pointerId = ev.pointerId;
    const startY = ev.clientY;
    const startX = ev.clientX;
    const cardRect = cardEl.getBoundingClientRect();
    const itemId = cardEl.dataset.id;
    const itemObj = items.find((x) => x.id === itemId);

    const state = {
      pointerId,
      scope,
      itemId,
      startX,
      startY,
      activated: false,
      ghostEl: null,
      targetIdx: Number(cardEl.dataset.index || 0),
    };

    const clearDropIndicators = () => {
      viewport.querySelectorAll('.fq-card').forEach((c) => {
        c.classList.remove('drop-before', 'drop-after');
      });
    };

    const onMove = (moveEv) => {
      if (moveEv.pointerId !== pointerId) return;
      const dy = moveEv.clientY - startY;
      const dx = moveEv.clientX - startX;

      if (!state.activated) {
        if (Math.hypot(dx, dy) < 5) return;
        state.activated = true;
        dragState = state;
        window.getSelection?.()?.removeAllRanges?.();
        try {
          cardEl.setPointerCapture(pointerId);
        } catch {
          // ignore
        }
        cardEl.classList.add('is-dragging');

        const ghost = document.createElement('div');
        ghost.className = 'fq-drag-ghost';
        ghost.style.width = `${Math.min(cardRect.width, window.innerWidth - 28)}px`;
        ghost.textContent = `⋮⋮ ${itemObj?.prompt?.replace(/\s+/g, ' ').slice(0, 60) || ''}`;
        document.body.appendChild(ghost);
        state.ghostEl = ghost;
      }

      if (state.ghostEl) {
        const gx = Math.max(12, Math.min(window.innerWidth - cardRect.width - 12, cardRect.left));
        const gy = Math.max(48, Math.min(window.innerHeight - 48, moveEv.clientY - 18));
        state.ghostEl.style.left = `${gx}px`;
        state.ghostEl.style.top = `${gy}px`;
      }

      const vpRect = viewport.getBoundingClientRect();
      if (moveEv.clientY < vpRect.top + 34) {
        viewport.scrollTop -= 8;
      } else if (moveEv.clientY > vpRect.bottom - 34) {
        viewport.scrollTop += 8;
      }

      clearDropIndicators();
      const cards = [...viewport.querySelectorAll('.fq-card[data-id]')];
      let chosenCard = null;
      let placeAfter = false;

      for (const c of cards) {
        const r = c.getBoundingClientRect();
        const midY = r.top + r.height / 2;
        if (moveEv.clientY < midY) {
          chosenCard = c;
          placeAfter = false;
          break;
        }
        chosenCard = c;
        placeAfter = true;
      }

      const fromIdx = Number(cardEl.dataset.index || 0);
      if (chosenCard && chosenCard.dataset.id !== itemId) {
        const cIdx = Number(chosenCard.dataset.index || 0);
        const rawTarget = placeAfter ? cIdx + 1 : cIdx;
        const effectiveInsert = rawTarget > fromIdx ? rawTarget - 1 : rawTarget;
        state.targetIdx = rawTarget;
        if (effectiveInsert !== fromIdx) {
          chosenCard.classList.add(placeAfter ? 'drop-after' : 'drop-before');
        }
      } else {
        state.targetIdx = fromIdx;
      }
    };

    const cleanup = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onCancel);
      window.removeEventListener('keydown', onEsc);
      clearDropIndicators();
      cardEl.classList.remove('is-dragging');
      if (state.ghostEl) state.ghostEl.remove();
      dragState = null;
    };

    const onCancel = () => {
      cleanup();
      renderAll({ force: true });
    };

    const onEsc = (keyEv) => {
      if (keyEv.key === 'Escape') onCancel();
    };

    const onUp = async (upEv) => {
      if (upEv.pointerId !== pointerId) return;
      const wasActivated = state.activated;
      const rawTargetIdx = state.targetIdx;
      cleanup();

      if (!wasActivated) return;

      const curItems = [...(getQueueForScope(scope).items || [])];
      const fromIdx = curItems.findIndex((x) => x.id === itemId);
      if (fromIdx === -1) return;

      const [moved] = curItems.splice(fromIdx, 1);
      const insertAt = Math.max(
        0,
        Math.min(curItems.length, rawTargetIdx > fromIdx ? rawTargetIdx - 1 : rawTargetIdx)
      );
      if (insertAt === fromIdx) {
        renderAll({ force: true });
        return;
      }
      curItems.splice(insertAt, 0, moved);
      const orderedIds = curItems.map((x) => x.id);

      await runMutation(
        { action: 'reorder', scope, orderedIds },
        {
          optimisticUpdater: (s) => {
            if (s.queues?.[scope]) s.queues[scope].items = curItems;
          },
        }
      );
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onCancel);
    window.addEventListener('keydown', onEsc);
  }

  // ==========================================================================
  // 8. Queue Action Handlers
  // ==========================================================================

  async function enqueuePrompts(prompts, { position = 'end', attachments = [], source = 'ui' } = {}) {
    const scope = getActiveScope();
    if (activeTab === 'history') {
      activeTab = scope === 'global' ? 'global' : 'session';
    }
    const priority = selPriority.value || 'normal';
    const status = chkEnqueueHeld.checked ? 'held' : 'ready';
    const note = txtNote.value.trim();

    const res = await runMutation({
      action: 'add',
      scope,
      prompts,
      position,
      priority,
      status,
      note,
      attachments,
      source,
    });
    const addedFirst = res?.created?.[0]?.id;
    if (addedFirst) {
      flashItemId = addedFirst;
      renderAll({ force: true });
      const targetCard = viewport.querySelector(`.fq-card[data-id="${addedFirst}"]`);
      if (targetCard) targetCard.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      setTimeout(() => {
        if (flashItemId === addedFirst) flashItemId = null;
      }, 900);
    }

    showToast(t('toastAdded', res?.created?.length || prompts.length || 1, position === 'top'));
  }

  async function submitFromComposer({ mode = 'end' } = {}) {
    const raw = txtPrompt.value.trim();
    const atts = [...stagedAttachments];
    if (!raw && atts.length === 0) {
      showToast(t('toastEmptyInput'));
      txtPrompt.focus();
      return;
    }

    if (mode === 'steer') {
      try {
        const res = await stageAndDispatchToHost({
          promptText: raw,
          note: txtNote.value.trim(),
          attachments: atts,
          via: 'steer_now',
        });
        await runMutation({
          action: 'record_history',
          scope: getActiveScope(),
          targetSessionId: res.sessionId,
          prompt: raw || '请查看附带的图片/文件并处理。',
          note: txtNote.value.trim(),
          priority: 'high',
          attachments: res.attachments,
          via: res.mode === 'new-conversation' ? 'new_session' : 'steer_now',
        });
        txtPrompt.value = '';
        txtNote.value = '';
        stagedAttachments = [];
        renderComposerAttachments();
        autoResizePrompt();
        updateComposerModeUI();
        showToast(res.mode === 'new-conversation' ? t('toastNewSession') : t('toastSteered'));
      } catch (err) {
        showToast(err.message);
      }
      return;
    }

    const prompts = composerMode === 'batch' && raw ? splitBatchClient(raw) : raw ? [raw] : [];
    txtPrompt.value = '';
    txtNote.value = '';
    stagedAttachments = [];
    chkEnqueueHeld.checked = false;
    renderComposerAttachments();
    autoResizePrompt();
    updateComposerModeUI();
    await enqueuePrompts(prompts, {
      position: mode === 'top' ? 'top' : 'end',
      attachments: atts,
      source: composerMode === 'batch' ? 'batch' : 'ui',
    });
  }

  async function moveCard(scope, itemId, direction) {
    await runMutation(
      { action: 'reorder', scope, itemId, direction },
      {
        optimisticUpdater: (s) => {
          const arr = s.queues?.[scope]?.items;
          if (!arr) return;
          const idx = arr.findIndex((x) => x.id === itemId);
          if (idx === -1) return;
          const [it] = arr.splice(idx, 1);
          const nextIdx =
            direction === 'top'
              ? 0
              : direction === 'bottom'
              ? arr.length
              : direction === 'up'
              ? Math.max(0, idx - 1)
              : Math.min(arr.length, idx + 1);
          arr.splice(nextIdx, 0, it);
        },
      }
    );
  }

  async function toggleHoldCard(scope, item) {
    const nextStatus = item.status === 'held' ? 'ready' : 'held';
    await runMutation(
      { action: 'update', scope, itemId: item.id, status: nextStatus },
      {
        optimisticUpdater: (s) => {
          const target = s.queues?.[scope]?.items?.find((x) => x.id === item.id);
          if (target) target.status = nextStatus;
        },
      }
    );
  }

  async function transferCardScope(fromScope, itemId, targetScope) {
    await runMutation({ action: 'update', scope: fromScope, itemId, targetScope });
  }

  async function deleteCard(scope, itemId) {
    const res = await runMutation(
      { action: 'remove', scope, itemId },
      {
        optimisticUpdater: (s) => {
          const q = s.queues?.[scope];
          if (q) q.items = q.items.filter((x) => x.id !== itemId);
        },
      }
    );
    showToast(t('toastDeleted', res?.count || 1), {
      actionLabel: t('undoLabel'),
      onAction: async () => {
        await runMutation({ action: 'undo', scope });
        showToast(t('toastUndone'));
      },
    });
  }

  async function recallCardToComposer(scope, item) {
    await runMutation({ action: 'remove', scope, itemId: item.id });
    txtPrompt.value = item.prompt;
    txtNote.value = item.note || '';
    selPriority.value = item.priority || 'normal';
    chkEnqueueHeld.checked = item.status === 'held';
    stagedAttachments = [...(item.attachments || [])];
    composerMode = 'single';
    renderComposerAttachments();
    autoResizePrompt();
    updateComposerModeUI();
    txtPrompt.focus();
    showToast(t('toastRecalled'), { duration: 2400 });
  }

  async function steerSpecificItem(scope, item) {
    try {
      const res = await stageAndDispatchToHost({
        promptText: item.prompt,
        note: item.note || '',
        attachments: item.attachments || [],
        via: 'steer_now',
      });
      await runMutation({
        action: 'pop',
        scope,
        itemId: item.id,
        targetSessionId: res.sessionId,
        via: res.mode === 'new-conversation' ? 'new_session' : 'steer_now',
      });
      showToast(res.mode === 'new-conversation' ? t('toastNewSession') : t('toastSteered'));
    } catch (err) {
      showToast(err.message);
    }
  }

  async function dispatchFirstReady() {
    const scope = getActiveScope();
    const q = getQueueForScope(scope);
    const firstReady = (q.items || []).find((it) => it.status === 'ready');
    if (!firstReady) return;

    btnDispatchNext.disabled = true;
    try {
      const res = await stageAndDispatchToHost({
        promptText: firstReady.prompt,
        note: firstReady.note || '',
        attachments: firstReady.attachments || [],
        via: 'ui_send',
      });
      await runMutation({
        action: 'pop',
        scope,
        itemId: firstReady.id,
        targetSessionId: res.sessionId,
        via: res.mode === 'new-conversation' ? 'new_session' : 'ui_send',
      });
      showToast(
        res.mode === 'new-conversation' ? t('toastNewSession') : t('toastDispatchedFirst')
      );
    } catch (err) {
      btnDispatchNext.disabled = false;
      showToast(err.message);
    }
  }

  // ==========================================================================
  // 9. Event Wiring & External File Paste / Drop
  // ==========================================================================

  function autoResizePrompt() {
    txtPrompt.style.height = 'auto';
    txtPrompt.style.height = `${Math.min(150, Math.max(50, txtPrompt.scrollHeight))}px`;
  }

  function wireEvents() {
    lightboxEl.addEventListener('click', () => {
      lightboxEl.classList.add('hidden');
      lightboxImg.src = '';
    });

    btnTogglePause.addEventListener('click', async () => {
      const scope = getActiveScope();
      const q = getQueueForScope(scope);
      await runMutation({ action: 'pause', scope, paused: !q.paused, reason: '' });
    });

    btnResumeBanner.addEventListener('click', async () => {
      const scope = getActiveScope();
      await runMutation({ action: 'pause', scope, paused: false, reason: '' });
    });

    btnLang.addEventListener('click', async () => {
      const nextLang = currentLang() === 'zh' ? 'en' : 'zh';
      await runMutation(
        { action: 'settings', lang: nextLang },
        {
          optimisticUpdater: (s) => {
            s.settings.lang = nextLang;
          },
        }
      );
    });

    btnTheme.addEventListener('click', async () => {
      const order = ['auto', 'dark', 'light'];
      const cur = appState?.settings?.theme || 'auto';
      const nextTheme = order[(order.indexOf(cur) + 1) % order.length];
      await runMutation(
        { action: 'settings', theme: nextTheme },
        {
          optimisticUpdater: (s) => {
            s.settings.theme = nextTheme;
          },
        }
      );
      showToast(t('toastThemeChanged', nextTheme), { duration: 1800 });
    });

    btnSettings.addEventListener('click', () => {
      settingsDrawer.classList.toggle('hidden');
      btnSettings.classList.toggle('active', !settingsDrawer.classList.contains('hidden'));
    });

    chkEchoChat.addEventListener('change', () =>
      runMutation({ action: 'settings', echoToChat: chkEchoChat.checked })
    );
    chkPauseOnError.addEventListener('change', () =>
      runMutation({ action: 'settings', pauseOnError: chkPauseOnError.checked })
    );
    chkRequireIdle.addEventListener('change', () =>
      runMutation({ action: 'settings', requireFullyIdle: chkRequireIdle.checked })
    );
    chkConsumeGlobal.addEventListener('change', () =>
      runMutation({ action: 'settings', consumeGlobalQueue: chkConsumeGlobal.checked })
    );

    document.querySelectorAll('.fq-tab').forEach((tabBtn) => {
      tabBtn.addEventListener('click', () => {
        activeTab = tabBtn.dataset.tab;
        editingItemId = null;
        renderAll({ force: true });
      });
    });

    selSession.addEventListener('change', () => {
      selectedSessionId = selSession.value;
      editingItemId = null;
      renderAll({ force: true });
    });

    btnRefresh.addEventListener('click', () => syncFromServer({ force: true }));

    btnDispatchNext.addEventListener('click', () => dispatchFirstReady());

    btnToggleAllHold.addEventListener('click', async () => {
      const scope = getActiveScope();
      const items = getQueueForScope(scope).items || [];
      const hasReady = items.some((it) => it.status === 'ready');
      await runMutation({
        action: 'set_all_status',
        scope,
        status: hasReady ? 'held' : 'ready',
      });
    });

    btnExportMd.addEventListener('click', async () => {
      const scope = getActiveScope();
      const items = getQueueForScope(scope).items || [];
      if (!items.length) return;
      const md = items
        .map((it) => `- [ ] ${it.prompt}${it.note ? `  <!-- ${it.note} -->` : ''}`)
        .join('\n\n---\n\n');
      try {
        await navigator.clipboard.writeText(md);
        showToast(t('toastCopied'), { duration: 2200 });
      } catch {
        // ignore
      }
    });

    btnReverse.addEventListener('click', async () => {
      await runMutation({ action: 'reorder', scope: getActiveScope(), reverse: true });
    });

    btnClearAll.addEventListener('click', async () => {
      const scope = getActiveScope();
      const res = await runMutation({ action: 'remove', scope, clearAll: true });
      if (res?.count > 0) {
        showToast(t('toastDeleted', res.count), {
          actionLabel: t('undoLabel'),
          onAction: async () => {
            await runMutation({ action: 'undo', scope });
            showToast(t('toastUndone'));
          },
        });
      }
    });

    // Attachment Picker + Clipboard Paste + Finder Drag-and-Drop
    btnAttach.addEventListener('click', () => {
      filePickCallback = null;
      filePicker.click();
    });

    filePicker.addEventListener('change', async () => {
      const files = [...(filePicker.files || [])];
      filePicker.value = '';
      if (!files.length) return;
      try {
        const added = await uploadFilesToServer(files);
        if (typeof filePickCallback === 'function') {
          const cb = filePickCallback;
          filePickCallback = null;
          cb(added);
        } else {
          stagedAttachments.push(...added);
          renderComposerAttachments();
          txtPrompt.focus();
        }
      } catch (err) {
        filePickCallback = null;
        showToast(err.message);
      }
    });

    txtPrompt.addEventListener('paste', async (ev) => {
      const files = [...(ev.clipboardData?.files || [])];
      if (!files.length) return;
      ev.preventDefault();
      try {
        const added = await uploadFilesToServer(files);
        stagedAttachments.push(...added);
        renderComposerAttachments();
      } catch (err) {
        showToast(err.message);
      }
    });

    let fileDragDepth = 0;
    window.addEventListener('dragenter', (ev) => {
      if (!ev.dataTransfer?.types?.includes('Files')) return;
      ev.preventDefault();
      fileDragDepth += 1;
      fileDropOverlay.classList.remove('hidden');
    });

    window.addEventListener('dragover', (ev) => {
      if (!ev.dataTransfer?.types?.includes('Files')) return;
      ev.preventDefault();
      ev.dataTransfer.dropEffect = 'copy';
    });

    window.addEventListener('dragleave', (ev) => {
      if (!ev.dataTransfer?.types?.includes('Files')) return;
      fileDragDepth = Math.max(0, fileDragDepth - 1);
      if (fileDragDepth === 0) fileDropOverlay.classList.add('hidden');
    });

    window.addEventListener('drop', async (ev) => {
      if (!ev.dataTransfer?.types?.includes('Files')) return;
      ev.preventDefault();
      fileDragDepth = 0;
      fileDropOverlay.classList.add('hidden');
      const files = [...(ev.dataTransfer?.files || [])];
      if (!files.length) return;
      try {
        const added = await uploadFilesToServer(files);
        stagedAttachments.push(...added);
        renderComposerAttachments();
        txtPrompt.focus();
      } catch (err) {
        showToast(err.message);
      }
    });

    // Custom Recipe Template Drawer
    btnAddRecipe.addEventListener('click', () => {
      if (!txtPrompt.value.trim()) {
        showToast(t('toastRecipeNeedText'));
        txtPrompt.focus();
        return;
      }
      recipeDrawer.classList.remove('hidden');
      txtRecipeLabel.value = '';
      txtRecipeLabel.focus();
    });

    btnCancelRecipe.addEventListener('click', () => {
      recipeDrawer.classList.add('hidden');
    });

    const saveCustomRecipe = async () => {
      const prompt = txtPrompt.value.trim();
      if (!prompt) {
        recipeDrawer.classList.add('hidden');
        return;
      }
      const label = txtRecipeLabel.value.trim() || `⚡ ${prompt.slice(0, 10)}`;
      const nextRecipes = [
        ...(appState?.settings?.recipes || []),
        { id: `rcp_${Date.now().toString(36)}`, label, prompt },
      ];
      recipeDrawer.classList.add('hidden');
      await runMutation({ action: 'settings', recipes: nextRecipes });
      showToast(t('toastRecipeSaved'), { duration: 2200 });
    };

    btnSaveRecipe.addEventListener('click', saveCustomRecipe);
    txtRecipeLabel.addEventListener('keydown', (e) => {
      if (isImeComposing(e)) return;
      if (e.key === 'Enter') {
        e.preventDefault();
        void saveCustomRecipe();
      } else if (e.key === 'Escape') {
        recipeDrawer.classList.add('hidden');
      }
    });

    btnModeSingle.addEventListener('click', () => {
      composerMode = 'single';
      updateComposerModeUI();
      txtPrompt.focus();
    });

    btnModeBatch.addEventListener('click', () => {
      composerMode = 'batch';
      updateComposerModeUI();
      txtPrompt.focus();
    });

    txtPrompt.addEventListener('input', () => {
      autoResizePrompt();
      if (composerMode === 'batch') updateComposerModeUI();
    });

    txtPrompt.addEventListener('keydown', async (e) => {
      if (isImeComposing(e)) return;

      if (
        e.key === 'ArrowUp' &&
        !e.shiftKey &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        txtPrompt.value === '' &&
        stagedAttachments.length === 0
      ) {
        const scope = getActiveScope();
        const items = getQueueForScope(scope).items || [];
        if (items.length > 0) {
          e.preventDefault();
          await recallCardToComposer(scope, items[items.length - 1]);
        }
        return;
      }

      if (e.key === 'Enter') {
        if (e.metaKey || e.ctrlKey) {
          e.preventDefault();
          if (composerMode === 'batch') {
            await submitFromComposer({ mode: 'end' });
          } else {
            await submitFromComposer({ mode: 'steer' });
          }
          return;
        }
        if (e.altKey) {
          e.preventDefault();
          await submitFromComposer({ mode: 'top' });
          return;
        }
        if (!e.shiftKey && composerMode === 'single') {
          e.preventDefault();
          await submitFromComposer({ mode: 'end' });
        }
      }
    });

    txtNote.addEventListener('keydown', async (e) => {
      if (isImeComposing(e)) return;
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        await submitFromComposer({ mode: e.altKey ? 'top' : 'end' });
      }
    });

    btnSteerNow.addEventListener('click', () => submitFromComposer({ mode: 'steer' }));
    btnPinTop.addEventListener('click', () => submitFromComposer({ mode: 'top' }));
    btnEnqueue.addEventListener('click', () => submitFromComposer({ mode: 'end' }));

    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) void syncFromServer();
    });
  }

  async function syncFromServer({ force = false } = {}) {
    if (inFlightMutations > 0 || dragState || editingItemId) return;
    const snapEpoch = mutationEpoch;
    try {
      const liveHostConv = window.sidecar?.conversationId?.trim() || null;
      if (liveHostConv && liveHostConv !== hostConversationId) {
        const prevWasHost = selectedSessionId === hostConversationId || !selectedSessionId;
        hostConversationId = liveHostConv;
        if (prevWasHost) selectedSessionId = liveHostConv;
      }

      const data = await apiFetch('/api/state');
      if (snapEpoch !== mutationEpoch || inFlightMutations > 0) return;

      if (data?.state) {
        appState = data.state;
        if (!hostConversationId && data.activeSessionId && !selectedSessionId) {
          selectedSessionId = data.activeSessionId;
        }
        renderAll({ force });
      }
    } catch (err) {
      console.warn('[FlowQueue] Sync error:', err.message);
    }
  }

  async function init() {
    hostConversationId = window.sidecar?.conversationId?.trim() || null;
    const urlParams = new URLSearchParams(window.location.search);
    if (!hostConversationId && urlParams.get('session_id')) {
      hostConversationId = urlParams.get('session_id').trim();
    }
    if (hostConversationId) {
      selectedSessionId = hostConversationId;
    }

    wireEvents();
    await syncFromServer({ force: true });

    setInterval(() => {
      if (!document.hidden) void syncFromServer();
    }, 1800);
  }

  void init();
})();
