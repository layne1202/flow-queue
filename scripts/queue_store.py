#!/usr/bin/env python3
"""
FlowQueue Shared Atomic State & Attachment Engine (v1.1.0, Zero Dependencies)

Provides cross-process safe state persistence, multimodal file/image attachment
storage, and left-chat `pendingEcho` staging shared by:
- Antigravity Lifecycle Hooks (`PreInvocation` inline echo + `Stop` auto-chain)
- Antigravity Stdio MCP Server (`flow-queue`)
- Sidecar Web UI Backend (`Node.js ESM + sidecar_sdk`)
"""

from __future__ import annotations

import base64
import contextlib
import copy
import datetime as dt
import errno
import json
import mimetypes
import os
import pathlib
import re
import shutil
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$")
ATTACHMENT_ID_RE = re.compile(r"^fqatt_[a-zA-Z0-9_-]{4,64}$")
VALID_PRIORITIES = {"normal", "high", "check"}
VALID_STATUSES = {"ready", "held"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".bmp"}

MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024  # 20 MB per file
MAX_HISTORY = 60
MAX_TRASH = 20
MAX_SESSIONS = 40
ECHO_TTL_SECONDS = 180.0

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


def get_app_data_dir() -> pathlib.Path:
    app_data = os.environ.get("ANTIGRAVITY_APP_DATA_DIR", "").strip()
    if app_data:
        return pathlib.Path(app_data).expanduser().resolve()
    return pathlib.Path.home() / ".gemini" / "antigravity"


def resolve_state_dir() -> pathlib.Path:
    override = os.environ.get("FLOW_QUEUE_STATE_DIR", "").strip()
    if override:
        p = pathlib.Path(override).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    target = get_app_data_dir() / "flow_queue"
    target.mkdir(parents=True, exist_ok=True)
    return target


def resolve_uploads_dir() -> pathlib.Path:
    d = resolve_state_dir() / "uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d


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


def sanitize_filename(name: str) -> str:
    base = os.path.basename(str(name or "attachment").strip())
    base = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", "_", base).strip(" ._")
    if not base:
        base = "attachment.bin"
    if len(base) > 80:
        stem, ext = os.path.splitext(base)
        base = stem[: max(1, 80 - len(ext))] + ext
    return base


def format_size_human(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def normalize_attachments(raw_list: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_list, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in raw_list[:16]:
        if not isinstance(item, dict):
            continue
        att_id = str(item.get("id") or "").strip()
        file_path = str(item.get("path") or "").strip()
        if not att_id or not file_path:
            continue
        name = sanitize_filename(str(item.get("name") or os.path.basename(file_path)))
        mime = str(item.get("mimeType") or mimetypes.guess_type(name)[0] or "application/octet-stream")
        ext = os.path.splitext(name)[1].lower()
        is_img = bool(item.get("isImage")) or mime.startswith("image/") or ext in IMAGE_EXTS
        out.append(
            {
                "id": att_id,
                "name": name,
                "mimeType": mime,
                "size": int(item.get("size") or 0),
                "path": file_path,
                "isImage": is_img,
            }
        )
    return out


def save_uploaded_attachment(
    filename: str, data_base64: str, mime_type: str = ""
) -> Dict[str, Any]:
    if not data_base64 or not str(data_base64).strip():
        raise ValueError("附件内容为空")
    raw_b64 = str(data_base64).strip()
    if "," in raw_b64 and raw_b64.startswith("data:"):
        header, raw_b64 = raw_b64.split(",", 1)
        if not mime_type and ";" in header:
            mime_type = header[5:].split(";", 1)[0]

    binary = base64.b64decode(raw_b64)
    if len(binary) > MAX_ATTACHMENT_BYTES:
        raise ValueError("单个附件大小不能超过 20 MB (Max 20 MB per file)")

    safe_name = sanitize_filename(filename)
    guessed_mime = mime_type or mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    ext = os.path.splitext(safe_name)[1].lower()
    if not ext and guessed_mime.startswith("image/"):
        sub = guessed_mime.split("/", 1)[1].split("+")[0]
        ext = ".jpg" if sub == "jpeg" else f".{sub}"
        safe_name = f"{safe_name}{ext}"

    att_id = make_id("fqatt")
    uploads_dir = resolve_uploads_dir()
    dest_path = uploads_dir / f"{att_id}_{safe_name}"
    dest_path.write_bytes(binary)

    is_img = guessed_mime.startswith("image/") or ext in IMAGE_EXTS
    return {
        "id": att_id,
        "name": safe_name,
        "mimeType": guessed_mime,
        "size": len(binary),
        "path": str(dest_path),
        "isImage": is_img,
    }


def resolve_attachment_file_by_id(att_id: str) -> Optional[Tuple[pathlib.Path, str]]:
    cleaned = str(att_id or "").strip()
    if not ATTACHMENT_ID_RE.match(cleaned):
        return None
    uploads_dir = resolve_uploads_dir().resolve()
    for p in uploads_dir.glob(f"{cleaned}_*"):
        resolved = p.resolve()
        if resolved.parent == uploads_dir and resolved.is_file():
            mime = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
            return resolved, mime
    return None


def materialize_attachments_for_session(
    attachments: List[Dict[str, Any]], session_id: Optional[str]
) -> List[Dict[str, Any]]:
    """
    Copies attachments into `<appDataDir>/brain/<session_id>/.flow_queue_uploads/`
    when a target conversation brain directory exists, ensuring zero-friction
    `read_file` multimodal access inside that conversation.
    """
    norm_atts = normalize_attachments(attachments)
    if not norm_atts or not session_id or not SESSION_ID_RE.match(session_id):
        return norm_atts

    brain_session_dir = get_app_data_dir() / "brain" / session_id
    if not brain_session_dir.is_dir():
        return norm_atts

    dest_dir = brain_session_dir / ".flow_queue_uploads"
    dest_dir.mkdir(parents=True, exist_ok=True)

    result: List[Dict[str, Any]] = []
    for att in norm_atts:
        copied = dict(att)
        src = pathlib.Path(att["path"])
        if src.is_file():
            target = dest_dir / f"{att['id']}_{sanitize_filename(att['name'])}"
            if not target.exists():
                try:
                    shutil.copy2(src, target)
                except OSError:
                    target = src
            copied["path"] = str(target)
        result.append(copied)
    return result


def build_dispatch_prompt(
    prompt: str, attachments: List[Dict[str, Any]], lang: str = "zh"
) -> str:
    base = str(prompt or "").strip()
    atts = normalize_attachments(attachments)
    if not atts:
        return base

    lines: List[str] = []
    if lang == "en":
        lines.append("<ATTACHED_FILES>")
        lines.append(
            "The user attached the following local file(s)/image(s) to this request. "
            "You MUST call `read_file` on each path below to inspect them before answering:"
        )
        for a in atts:
            kind = "Image" if a.get("isImage") else "File"
            lines.append(f"- [{kind}: {a['name']} ({a['mimeType']})]: {a['path']}")
        lines.append("</ATTACHED_FILES>")
    else:
        lines.append("<ATTACHED_FILES>")
        lines.append(
            "用户随本条指令附带了以下本地图片/附件文件，请务必先调用 `read_file` 工具读取对应路径查看内容后再回答："
        )
        for a in atts:
            kind = "图片" if a.get("isImage") else "附件"
            lines.append(f"- [{kind}: {a['name']} ({a['mimeType']})]: {a['path']}")
        lines.append("</ATTACHED_FILES>")

    if base:
        return f"{base}\n\n" + "\n".join(lines)
    return "\n".join(lines)


def format_echo_markdown(entry: Dict[str, Any], lang: str = "zh") -> str:
    via = str(entry.get("via") or "ui_send")
    prompt = str(entry.get("prompt") or "").strip()
    note = str(entry.get("note") or "").strip()
    atts = normalize_attachments(entry.get("attachments") or [])

    if lang == "en":
        via_badge = {
            "stop_hook": "Auto-Chained from Queue",
            "steer_now": "Immediate Steer",
            "new_session": "New Session",
        }.get(via, "Sent from FlowQueue")
        header = f"> **💬 User Request (FlowQueue · {via_badge})**"
    else:
        via_badge = {
            "stop_hook": "队列自动续接",
            "steer_now": "立即插队直发",
            "new_session": "新会话投喂",
        }.get(via, "面板投喂")
        header = f"> **💬 用户指令（FlowQueue · {via_badge}）**"

    out_lines = [header, ">"]
    if prompt:
        for ln in prompt.splitlines():
            out_lines.append(f"> {ln}" if ln.strip() else ">")

    if note:
        prefix = "Note" if lang == "en" else "附注"
        out_lines.extend([">", f"> 📌 *{prefix}: {note}*"])

    if atts:
        att_links = []
        for a in atts:
            icon = "🖼️" if a.get("isImage") else "📎"
            uri_path = pathlib.Path(a["path"]).as_posix()
            size_lbl = format_size_human(int(a.get("size") or 0))
            att_links.append(f"[{icon} {a['name']}](file://{uri_path}) *({size_lbl})*")
        att_title = "Attachments" if lang == "en" else "附件"
        out_lines.extend([">", f"> 📎 **{att_title}**：" + " · ".join(att_links)])

    return "\n".join(out_lines)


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
            "echoToChat": True,
            "theme": "auto",
            "lang": "auto",
            "recipes": copy.deepcopy(DEFAULT_RECIPES),
        },
        "queues": {
            "global": default_queue_obj("global", "全局共享待办池"),
        },
        "sessions": {},
        "pendingEcho": {},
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
        "pendingEcho": {},
        "history": [],
        "trash": [],
    }

    raw_settings = raw.get("settings")
    if isinstance(raw_settings, dict):
        for bool_key in ("pauseOnError", "requireFullyIdle", "consumeGlobalQueue", "echoToChat"):
            if isinstance(raw_settings.get(bool_key), bool):
                state["settings"][bool_key] = raw_settings[bool_key]
        if raw_settings.get("theme") in ("auto", "dark", "light"):
            state["settings"]["theme"] = raw_settings["theme"]
        if raw_settings.get("lang") in ("auto", "zh", "en"):
            state["settings"]["lang"] = raw_settings["lang"]
        if isinstance(raw_settings.get("recipes"), list):
            cleaned_recipes = []
            for r in raw_settings["recipes"][:20]:
                if (
                    isinstance(r, dict)
                    and str(r.get("label", "")).strip()
                    and str(r.get("prompt", "")).strip()
                ):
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
                atts = normalize_attachments(it.get("attachments"))
                if not prompt_txt and not atts:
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
                        "attachments": atts,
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

    raw_echo = raw.get("pendingEcho")
    if isinstance(raw_echo, dict):
        now_ts = time.time()
        for sid, entries in raw_echo.items():
            if not SESSION_ID_RE.match(str(sid)) or not isinstance(entries, list):
                continue
            valid_entries = [
                e
                for e in entries
                if isinstance(e, dict)
                and (now_ts - float(e.get("createdAtEpoch") or now_ts)) < ECHO_TTL_SECONDS
            ]
            if valid_entries:
                state["pendingEcho"][str(sid)] = valid_entries[:10]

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
    text = (raw_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    masked, blocks = _mask_code_fences(text)

    hr_parts = re.split(r"\n\s*---+\s*\n", masked)
    if len(hr_parts) > 1:
        return [_unmask_code_fences(p, blocks).strip() for p in hr_parts if p.strip()]

    lines = masked.split("\n")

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
# High-Level Queue & Echo Operations
# ---------------------------------------------------------------------------


def stage_pending_echo(
    target_session_id: str,
    prompt: str,
    note: str = "",
    attachments: Optional[List[Dict[str, Any]]] = None,
    via: str = "ui_send",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    sess_id = str(target_session_id or "").strip()
    mat_atts = materialize_attachments_for_session(attachments or [], sess_id or None)

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        lang = "en" if state["settings"].get("lang") == "en" else "zh"
        dispatch_text = build_dispatch_prompt(prompt, mat_atts, lang=lang)
        echo_id = make_id("echo")
        if sess_id and SESSION_ID_RE.match(sess_id) and state["settings"].get("echoToChat", True):
            entry = {
                "echoId": echo_id,
                "prompt": str(prompt or "").strip(),
                "note": str(note or "").strip(),
                "attachments": mat_atts,
                "via": via,
                "createdAtEpoch": time.time(),
            }
            bucket = state["pendingEcho"].setdefault(sess_id, [])
            bucket.append(entry)
        return {
            "echoId": echo_id,
            "dispatchText": dispatch_text,
            "attachments": mat_atts,
        }

    return mutate_state(_op)


def cancel_pending_echo(target_session_id: str, echo_id: str) -> Tuple[Dict[str, Any], None]:
    sess_id = str(target_session_id or "").strip()

    def _op(state: Dict[str, Any]) -> None:
        if sess_id in state["pendingEcho"]:
            state["pendingEcho"][sess_id] = [
                e for e in state["pendingEcho"][sess_id] if e.get("echoId") != echo_id
            ]
            if not state["pendingEcho"][sess_id]:
                state["pendingEcho"].pop(sess_id, None)

    return mutate_state(_op)


def add_items(
    scope: str,
    prompts: List[str],
    position: Any = "end",
    priority: str = "normal",
    status: str = "ready",
    note: str = "",
    attachments: Optional[List[Dict[str, Any]]] = None,
    source: str = "ui",
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    norm_scope = normalize_scope(scope)
    prio = priority if priority in VALID_PRIORITIES else "normal"
    st = status if status in VALID_STATUSES else "ready"
    norm_atts = normalize_attachments(attachments or [])
    cleaned_prompts = [str(p).strip() for p in prompts if str(p).strip()]

    if not cleaned_prompts and norm_atts:
        cleaned_prompts = ["请查看附带的图片/文件并处理。"]
    if not cleaned_prompts:
        raise ValueError("待入队提示词或附件不能为空")

    def _op(state: Dict[str, Any]) -> List[Dict[str, Any]]:
        q = ensure_queue(state, norm_scope)
        now = utc_now_iso()
        created: List[Dict[str, Any]] = []
        for idx, p in enumerate(cleaned_prompts):
            created.append(
                {
                    "id": make_id("fq"),
                    "prompt": p,
                    "note": str(note or "").strip(),
                    "priority": prio,
                    "status": st,
                    "attachments": copy.deepcopy(norm_atts) if idx == 0 else [],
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
    attachments: Optional[List[Dict[str, Any]]] = None,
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
        if attachments is not None:
            item["attachments"] = normalize_attachments(attachments)
        if prompt is not None:
            cleaned = str(prompt).strip()
            if not cleaned and not item.get("attachments"):
                raise ValueError("提示词内容不能为空")
            item["prompt"] = cleaned or "请查看附带的图片/文件并处理。"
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
        for key in ("pauseOnError", "requireFullyIdle", "consumeGlobalQueue", "echoToChat"):
            if isinstance(patch.get(key), bool):
                s[key] = patch[key]
        if patch.get("theme") in ("auto", "dark", "light"):
            s["theme"] = patch["theme"]
        if patch.get("lang") in ("auto", "zh", "en"):
            s["lang"] = patch["lang"]
        if isinstance(patch.get("recipes"), list):
            cleaned = []
            for r in patch["recipes"][:20]:
                if (
                    isinstance(r, dict)
                    and str(r.get("label", "")).strip()
                    and str(r.get("prompt", "")).strip()
                ):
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
            "attachments": normalize_attachments(popped_item.get("attachments")),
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
            "attachments": normalize_attachments(found.get("attachments")),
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
    attachments: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    norm_scope = normalize_scope(scope)
    norm_atts = normalize_attachments(attachments or [])
    cleaned = str(prompt or "").strip()
    if not cleaned and norm_atts:
        cleaned = "请查看附带的图片/文件并处理。"
    if not cleaned:
        raise ValueError("提示词内容不能为空")

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now_iso()
        entry = {
            "id": make_id("steer"),
            "prompt": cleaned,
            "note": str(note or "").strip(),
            "priority": priority if priority in VALID_PRIORITIES else "high",
            "attachments": norm_atts,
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
