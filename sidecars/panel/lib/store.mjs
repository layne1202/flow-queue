/**
 * FlowQueue Atomic Store & AgentAPI Bridge (Node.js ESM, Zero Dependencies)
 *
 * Shares the exact same `state.json` + `state.lock` POSIX atomic protocol as
 * `scripts/queue_store.py` so the Sidecar Web UI, `Stop` Hook, and MCP Server
 * stay 100% synchronized without race conditions.
 */

import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import crypto from 'node:crypto';
import { execFile } from 'node:child_process';

const SESSION_ID_RE = /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$/;
const VALID_PRIORITIES = new Set(['normal', 'high', 'check']);
const VALID_STATUSES = new Set(['ready', 'held']);
const MAX_HISTORY = 60;
const MAX_TRASH = 20;

const DEFAULT_RECIPES = [
  {
    id: 'rcp_test',
    label: '🧪 跑测修错',
    prompt: '请运行当前项目相关的测试套件；若发现失败或报错，请定位根因并修复，直到测试全部通过。',
  },
  {
    id: 'rcp_review',
    label: '🔍 边界自查',
    prompt: '请仔细审查刚才修改的代码：排查潜在的空值/边界条件异常、并发竞争、权限漏洞或性能退化，并直接修复发现的问题。',
  },
  {
    id: 'rcp_docs',
    label: '📝 同步文档',
    prompt: '请根据刚才的代码变更同步更新相关的 README、注释或接口文档，确保说明与最新实现完全一致。',
  },
  {
    id: 'rcp_clean',
    label: '🧹 精简重构',
    prompt: '在不改变外部行为的前提下，清理刚才改动中多余的调试日志、死代码或重复逻辑，保持实现干净清晰。',
  },
  {
    id: 'rcp_commit',
    label: '📦 变更总结',
    prompt: '请汇总本轮所有改动点与验证结果，并拟定一条清晰规范的 Git Commit Message（暂不自动 push）。',
  },
];

export function getAppDataDir() {
  if (process.env.ANTIGRAVITY_APP_DATA_DIR?.trim()) {
    return path.resolve(process.env.ANTIGRAVITY_APP_DATA_DIR.trim());
  }
  const home = os.homedir();
  const candidates = [
    path.join(home, '.gemini', 'antigravity'),
    path.join(home, 'Library', 'Application Support', 'Antigravity'),
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return candidates[0];
}

export function resolveStateDir() {
  if (process.env.FLOW_QUEUE_STATE_DIR?.trim()) {
    const dir = path.resolve(process.env.FLOW_QUEUE_STATE_DIR.trim());
    fs.mkdirSync(dir, { recursive: true });
    return dir;
  }
  const dir = path.join(getAppDataDir(), 'flow_queue');
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

export function getStatePaths() {
  const dir = resolveStateDir();
  return {
    statePath: path.join(dir, 'state.json'),
    lockPath: path.join(dir, 'state.lock'),
  };
}

export function normalizeScope(scope) {
  if (!scope) return 'global';
  const cleaned = String(scope).trim();
  if (!cleaned || cleaned === 'global') return 'global';
  if (!SESSION_ID_RE.test(cleaned)) {
    const err = new Error(`非法队列作用域 ID: "${cleaned}"`);
    err.statusCode = 400;
    throw err;
  }
  return cleaned;
}

export function makeId(prefix = 'fq') {
  const stamp = Date.now().toString(16).slice(-6);
  const rand = crypto.randomBytes(3).toString('hex');
  return `${prefix}_${stamp}_${rand}`;
}

function defaultQueueObj(scope, title = '') {
  const now = new Date().toISOString();
  return {
    scope,
    title: title || (scope === 'global' ? '全局共享待办池' : `会话 ${scope.slice(0, 8)}`),
    paused: false,
    pauseReason: '',
    updatedAt: now,
    items: [],
  };
}

export function defaultState() {
  const now = new Date().toISOString();
  return {
    version: 1,
    updatedAt: now,
    settings: {
      pauseOnError: true,
      requireFullyIdle: true,
      consumeGlobalQueue: true,
      theme: 'auto',
      lang: 'auto',
      recipes: structuredClone(DEFAULT_RECIPES),
    },
    queues: {
      global: defaultQueueObj('global', '全局共享待办池'),
    },
    sessions: {},
    history: [],
    trash: [],
  };
}

export function ensureStateShape(raw) {
  if (!raw || typeof raw !== 'object') return defaultState();
  const base = defaultState();
  const state = {
    version: 1,
    updatedAt: String(raw.updatedAt || base.updatedAt),
    settings: structuredClone(base.settings),
    queues: {},
    sessions: {},
    history: [],
    trash: [],
  };

  if (raw.settings && typeof raw.settings === 'object') {
    for (const k of ['pauseOnError', 'requireFullyIdle', 'consumeGlobalQueue']) {
      if (typeof raw.settings[k] === 'boolean') state.settings[k] = raw.settings[k];
    }
    if (['auto', 'dark', 'light'].includes(raw.settings.theme)) {
      state.settings.theme = raw.settings.theme;
    }
    if (['auto', 'zh', 'en'].includes(raw.settings.lang)) {
      state.settings.lang = raw.settings.lang;
    }
    if (Array.isArray(raw.settings.recipes)) {
      const cleaned = raw.settings.recipes
        .slice(0, 20)
        .filter((r) => r && String(r.label || '').trim() && String(r.prompt || '').trim())
        .map((r) => ({
          id: String(r.id || makeId('rcp')),
          label: String(r.label).trim().slice(0, 32),
          prompt: String(r.prompt).trim(),
        }));
      if (cleaned.length > 0) state.settings.recipes = cleaned;
    }
  }

  if (raw.queues && typeof raw.queues === 'object') {
    for (const [k, qVal] of Object.entries(raw.queues)) {
      let normKey;
      try {
        normKey = normalizeScope(k);
      } catch {
        continue;
      }
      if (!qVal || typeof qVal !== 'object') continue;
      const qObj = defaultQueueObj(normKey, String(qVal.title || ''));
      qObj.paused = Boolean(qVal.paused);
      qObj.pauseReason = String(qVal.pauseReason || '');
      qObj.updatedAt = String(qVal.updatedAt || state.updatedAt);
      qObj.items = Array.isArray(qVal.items)
        ? qVal.items
            .filter((it) => it && String(it.prompt || '').trim())
            .map((it) => ({
              id: String(it.id || makeId('fq')),
              prompt: String(it.prompt).trim(),
              note: String(it.note || '').trim(),
              priority: VALID_PRIORITIES.has(it.priority) ? it.priority : 'normal',
              status: VALID_STATUSES.has(it.status) ? it.status : 'ready',
              source: String(it.source || 'ui'),
              createdAt: String(it.createdAt || qObj.updatedAt),
              updatedAt: String(it.updatedAt || qObj.updatedAt),
            }))
        : [];
      state.queues[normKey] = qObj;
    }
  }
  if (!state.queues.global) {
    state.queues.global = defaultQueueObj('global', '全局共享待办池');
  }

  if (raw.sessions && typeof raw.sessions === 'object') {
    for (const [sid, sVal] of Object.entries(raw.sessions)) {
      if (!SESSION_ID_RE.test(sid) || !sVal || typeof sVal !== 'object') continue;
      state.sessions[sid] = {
        id: sid,
        title: String(sVal.title || `会话 ${sid.slice(0, 8)}`),
        status: sVal.status === 'running' ? 'running' : 'idle',
        workspacePaths: Array.isArray(sVal.workspacePaths)
          ? sVal.workspacePaths.filter((p) => typeof p === 'string').slice(0, 8)
          : [],
        lastTerminationReason: String(sVal.lastTerminationReason || ''),
        updatedAt: String(sVal.updatedAt || state.updatedAt),
      };
    }
  }

  if (Array.isArray(raw.history)) {
    state.history = raw.history.filter((h) => h && typeof h === 'object').slice(0, MAX_HISTORY);
  }
  if (Array.isArray(raw.trash)) {
    state.trash = raw.trash.filter((t) => t && typeof t === 'object').slice(0, MAX_TRASH);
  }

  return state;
}

const sleepMs = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function withStateLock(lockPath, fn, timeoutMs = 3000) {
  const deadline = Date.now() + timeoutMs;
  let fd = null;
  while (true) {
    try {
      fd = fs.openSync(lockPath, 'wx', 0o600);
      fs.writeSync(fd, `${process.pid}:${Date.now()}\n`);
      break;
    } catch (err) {
      if (err.code !== 'EEXIST') throw err;
      try {
        const st = fs.statSync(lockPath);
        if (Date.now() - st.mtimeMs > 10000) {
          fs.unlinkSync(lockPath);
          continue;
        }
      } catch {
        // lock already released
      }
      if (Date.now() >= deadline) {
        throw new Error('等待队列状态锁超时，请稍后重试');
      }
      await sleepMs(15);
    }
  }

  try {
    return await fn();
  } finally {
    if (fd !== null) {
      try {
        fs.closeSync(fd);
      } catch {
        // ignore
      }
    }
    try {
      fs.unlinkSync(lockPath);
    } catch {
      // ignore
    }
  }
}

export function discoverBrainSessions(existingSessions = {}) {
  const merged = { ...existingSessions };
  try {
    const brainDir = path.join(getAppDataDir(), 'brain');
    if (fs.existsSync(brainDir)) {
      const entries = fs.readdirSync(brainDir, { withFileTypes: true });
      for (const entry of entries) {
        if (!entry.isDirectory() || entry.name.startsWith('.') || entry.name === 'tempmediaStorage') {
          continue;
        }
        const id = entry.name;
        if (!SESSION_ID_RE.test(id)) continue;
        if (!merged[id]) {
          const stat = fs.statSync(path.join(brainDir, id));
          merged[id] = {
            id,
            title: `会话 ${id.slice(0, 8)}`,
            status: 'idle',
            workspacePaths: [],
            lastTerminationReason: '',
            updatedAt: new Date(stat.mtimeMs).toISOString(),
          };
        }
      }
    }
  } catch {
    // ignore brain discovery errors
  }
  return merged;
}

export function readStateWithSessions() {
  const { statePath } = getStatePaths();
  let state;
  if (!fs.existsSync(statePath)) {
    state = defaultState();
  } else {
    try {
      state = ensureStateShape(JSON.parse(fs.readFileSync(statePath, 'utf-8')));
    } catch {
      state = defaultState();
    }
  }
  state.sessions = discoverBrainSessions(state.sessions);
  return state;
}

export async function mutateState(mutator) {
  const { statePath, lockPath } = getStatePaths();
  return withStateLock(lockPath, async () => {
    let state;
    if (fs.existsSync(statePath)) {
      try {
        state = ensureStateShape(JSON.parse(fs.readFileSync(statePath, 'utf-8')));
      } catch {
        state = defaultState();
      }
    } else {
      state = defaultState();
    }

    const result = await mutator(state);
    state.updatedAt = new Date().toISOString();

    const tmpPath = path.join(
      path.dirname(statePath),
      `.state.${process.pid}.${crypto.randomBytes(4).toString('hex')}.tmp`
    );
    const payload = JSON.stringify(state, null, 2) + '\n';
    const tmpFd = fs.openSync(tmpPath, 'w', 0o600);
    try {
      fs.writeFileSync(tmpFd, payload, 'utf-8');
      fs.fsyncSync(tmpFd);
    } finally {
      fs.closeSync(tmpFd);
    }
    fs.renameSync(tmpPath, statePath);
    state.sessions = discoverBrainSessions(state.sessions);
    return { state, result };
  });
}

function ensureQueue(state, scope, title = '') {
  const norm = normalizeScope(scope);
  if (!state.queues[norm]) {
    const inferredTitle = title || state.sessions[norm]?.title || '';
    state.queues[norm] = defaultQueueObj(norm, inferredTitle);
  }
  return state.queues[norm];
}

function maskCodeFences(text) {
  const blocks = [];
  const masked = text.replace(/```[\s\S]*?```/g, (m) => {
    const idx = blocks.length;
    blocks.push(m);
    return `__FQ_CODE_BLOCK_${idx}__`;
  });
  return { masked, blocks };
}

function unmaskCodeFences(text, blocks) {
  let out = text;
  blocks.forEach((blk, idx) => {
    out = out.split(`__FQ_CODE_BLOCK_${idx}__`).join(blk);
  });
  return out;
}

export function splitBatchText(rawText) {
  const text = String(rawText || '').replace(/\r\n/g, '\n').trim();
  if (!text) return [];

  const { masked, blocks } = maskCodeFences(text);

  const hrParts = masked
    .split(/\n\s*---+\s*\n/)
    .map((s) => unmaskCodeFences(s, blocks).trim())
    .filter(Boolean);
  if (hrParts.length > 1) return hrParts;

  const lines = masked.split('\n');

  const checklistRe = /^\s*[-*+]\s*\[[ xX]?\]\s+(.+)$/;
  if (lines.filter((ln) => checklistRe.test(ln)).length >= 2) {
    const items = [];
    let cur = [];
    for (const ln of lines) {
      const m = ln.match(checklistRe);
      if (m) {
        if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
        cur = [m[1].trim()];
      } else if (cur.length && ln.trim()) {
        cur.push(ln.trim());
      }
    }
    if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
    return items.filter(Boolean);
  }

  const numberedRe = /^\s*(\d+)[.)、]\s+(.+)$/;
  if (lines.filter((ln) => numberedRe.test(ln)).length >= 2) {
    const items = [];
    let cur = [];
    for (const ln of lines) {
      const m = ln.match(numberedRe);
      if (m) {
        if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
        cur = [m[2].trim()];
      } else if (cur.length) {
        cur.push(ln);
      }
    }
    if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
    return items.filter(Boolean);
  }

  const bulletRe = /^\s*[-*•]\s+(.+)$/;
  if (lines.filter((ln) => bulletRe.test(ln)).length >= 2) {
    const items = [];
    let cur = [];
    for (const ln of lines) {
      const m = ln.match(bulletRe);
      if (m) {
        if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
        cur = [m[1].trim()];
      } else if (cur.length && ln.trim()) {
        cur.push(ln.trim());
      }
    }
    if (cur.length) items.push(unmaskCodeFences(cur.join('\n'), blocks).trim());
    return items.filter(Boolean);
  }

  const paragraphs = masked
    .split(/\n\s*\n/)
    .map((p) => unmaskCodeFences(p, blocks).trim())
    .filter(Boolean);
  if (paragraphs.length > 1) return paragraphs;

  if (blocks.length > 0) return [text];

  const nonEmpty = lines.map((l) => l.trim()).filter(Boolean);
  return nonEmpty.length > 1 ? nonEmpty : [text];
}

function resolveAgentApiBinary() {
  const candidates = [
    path.join(getAppDataDir(), 'bin', 'agentapi'),
    path.join(os.homedir(), '.gemini', 'antigravity', 'bin', 'agentapi'),
    'agentapi',
  ];
  for (const c of candidates) {
    if (c === 'agentapi' || fs.existsSync(c)) return c;
  }
  return 'agentapi';
}

export function dispatchViaAgentApi({ mode = 'send-message', sessionId = '', prompt = '', title = '' }) {
  const cleanedPrompt = String(prompt || '').trim();
  if (!cleanedPrompt) {
    const err = new Error('发送内容不能为空');
    err.statusCode = 400;
    throw err;
  }
  const bin = resolveAgentApiBinary();
  let args;
  if (mode === 'new-conversation') {
    args = ['new-conversation'];
    if (title && String(title).trim()) {
      args.push(`--title=${String(title).trim().slice(0, 60)}`);
    }
    args.push('--', cleanedPrompt);
  } else {
    if (!sessionId || !SESSION_ID_RE.test(sessionId)) {
      const err = new Error('缺少有效的目标会话 ID，请先选择一个活跃会话或改用「新建会话执行」');
      err.statusCode = 400;
      throw err;
    }
    args = ['send-message', sessionId, cleanedPrompt];
  }

  return new Promise((resolve, reject) => {
    execFile(bin, args, { timeout: 15000 }, (error, stdout, stderr) => {
      if (error) {
        const wrapped = new Error(`调用 agentapi 失败: ${stderr?.trim() || error.message}`);
        wrapped.statusCode = 500;
        reject(wrapped);
        return;
      }
      resolve({ ok: true, stdout: String(stdout || '').trim() });
    });
  });
}

export async function executeQueueAction(data = {}) {
  const action = String(data.action || '').trim();
  const scope = normalizeScope(data.scope || 'global');

  if (action === 'split_preview') {
    const parts = splitBatchText(data.text || '');
    return { parts, count: parts.length };
  }

  if (action === 'add') {
    let prompts = [];
    if (Array.isArray(data.prompts)) {
      prompts = data.prompts.map((p) => String(p || '').trim()).filter(Boolean);
    } else if (data.batch) {
      prompts = splitBatchText(data.prompt || data.text || '');
    } else if (String(data.prompt || '').trim()) {
      prompts = [String(data.prompt).trim()];
    }
    if (prompts.length === 0) {
      const err = new Error('请输入至少一条非空任务提示词');
      err.statusCode = 400;
      throw err;
    }

    const prio = VALID_PRIORITIES.has(data.priority) ? data.priority : 'normal';
    const st = VALID_STATUSES.has(data.status) ? data.status : 'ready';
    const note = String(data.note || '').trim();
    const pos = data.position ?? 'end';

    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      const now = new Date().toISOString();
      const created = prompts.map((p) => ({
        id: makeId('fq'),
        prompt: p,
        note,
        priority: prio,
        status: st,
        source: data.batch ? 'batch' : String(data.source || 'ui'),
        createdAt: now,
        updatedAt: now,
      }));

      if (pos === 'top' || pos === 0 || pos === '0') {
        q.items = [...created, ...q.items];
      } else if (typeof pos === 'number' && pos >= 0 && pos <= q.items.length) {
        q.items.splice(pos, 0, ...created);
      } else {
        q.items.push(...created);
      }
      q.updatedAt = now;
      return created;
    });
    return { state, created: result };
  }

  if (action === 'reorder') {
    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      const items = q.items;
      if (!items.length) return q;

      if (Array.isArray(data.orderedIds)) {
        const byId = new Map(items.map((it) => [it.id, it]));
        const seen = new Set();
        const next = [];
        for (const id of data.orderedIds) {
          if (byId.has(id) && !seen.has(id)) {
            next.push(byId.get(id));
            seen.add(id);
          }
        }
        for (const it of items) {
          if (!seen.has(it.id)) next.push(it);
        }
        q.items = next;
      } else if (data.reverse) {
        q.items.reverse();
      } else if (data.itemId) {
        const idx = items.findIndex((it) => it.id === data.itemId);
        if (idx === -1) {
          const err = new Error(`未找到队列项: ${data.itemId}`);
          err.statusCode = 404;
          throw err;
        }
        const [moved] = items.splice(idx, 1);
        let newIdx = idx;
        if (data.direction === 'top') newIdx = 0;
        else if (data.direction === 'bottom') newIdx = items.length;
        else if (data.direction === 'up') newIdx = Math.max(0, idx - 1);
        else if (data.direction === 'down') newIdx = Math.min(items.length, idx + 1);
        else if (typeof data.targetIndex === 'number') {
          newIdx = Math.max(0, Math.min(items.length, data.targetIndex));
        }
        items.splice(newIdx, 0, moved);
      }
      q.updatedAt = new Date().toISOString();
      return q;
    });
    return { state, queue: result };
  }

  if (action === 'update') {
    const itemId = String(data.itemId || '').trim();
    if (!itemId) {
      const err = new Error('缺少 itemId');
      err.statusCode = 400;
      throw err;
    }
    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      const idx = q.items.findIndex((it) => it.id === itemId);
      if (idx === -1) {
        const err = new Error(`未找到队列项: ${itemId}`);
        err.statusCode = 404;
        throw err;
      }
      const item = q.items[idx];
      const now = new Date().toISOString();
      if (data.prompt !== undefined) {
        const cleaned = String(data.prompt).trim();
        if (!cleaned) {
          const err = new Error('提示词内容不能为空');
          err.statusCode = 400;
          throw err;
        }
        item.prompt = cleaned;
      }
      if (data.note !== undefined) item.note = String(data.note).trim();
      if (data.priority !== undefined && VALID_PRIORITIES.has(data.priority)) {
        item.priority = data.priority;
      }
      if (data.status !== undefined && VALID_STATUSES.has(data.status)) {
        item.status = data.status;
      }
      item.updatedAt = now;
      q.updatedAt = now;

      if (data.targetScope !== undefined) {
        const destScope = normalizeScope(data.targetScope);
        if (destScope !== scope) {
          q.items.splice(idx, 1);
          const destQ = ensureQueue(s, destScope);
          destQ.items.push(item);
          destQ.updatedAt = now;
        }
      }
      return item;
    });
    return { state, item: result };
  }

  if (action === 'remove') {
    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      const now = new Date().toISOString();
      let removed = [];
      if (data.clearAll) {
        removed = [...q.items];
        q.items = [];
      } else if (data.itemId === '__last__') {
        if (q.items.length > 0) removed = [q.items.pop()];
      } else if (data.itemId) {
        const idx = q.items.findIndex((it) => it.id === data.itemId);
        if (idx === -1) {
          const err = new Error(`未找到队列项: ${data.itemId}`);
          err.statusCode = 404;
          throw err;
        }
        removed = q.items.splice(idx, 1);
      }
      if (removed.length > 0) {
        s.trash = [
          {
            trashId: makeId('tr'),
            scope,
            deletedAt: now,
            items: removed,
          },
          ...s.trash.slice(0, MAX_TRASH - 1),
        ];
        q.updatedAt = now;
      }
      return { removed, count: removed.length };
    });
    return { state, ...result };
  }

  if (action === 'undo') {
    const { state, result } = await mutateState((s) => {
      if (!s.trash.length) {
        const err = new Error('没有可撤销的删除记录');
        err.statusCode = 400;
        throw err;
      }
      let idx = 0;
      if (data.scope) {
        const found = s.trash.findIndex((t) => t.scope === scope);
        if (found !== -1) idx = found;
      }
      const [entry] = s.trash.splice(idx, 1);
      const targetScope = normalizeScope(entry.scope || 'global');
      const q = ensureQueue(s, targetScope);
      q.items.push(...(entry.items || []));
      q.updatedAt = new Date().toISOString();
      return { scope: targetScope, restored: entry.items || [] };
    });
    return { state, ...result };
  }

  if (action === 'pause') {
    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      q.paused = Boolean(data.paused);
      q.pauseReason = q.paused ? String(data.reason || '').trim() : '';
      q.updatedAt = new Date().toISOString();
      return q;
    });
    return { state, queue: result };
  }

  if (action === 'settings') {
    const { state, result } = await mutateState((s) => {
      for (const k of ['pauseOnError', 'requireFullyIdle', 'consumeGlobalQueue']) {
        if (typeof data[k] === 'boolean') s.settings[k] = data[k];
      }
      if (['auto', 'dark', 'light'].includes(data.theme)) {
        s.settings.theme = data.theme;
      }
      if (['auto', 'zh', 'en'].includes(data.lang)) {
        s.settings.lang = data.lang;
      }
      if (Array.isArray(data.recipes)) {
        s.settings.recipes = data.recipes
          .slice(0, 20)
          .filter((r) => r && String(r.label || '').trim() && String(r.prompt || '').trim())
          .map((r) => ({
            id: String(r.id || makeId('rcp')),
            label: String(r.label).trim().slice(0, 32),
            prompt: String(r.prompt).trim(),
          }));
      }
      return s.settings;
    });
    return { state, settings: result };
  }

  if (action === 'pop') {
    const { state, result } = await mutateState((s) => {
      const now = new Date().toISOString();
      const scopes = [scope];
      if (data.allowGlobalFallback && scope !== 'global' && s.settings.consumeGlobalQueue) {
        scopes.push('global');
      }
      let popped = null;
      let fromScope = null;
      for (const sc of scopes) {
        const q = ensureQueue(s, sc);
        const idx = data.itemId
          ? q.items.findIndex((it) => it.id === data.itemId)
          : q.items.findIndex((it) => it.status === 'ready');
        if (idx !== -1) {
          [popped] = q.items.splice(idx, 1);
          fromScope = sc;
          q.updatedAt = now;
          break;
        }
      }
      if (!popped) return null;

      const histEntry = {
        id: popped.id,
        prompt: popped.prompt,
        note: popped.note || '',
        priority: popped.priority || 'normal',
        fromScope,
        targetSessionId: String(data.targetSessionId || (scope !== 'global' ? scope : '')),
        dispatchedVia: String(data.via || 'ui_send'),
        dispatchedAt: now,
      };
      s.history = [histEntry, ...s.history.slice(0, MAX_HISTORY - 1)];
      return { item: popped, fromScope, historyEntry: histEntry };
    });
    return { state, popped: result };
  }

  if (action === 'requeue_history') {
    const histId = String(data.historyId || '').trim();
    const { state, result } = await mutateState((s) => {
      const found = s.history.find((h) => h.id === histId);
      if (!found) {
        const err = new Error('未找到对应的历史记录');
        err.statusCode = 404;
        throw err;
      }
      const q = ensureQueue(s, scope);
      const now = new Date().toISOString();
      const created = {
        id: makeId('fq'),
        prompt: found.prompt,
        note: found.note || '',
        priority: VALID_PRIORITIES.has(found.priority) ? found.priority : 'normal',
        status: 'ready',
        source: 'requeue',
        createdAt: now,
        updatedAt: now,
      };
      if (data.position === 'top') q.items.unshift(created);
      else q.items.push(created);
      q.updatedAt = now;
      return created;
    });
    return { state, created: result };
  }

  if (action === 'clear_history') {
    const { state } = await mutateState((s) => {
      s.history = [];
    });
    return { state };
  }

  if (action === 'record_history') {
    const cleaned = String(data.prompt || '').trim();
    if (!cleaned) {
      const err = new Error('提示词内容不能为空');
      err.statusCode = 400;
      throw err;
    }
    const { state, result } = await mutateState((s) => {
      const now = new Date().toISOString();
      const entry = {
        id: makeId('steer'),
        prompt: cleaned,
        note: String(data.note || '').trim(),
        priority: VALID_PRIORITIES.has(data.priority) ? data.priority : 'high',
        fromScope: scope,
        targetSessionId: String(data.targetSessionId || ''),
        dispatchedVia: String(data.via || 'steer_now'),
        dispatchedAt: now,
      };
      s.history = [entry, ...s.history.slice(0, MAX_HISTORY - 1)];
      return entry;
    });
    return { state, entry: result };
  }

  if (action === 'set_all_status') {
    const nextStatus = VALID_STATUSES.has(data.status) ? data.status : 'ready';
    const { state, result } = await mutateState((s) => {
      const q = ensureQueue(s, scope);
      const now = new Date().toISOString();
      for (const it of q.items) {
        it.status = nextStatus;
        it.updatedAt = now;
      }
      q.updatedAt = now;
      return q;
    });
    return { state, queue: result };
  }

  if (action === 'dispatch_agentapi') {
    const dispatchRes = await dispatchViaAgentApi({
      mode: data.mode || 'send-message',
      sessionId: data.targetSessionId || (scope !== 'global' ? scope : ''),
      prompt: data.prompt || '',
      title: data.title || '',
    });
    if (data.recordHistory) {
      const { state } = await mutateState((s) => {
        const now = new Date().toISOString();
        s.history = [
          {
            id: makeId('steer'),
            prompt: String(data.prompt || '').trim(),
            note: '',
            priority: 'high',
            fromScope: scope,
            targetSessionId: String(data.targetSessionId || ''),
            dispatchedVia: data.mode === 'new-conversation' ? 'new_session' : 'steer_now',
            dispatchedAt: now,
          },
          ...s.history.slice(0, MAX_HISTORY - 1),
        ];
      });
      return { ...dispatchRes, state };
    }
    return dispatchRes;
  }

  const err = new Error(`未知队列操作: "${action}"`);
  err.statusCode = 400;
  throw err;
}
