#!/usr/bin/env python3
"""
FlowQueue Shared Atomic State Engine (Zero external dependencies, Python 3.9+)

Provides cross-process safe state persistence shared by:
- Antigravity Lifecycle Hooks (PreInvocation / Stop)
- Antigravity Stdio MCP Server (flow-queue)
- Sidecar Web UI Backend (Node.js ESM + sidecar_sdk)
"""

from __future__ import annotations

import contextlib
import copy
import datetime as dt
import errno
import json
import os
import pathlib
import re
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$")
VALID_PRIORITIES = {"normal", "high", "check"}
VALID_STATUSES = {"ready", "held"}
MAX_HISTORY = 60
MAX_TRASH = 20
MAX_SESSIONS = 40

DEFAULT_RECIPES: List[Dict[str, str]] = [
    {
        "id": "rcp_test",
        "label": "🧪 跑测修错",
        "prompt": "请运行当前项目相关的测试套件；若发现失败或报错，请定位根因并修复，直到测试全部通过。",
    },
    {
        "id": "rcp_review",
        "label": "🔍 边界自查",
        "prompt": "请仔细审查刚才修改的代码：排查潜在的空值/边界条件异常、并发竞争、权限漏洞或性能退化，并直接修复发现的问题。",
    },
    {
        "id": "rcp_docs",
        "label": "📝 同步文档",
        "prompt": "请根据刚才的代码变更同步更新相关的 README、注释或接口文档，确保说明与最新实现完全一致。",
    },
    {
        "id": "rcp_clean",
        "label": "🧹 精简重构",
        "prompt": "在不改变外部行为的前提下，清理刚才改动中多余的调试日志、死代码或重复逻辑，保持实现干净清晰。",
    },
    {
        "id": "rcp_commit",
        "label": "📦 变更总结",
        "prompt": "请汇总本轮所有改动点与验证结果，并拟定一条清晰规范的 Git Commit Message（暂不自动 push）。",
    },
]


def utc_now_iso() -> str:
    return (
        dt.datetime.now(dt.timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def resolve_state_dir() -> pathlib.Path:
    override = os.environ.get("FLOW_QUEUE_STATE_DIR", "").strip()
    if override:
        p = pathlib.Path(override).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    if app_data:
        base = pathlib.Path(app_data).expanduser().resolve()
    else:
        base = pathlib.Path.home() / ".gemini" / "antigravity"

    target = base / "flow_queue"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_state_paths() -> Tuple[pathlib.Path, pathlib.Path]:
    state_dir = resolve_state_dir()
    return state_dir / "state.json", state_dir / "state.lock"


def normalize_scope(scope: Optional[str]) -> str:
    if not scope:
        return "global"
    cleaned = str(scope).strip()
    if not cleaned or cleaned == "global":
        return "global"
    if not SESSION_ID_RE.match(cleaned):
        raise ValueError(f"非法队列作用域 ID: {cleaned!r}")
    return cleaned


def make_id(prefix: str = "fq") -> str:
    stamp = format(int(time.time() * 1000), "x")[-6:]
    rand = uuid.uuid4().hex[:6]
    return f"{prefix}_{stamp}_{rand}"


def default_queue_obj(scope: str, title: str = "") -> Dict[str, Any]:
    now = utc_now_iso()
    return {
        "scope": scope,
        "title": title or ("全局共享待办池" if scope == "global" else f"会话 {scope[:8]}"),
        "paused": False,
        "pauseReason": "",
        "updatedAt": now,
        "items": [],
    }


def default_state() -> Dict[str, Any]:
    now = utc_now_iso()
    return {
        "version": 1,
        "updatedAt": now,
        "settings": {
            "pauseOnError": True,
            "requireFullyIdle": True,
            "consumeGlobalQueue": True,
            "theme": "auto",
            "lang": "auto",
            "recipes": copy.deepcopy(DEFAULT_RECIPES),
        },
        "queues": {
            "global": default_queue_obj("global", "全局共享待办池"),
        },
        "sessions": {},
        "history": [],
        "trash": [],
    }


def ensure_state_shape(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        return default_state()

    base = default_state()
    state: Dict[str, Any] = {
        "version": 1,
        "updatedAt": str(raw.get("updatedAt") or base["updatedAt"]),
        "settings": copy.deepcopy(base["settings"]),
        "queues": {},
        "sessions": {},
        "history": [],
        "trash": [],
    }

    raw_settings = raw.get("settings")
    if isinstance(raw_settings, dict):
        for bool_key in ("pauseOnError", "requireFullyIdle", "consumeGlobalQueue"):
            if isinstance(raw_settings.get(bool_key), bool):
                state["settings"][bool_key] = raw_settings[bool_key]
        if raw_settings.get("theme") in ("auto", "dark", "light"):
            state["settings"]["theme"] = raw_settings["theme"]
        if raw_settings.get("lang") in ("auto", "zh", "en"):
            state["settings"]["lang"] = raw_settings["lang"]
        if isinstance(raw_settings.get("recipes"), list):
            cleaned_recipes = []
            for r in raw_settings["recipes"][:20]:
                if isinstance(r, dict) and str(r.get("label", "")).strip() and str(r.get("prompt", "")).strip():
                    cleaned_recipes.append(
                        {
                            "id": str(r.get("id") or make_id("rcp")),
                            "label": str(r["label"]).strip()[:32],
                            "prompt": str(r["prompt"]).strip(),
                        }
                    )
            if cleaned_recipes:
                state["settings"]["recipes"] = cleaned_recipes

    raw_queues = raw.get("queues")
    if isinstance(raw_queues, dict):
        for scope_key, q_val in raw_queues.items():
            try:
                norm_key = normalize_scope(scope_key)
            except ValueError:
                continue
            if not isinstance(q_val, dict):
                continue
            q_obj = default_queue_obj(norm_key, str(q_val.get("title") or ""))
            q_obj["paused"] = bool(q_val.get("paused", False))
            q_obj["pauseReason"] = str(q_val.get("pauseReason") or "")
            q_obj["updatedAt"] = str(q_val.get("updatedAt") or state["updatedAt"])
            items_list = []
            for it in q_val.get("items", []) if isinstance(q_val.get("items"), list) else []:
                if not isinstance(it, dict):
                    continue
                prompt_txt = str(it.get("prompt") or "").strip()
                if not prompt_txt:
                    continue
                prio = str(it.get("priority") or "normal")
                if prio not in VALID_PRIORITIES:
                    prio = "normal"
                st = str(it.get("status") or "ready")
                if st not in VALID_STATUSES:
                    st = "ready"
                items_list.append(
                    {
                        "id": str(it.get("id") or make_id("fq")),
                        "prompt": prompt_txt,
                        "note": str(it.get("note") or "").strip(),
                        "priority": prio,
                        "status": st,
                        "source": str(it.get("source") or "ui"),
                        "createdAt": str(it.get("createdAt") or q_obj["updatedAt"]),
                        "updatedAt": str(it.get("updatedAt") or q_obj["updatedAt"]),
                    }
                )
            q_obj["items"] = items_list
            state["queues"][norm_key] = q_obj

    if "global" not in state["queues"]:
        state["queues"]["global"] = default_queue_obj("global", "全局共享待办池")

    raw_sessions = raw.get("sessions")
    if isinstance(raw_sessions, dict):
        for sid, s_val in raw_sessions.items():
            if not SESSION_ID_RE.match(str(sid)) or not isinstance(s_val, dict):
                continue
            state["sessions"][str(sid)] = {
                "id": str(sid),
                "title": str(s_val.get("title") or f"会话 {str(sid)[:8]}"),
                "status": "running" if s_val.get("status") == "running" else "idle",
                "workspacePaths": [
                    str(p) for p in (s_val.get("workspacePaths") or []) if isinstance(p, str)
                ][:8],
                "lastTerminationReason": str(s_val.get("lastTerminationReason") or ""),
                "updatedAt": str(s_val.get("updatedAt") or state["updatedAt"]),
            }

    if isinstance(raw.get("history"), list):
        state["history"] = [h for h in raw["history"] if isinstance(h, dict)][:MAX_HISTORY]

    if isinstance(raw.get("trash"), list):
        state["trash"] = [t for t in raw["trash"] if isinstance(t, dict)][:MAX_TRASH]

    return state


@contextlib.contextmanager
def acquire_state_lock(lock_path: pathlib.Path, timeout_sec: float = 3.0):
    deadline = time.monotonic() + timeout_sec
    fd: Optional[int] = None
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            payload = f"{os.getpid()}:{time.time():.3f}\n".encode("utf-8")
            os.write(fd, payload)
            break
        except OSError as exc:
            if exc.errno != errno.EEXIST:
                raise
            # Recover stale lock older than 10 seconds
            try:
                stat = lock_path.stat()
                if time.time() - stat.st_mtime > 10.0:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"等待队列状态锁超时: {lock_path}") from exc
            time.sleep(0.015)

    try:
        yield
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def read_state() -> Dict[str, Any]:
    state_path, _ = get_state_paths()
    if not state_path.exists():
        return default_state()
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return ensure_state_shape(data)
    except Exception:
        return default_state()


def _write_state_unlocked(state_path: pathlib.Path, state: Dict[str, Any]) -> None:
    state["updatedAt"] = utc_now_iso()
    tmp_path = state_path.parent / f".state.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    encoded = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(encoded)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, state_path)


def mutate_state(mutator: Callable[[Dict[str, Any]], Any]) -> Tuple[Dict[str, Any], Any]:
    state_path, lock_path = get_state_paths()
    with acquire_state_lock(lock_path):
        if state_path.exists():
            try:
                current = ensure_state_shape(json.loads(state_path.read_text(encoding="utf-8")))
            except Exception:
                current = default_state()
        else:
            current = default_state()
        result = mutator(current)
        _write_state_unlocked(state_path, current)
        return current, result


def ensure_queue(state: Dict[str, Any], scope: str, title: str = "") -> Dict[str, Any]:
    norm = normalize_scope(scope)
    if norm not in state["queues"]:
        inferred_title = title
        if not inferred_title and norm in state["sessions"]:
            inferred_title = state["sessions"][norm].get("title", "")
        state["queues"][norm] = default_queue_obj(norm, inferred_title)
    elif title and state["queues"][norm]["title"].startswith("会话 "):
        state["queues"][norm]["title"] = title
    return state["queues"][norm]


def _mask_code_fences(text: str) -> Tuple[str, List[str]]:
    blocks: List[str] = []

    def _repl(match: re.Match) -> str:
        idx = len(blocks)
        blocks.append(match.group(0))
        return f"__FQ_CODE_BLOCK_{idx}__"

    masked = re.sub(r"```[\s\S]*?```", _repl, text)
    return masked, blocks


def _unmask_code_fences(text: str, blocks: List[str]) -> str:
    out = text
    for idx, blk in enumerate(blocks):
        out = out.replace(f"__FQ_CODE_BLOCK_{idx}__", blk)
    return out


def split_batch_text(raw_text: str) -> List[str]:
    """
    Intelligently splits a multi-step block of text into ordered individual prompts
    while preserving fenced code blocks (```...```) intact.
    Supports:
    1. Explicit `---` horizontal rule dividers
    2. Markdown checklists (`- [ ] ...` / `* [ ] ...`)
    3. Top-level numbered lists (`1. ...`, `2. ...` or `1) ...`)
    4. Bullet lists (`- ...` / `* ...`) or blank-line separated paragraphs
    """
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    masked, blocks = _mask_code_fences(text)

    # 1. Explicit `---` divider on its own line (outside code fences)
    hr_parts = re.split(r"\n\s*---+\s*\n", masked)
    if len(hr_parts) > 1:
        return [_unmask_code_fences(p, blocks).strip() for p in hr_parts if p.strip()]

    lines = masked.split("\n")

    # 2. Markdown task list `- [ ] ...` or `- [x] ...`
    checklist_re = re.compile(r"^\s*[-*+]\s*\[[ xX]?\]\s+(.+)$")
    if sum(1 for ln in lines if checklist_re.match(ln)) >= 2:
        items: List[str] = []
        current: List[str] = []
        for ln in lines:
            m = checklist_re.match(ln)
            if m:
                if current:
                    items.append(_unmask_code_fences("\n".join(current), blocks).strip())
                current = [m.group(1).strip()]
            elif current and ln.strip():
                current.append(ln.strip())
        if current:
            items.append(_unmask_code_fences("\n".join(current), blocks).strip())
        return [it for it in items if it]

    # 3. Numbered list `1. ...` / `2) ...`
    numbered_re = re.compile(r"^\s*(\d+)[.)、]\s+(.+)$")
    if sum(1 for ln in lines if numbered_re.match(ln)) >= 2:
        items = []
        current = []
        for ln in lines:
            m = numbered_re.match(ln)
            if m:
                if current:
                    items.append(_unmask_code_fences("\n".join(current), blocks).strip())
                current = [m.group(2).strip()]
            elif current:
                current.append(ln)
        if current:
            items.append(_unmask_code_fences("\n".join(current), blocks).strip())
        return [it.strip() for it in items if it.strip()]

    # 4. Bullet list `- ...` / `* ...` / `• ...`
    bullet_re = re.compile(r"^\s*[-*•]\s+(.+)$")
    if sum(1 for ln in lines if bullet_re.match(ln)) >= 2:
        items = []
        current = []
        for ln in lines:
            m = bullet_re.match(ln)
            if m:
                if current:
                    items.append(_unmask_code_fences("\n".join(current), blocks).strip())
                current = [m.group(1).strip()]
            elif current and ln.strip():
                current.append(ln.strip())
        if current:
            items.append(_unmask_code_fences("\n".join(current), blocks).strip())
        return [it for it in items if it]

    # 5. Double-newline paragraphs, or single non-empty lines
    paragraphs = [
        _unmask_code_fences(p, blocks).strip()
        for p in re.split(r"\n\s*\n", masked)
        if p.strip()
    ]
    if len(paragraphs) > 1:
        return paragraphs

    if blocks:
        return [text]

    non_empty_lines = [ln.strip() for ln in lines if ln.strip()]
    return non_empty_lines if len(non_empty_lines) > 1 else [text]


def clean_session_title(raw_input: str, fallback_id: str) -> str:
    cleaned = re.sub(r"<[^>]+>", " ", raw_input or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return f"会话 {fallback_id[:8]}"
    return cleaned[:42] + ("…" if len(cleaned) > 42 else "")


# ---------------------------------------------------------------------------
# High-Level Queue Operations
# ---------------------------------------------------------------------------


def add_items(
    scope: str,
    prompts: List[str],
    position: Any = "end",
    priority: str = "normal",
    status: str = "ready",
    note: str = "",
    source: str = "ui",
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    norm_scope = normalize_scope(scope)
    prio = priority if priority in VALID_PRIORITIES else "normal"
    st = status if status in VALID_STATUSES else "ready"
    cleaned_prompts = [str(p).strip() for p in prompts if str(p).strip()]
    if not cleaned_prompts:
        raise ValueError("待入队提示词内容不能为空")

    def _op(state: Dict[str, Any]) -> List[Dict[str, Any]]:
        q = ensure_queue(state, norm_scope)
        now = utc_now_iso()
        created: List[Dict[str, Any]] = []
        for p in cleaned_prompts:
            created.append(
                {
                    "id": make_id("fq"),
                    "prompt": p,
                    "note": str(note or "").strip(),
                    "priority": prio,
                    "status": st,
                    "source": source,
                    "createdAt": now,
                    "updatedAt": now,
                }
            )

        if position == "top" or position == 0 or position == "0":
            q["items"] = created + q["items"]
        elif isinstance(position, int) and 0 <= position <= len(q["items"]):
            q["items"] = q["items"][:position] + created + q["items"][position:]
        else:
            q["items"].extend(created)

        q["updatedAt"] = now
        return created

    return mutate_state(_op)


def reorder_items(
    scope: str,
    ordered_ids: Optional[List[str]] = None,
    item_id: Optional[str] = None,
    direction: Optional[str] = None,
    target_index: Optional[int] = None,
    reverse: bool = False,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        q = ensure_queue(state, norm_scope)
        items = q["items"]
        if not items:
            return q

        if reverse:
            items.reverse()
        elif ordered_ids is not None:
            by_id = {it["id"]: it for it in items}
            seen = set()
            reordered: List[Dict[str, Any]] = []
            for oid in ordered_ids:
                if oid in by_id and oid not in seen:
                    reordered.append(by_id[oid])
                    seen.add(oid)
            # Keep any items not mentioned at the end so nothing is ever lost
            for it in items:
                if it["id"] not in seen:
                    reordered.append(it)
            q["items"] = reordered
        elif item_id:
            idx = next((i for i, it in enumerate(items) if it["id"] == item_id), -1)
            if idx == -1:
                raise ValueError(f"未找到队列项: {item_id}")
            item = items.pop(idx)
            if direction == "top":
                new_idx = 0
            elif direction == "bottom":
                new_idx = len(items)
            elif direction == "up":
                new_idx = max(0, idx - 1)
            elif direction == "down":
                new_idx = min(len(items), idx + 1)
            elif target_index is not None:
                new_idx = max(0, min(len(items), int(target_index)))
            else:
                new_idx = idx
            items.insert(new_idx, item)

        q["updatedAt"] = utc_now_iso()
        return q

    return mutate_state(_op)


def update_item(
    scope: str,
    item_id: str,
    prompt: Optional[str] = None,
    note: Optional[str] = None,
    priority: Optional[str] = None,
    status: Optional[str] = None,
    target_scope: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        q = ensure_queue(state, norm_scope)
        idx = next((i for i, it in enumerate(q["items"]) if it["id"] == item_id), -1)
        if idx == -1:
            raise ValueError(f"未找到队列项: {item_id}")

        item = q["items"][idx]
        now = utc_now_iso()
        if prompt is not None:
            cleaned = str(prompt).strip()
            if not cleaned:
                raise ValueError("提示词内容不能为空")
            item["prompt"] = cleaned
        if note is not None:
            item["note"] = str(note).strip()
        if priority is not None:
            if priority not in VALID_PRIORITIES:
                raise ValueError(f"无效优先级: {priority}")
            item["priority"] = priority
        if status is not None:
            if status not in VALID_STATUSES:
                raise ValueError(f"无效状态: {status}")
            item["status"] = status
        item["updatedAt"] = now
        q["updatedAt"] = now

        if target_scope is not None:
            dest_scope = normalize_scope(target_scope)
            if dest_scope != norm_scope:
                q["items"].pop(idx)
                dest_q = ensure_queue(state, dest_scope)
                dest_q["items"].append(item)
                dest_q["updatedAt"] = now

        return item

    return mutate_state(_op)


def remove_items(
    scope: str, item_id: Optional[str] = None, clear_all: bool = False
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        q = ensure_queue(state, norm_scope)
        now = utc_now_iso()
        removed: List[Dict[str, Any]] = []
        if clear_all:
            removed = list(q["items"])
            q["items"] = []
        elif item_id == "__last__":
            if q["items"]:
                removed = [q["items"].pop()]
        elif item_id:
            idx = next((i for i, it in enumerate(q["items"]) if it["id"] == item_id), -1)
            if idx == -1:
                raise ValueError(f"未找到队列项: {item_id}")
            removed = [q["items"].pop(idx)]
        else:
            raise ValueError("必须指定 item_id 或 clear_all=True")

        if removed:
            trash_entry = {
                "trashId": make_id("tr"),
                "scope": norm_scope,
                "deletedAt": now,
                "items": removed,
            }
            state["trash"] = [trash_entry] + state["trash"][: MAX_TRASH - 1]
            q["updatedAt"] = now
        return {"removed": removed, "count": len(removed)}

    return mutate_state(_op)


def undo_last_delete(scope: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        if not state["trash"]:
            raise ValueError("没有可撤销的删除记录")
        idx = 0
        if scope:
            norm = normalize_scope(scope)
            idx = next(
                (i for i, t in enumerate(state["trash"]) if t.get("scope") == norm), -1
            )
            if idx == -1:
                idx = 0
        entry = state["trash"].pop(idx)
        target_scope = normalize_scope(entry.get("scope") or "global")
        q = ensure_queue(state, target_scope)
        restored = entry.get("items") or []
        q["items"].extend(restored)
        q["updatedAt"] = utc_now_iso()
        return {"scope": target_scope, "restored": restored}

    return mutate_state(_op)


def set_queue_paused(
    scope: str, paused: bool, reason: str = ""
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        q = ensure_queue(state, norm_scope)
        q["paused"] = bool(paused)
        q["pauseReason"] = str(reason).strip() if paused else ""
        q["updatedAt"] = utc_now_iso()
        return q

    return mutate_state(_op)


def update_settings(patch: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        s = state["settings"]
        for key in ("pauseOnError", "requireFullyIdle", "consumeGlobalQueue"):
            if isinstance(patch.get(key), bool):
                s[key] = patch[key]
        if patch.get("theme") in ("auto", "dark", "light"):
            s["theme"] = patch["theme"]
        if patch.get("lang") in ("auto", "zh", "en"):
            s["lang"] = patch["lang"]
        if isinstance(patch.get("recipes"), list):
            cleaned = []
            for r in patch["recipes"][:20]:
                if isinstance(r, dict) and str(r.get("label", "")).strip() and str(r.get("prompt", "")).strip():
                    cleaned.append(
                        {
                            "id": str(r.get("id") or make_id("rcp")),
                            "label": str(r["label"]).strip()[:32],
                            "prompt": str(r["prompt"]).strip(),
                        }
                    )
            s["recipes"] = cleaned
        return s

    return mutate_state(_op)


def pop_for_dispatch(
    scope: str,
    item_id: Optional[str] = None,
    target_session_id: Optional[str] = None,
    via: str = "ui_send",
    allow_global_fallback: bool = False,
    respect_paused: bool = False,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        now = utc_now_iso()
        scopes_to_check = [norm_scope]
        if (
            allow_global_fallback
            and norm_scope != "global"
            and state["settings"].get("consumeGlobalQueue", True)
        ):
            scopes_to_check.append("global")

        popped_item: Optional[Dict[str, Any]] = None
        popped_from_scope: Optional[str] = None
        remaining_ready = 0

        for sc in scopes_to_check:
            q = ensure_queue(state, sc)
            if respect_paused and q.get("paused"):
                continue

            if item_id:
                idx = next((i for i, it in enumerate(q["items"]) if it["id"] == item_id), -1)
            else:
                idx = next(
                    (i for i, it in enumerate(q["items"]) if it.get("status") == "ready"),
                    -1,
                )

            if idx != -1:
                popped_item = q["items"].pop(idx)
                popped_from_scope = sc
                q["updatedAt"] = now
                break

        if not popped_item:
            return None

        # Calculate remaining ready count across active session + optional global
        session_q = ensure_queue(state, norm_scope)
        remaining_ready = sum(
            1 for it in session_q["items"] if it.get("status") == "ready"
        )
        if (
            allow_global_fallback
            and norm_scope != "global"
            and state["settings"].get("consumeGlobalQueue", True)
            and not state["queues"]["global"].get("paused")
        ):
            remaining_ready += sum(
                1
                for it in state["queues"]["global"]["items"]
                if it.get("status") == "ready"
            )

        hist_entry = {
            "id": popped_item["id"],
            "prompt": popped_item["prompt"],
            "note": popped_item.get("note", ""),
            "priority": popped_item.get("priority", "normal"),
            "fromScope": popped_from_scope,
            "targetSessionId": target_session_id or (norm_scope if norm_scope != "global" else ""),
            "dispatchedVia": via,
            "dispatchedAt": now,
        }
        state["history"] = [hist_entry] + state["history"][: MAX_HISTORY - 1]

        return {
            "item": popped_item,
            "fromScope": popped_from_scope,
            "remainingReady": remaining_ready,
            "historyEntry": hist_entry,
        }

    return mutate_state(_op)


def requeue_history_item(
    scope: str, history_id: str, position: str = "end"
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        found = next(
            (h for h in state.get("history", []) if h.get("id") == history_id), None
        )
        if not found:
            raise ValueError(f"未找到历史记录: {history_id}")
        q = ensure_queue(state, norm_scope)
        now = utc_now_iso()
        prio = str(found.get("priority") or "normal")
        if prio not in VALID_PRIORITIES:
            prio = "normal"
        created = {
            "id": make_id("fq"),
            "prompt": str(found["prompt"]).strip(),
            "note": str(found.get("note") or "").strip(),
            "priority": prio,
            "status": "ready",
            "source": "requeue",
            "createdAt": now,
            "updatedAt": now,
        }
        if position == "top":
            q["items"].insert(0, created)
        else:
            q["items"].append(created)
        q["updatedAt"] = now
        return created

    return mutate_state(_op)


def clear_history() -> Tuple[Dict[str, Any], None]:
    def _op(state: Dict[str, Any]) -> None:
        state["history"] = []

    return mutate_state(_op)


def record_direct_history(
    scope: str,
    prompt: str,
    target_session_id: str = "",
    via: str = "steer_now",
    note: str = "",
    priority: str = "high",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)
    cleaned = str(prompt or "").strip()
    if not cleaned:
        raise ValueError("提示词内容不能为空")

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now_iso()
        entry = {
            "id": make_id("steer"),
            "prompt": cleaned,
            "note": str(note or "").strip(),
            "priority": priority if priority in VALID_PRIORITIES else "high",
            "fromScope": norm_scope,
            "targetSessionId": str(target_session_id or ""),
            "dispatchedVia": via,
            "dispatchedAt": now,
        }
        state["history"] = [entry] + state["history"][: MAX_HISTORY - 1]
        return entry

    return mutate_state(_op)


def set_all_items_status(
    scope: str, status: str
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)
    if status not in VALID_STATUSES:
        raise ValueError(f"无效状态: {status}")

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        q = ensure_queue(state, norm_scope)
        now = utc_now_iso()
        for it in q["items"]:
            it["status"] = status
            it["updatedAt"] = now
        q["updatedAt"] = now
        return q

    return mutate_state(_op)
