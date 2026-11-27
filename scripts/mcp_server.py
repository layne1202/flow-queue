#!/usr/bin/env python3
"""
FlowQueue Zero-Dependency Stdio MCP Server (JSON-RPC 2.0)

Exposes queue orchestration tools directly to the Antigravity Agent so users can
also manage their visual prompt queue via natural language in chat.
"""

from __future__ import annotations

import json
import pathlib
import sys
from typing import Any, Dict, List, Optional

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from queue_store import (  # noqa: E402
    add_items,
    normalize_scope,
    read_state,
    remove_items,
    reorder_items,
    set_queue_paused,
    split_batch_text,
    undo_last_delete,
    update_item,
    update_settings,
)

TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "name": "queue_list",
        "description": "查看指定会话（conversationId）或全局共享池（global）中的排队任务列表、暂停状态与最近历史记录。省略 scope 时默认返回最近活跃会话队列及全局共享池。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "description": "队列作用域：传入会话 ID（conversationId）或 'global'。留空则自动选择最近活跃会话并返回全局概览。",
                },
                "include_history": {
                    "type": "boolean",
                    "description": "是否附带最近已投喂的历史记录（默认 false）。",
                },
            },
        },
    },
    {
        "name": "queue_add",
        "description": "向 FlowQueue 任务队列添加一条或多条提示词任务，支持置顶插队（position='top'）、批量文本自动拆条（batch_text）、优先级标签与暂挂（status='held'）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "description": "目标队列作用域：会话 ID 或 'global'（留空默认最近活跃会话，无活跃会话则写入 'global'）。",
                },
                "prompts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "按顺序加入队列的多条独立提示词列表。",
                },
                "prompt": {
                    "type": "string",
                    "description": "单条提示词内容（与 prompts / batch_text 三选一即可）。",
                },
                "batch_text": {
                    "type": "string",
                    "description": "多步骤长文本（支持编号列表、Markdown 任务列表 `- [ ]` 或 `---` 分隔），会自动拆分为多条有序队列卡片。",
                },
                "position": {
                    "type": "string",
                    "enum": ["end", "top"],
                    "description": "'end' 追加到队尾（默认），'top' 置顶插队到 #1 位置。",
                },
                "priority": {
                    "type": "string",
                    "enum": ["normal", "high", "check"],
                    "description": "任务标签：'normal' 普通、'high' 优先、'check' 验证测试。",
                },
                "status": {
                    "type": "string",
                    "enum": ["ready", "held"],
                    "description": "'ready' 就绪自动续接（默认），'held' 暂挂跳过（保留位置但不自动触发）。",
                },
                "note": {
                    "type": "string",
                    "description": "可选简短备注。",
                },
            },
        },
    },
    {
        "name": "queue_reorder",
        "description": "调整 FlowQueue 队列中任务的执行顺序：可传入完整 ordered_ids 数组重排，或指定单条 item_id 执行置顶（top）、置底（bottom）、上移（up）、下移（down）或移动到指定下标（target_index，从 0 开始）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "string",
                    "description": "队列作用域（会话 ID 或 'global'）。",
                },
                "ordered_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "按新顺序排列的任务 ID 数组。",
                },
                "item_id": {
                    "type": "string",
                    "description": "要移动的单条任务 ID。",
                },
                "direction": {
                    "type": "string",
                    "enum": ["top", "bottom", "up", "down"],
                    "description": "移动方向：置顶(top)、置底(bottom)、上移一位(up)、下移一位(down)。",
                },
                "target_index": {
                    "type": "integer",
                    "description": "移动到目标索引位置（0 表示排第一）。",
                },
            },
        },
    },
    {
        "name": "queue_update",
        "description": "修改队列中某条任务的提示词文本、备注、优先级、暂挂/就绪状态（held / ready），或将其转移到另一个会话/全局队列（target_scope）。",
        "inputSchema": {
            "type": "object",
            "required": ["item_id"],
            "properties": {
                "scope": {
                    "type": "string",
                    "description": "当前所在队列作用域。",
                },
                "item_id": {
                    "type": "string",
                    "description": "要更新的任务 ID。",
                },
                "prompt": {"type": "string", "description": "修改后的提示词全文。"},
                "note": {"type": "string", "description": "修改后的备注。"},
                "priority": {
                    "type": "string",
                    "enum": ["normal", "high", "check"],
                },
                "status": {
                    "type": "string",
                    "enum": ["ready", "held"],
                    "description": "'ready' 恢复自动执行，'held' 暂挂跳过。",
                },
                "target_scope": {
                    "type": "string",
                    "description": "可选：将该任务迁移至目标会话 ID 或 'global'。",
                },
            },
        },
    },
    {
        "name": "queue_remove",
        "description": "删除指定排队任务、清空当前队列，或撤销上一次删除（undo=true）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "description": "队列作用域。"},
                "item_id": {
                    "type": "string",
                    "description": "要删除的任务 ID（传 '__last__' 可撤回最后一条）。",
                },
                "clear_all": {
                    "type": "boolean",
                    "description": "是否清空该作用域下的全部排队任务。",
                },
                "undo": {
                    "type": "boolean",
                    "description": "设为 true 时恢复最近一次删除的任务。",
                },
            },
        },
    },
    {
        "name": "queue_set_paused",
        "description": "暂停或恢复队列的自动续接投喂，或更新全局安全策略（报错自动暂停 pauseOnError、等待后台任务空闲 requireFullyIdle、消费全局队列 consumeGlobalQueue）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "description": "队列作用域。"},
                "paused": {
                    "type": "boolean",
                    "description": "true 暂停自动投喂，false 恢复自动投喂。",
                },
                "reason": {"type": "string", "description": "暂停原因说明（可选）。"},
                "pauseOnError": {"type": "boolean"},
                "requireFullyIdle": {"type": "boolean"},
                "consumeGlobalQueue": {"type": "boolean"},
            },
        },
    },
]


def resolve_default_scope(explicit_scope: Optional[str]) -> str:
    if explicit_scope and str(explicit_scope).strip():
        return normalize_scope(explicit_scope)
    state = read_state()
    sessions = list(state.get("sessions", {}).values())
    if sessions:
        sessions.sort(key=lambda s: s.get("updatedAt", ""), reverse=True)
        return sessions[0]["id"]
    return "global"


def find_item_scope(state: Dict[str, Any], item_id: str, hint_scope: Optional[str]) -> str:
    if hint_scope and str(hint_scope).strip():
        norm = normalize_scope(hint_scope)
        q = state.get("queues", {}).get(norm)
        if q and any(it.get("id") == item_id for it in q.get("items", [])):
            return norm
    for sc, q in state.get("queues", {}).items():
        if any(it.get("id") == item_id for it in q.get("items", [])):
            return sc
    return resolve_default_scope(hint_scope)


def dispatch_tool_call(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "queue_list":
        state = read_state()
        scope = resolve_default_scope(args.get("scope"))
        session_q = state.get("queues", {}).get(
            scope,
            {
                "scope": scope,
                "title": state.get("sessions", {}).get(scope, {}).get("title")
                or ("全局共享待办池" if scope == "global" else f"会话 {scope[:8]}"),
                "paused": False,
                "pauseReason": "",
                "items": [],
            },
        )
        res: Dict[str, Any] = {
            "activeScope": scope,
            "queue": session_q,
            "globalQueue": state.get("queues", {}).get("global"),
            "settings": state.get("settings"),
            "recentSessions": sorted(
                state.get("sessions", {}).values(),
                key=lambda s: s.get("updatedAt", ""),
                reverse=True,
            )[:8],
        }
        if args.get("include_history"):
            res["history"] = state.get("history", [])[:15]
        return res

    if name == "queue_add":
        scope = resolve_default_scope(args.get("scope"))
        prompts: List[str] = []
        if isinstance(args.get("prompts"), list):
            prompts.extend(str(x) for x in args["prompts"] if str(x).strip())
        if args.get("prompt"):
            prompts.append(str(args["prompt"]))
        if args.get("batch_text"):
            prompts.extend(split_batch_text(str(args["batch_text"])))

        state, created = add_items(
            scope=scope,
            prompts=prompts,
            position=args.get("position", "end"),
            priority=args.get("priority", "normal"),
            status=args.get("status", "ready"),
            note=args.get("note", ""),
            source="mcp",
        )
        return {
            "scope": scope,
            "addedCount": len(created),
            "addedItems": created,
            "queueLength": len(state["queues"][scope]["items"]),
        }

    if name == "queue_reorder":
        state_now = read_state()
        item_id = args.get("item_id")
        scope = (
            find_item_scope(state_now, item_id, args.get("scope"))
            if item_id
            else resolve_default_scope(args.get("scope"))
        )
        _, q = reorder_items(
            scope=scope,
            ordered_ids=args.get("ordered_ids"),
            item_id=item_id,
            direction=args.get("direction"),
            target_index=args.get("target_index"),
        )
        return {"scope": scope, "items": q["items"]}

    if name == "queue_update":
        item_id = str(args.get("item_id") or "").strip()
        if not item_id:
            raise ValueError("缺少必填参数 item_id")
        scope = find_item_scope(read_state(), item_id, args.get("scope"))
        _, updated = update_item(
            scope=scope,
            item_id=item_id,
            prompt=args.get("prompt"),
            note=args.get("note"),
            priority=args.get("priority"),
            status=args.get("status"),
            target_scope=args.get("target_scope"),
        )
        return {"scope": args.get("target_scope") or scope, "updatedItem": updated}

    if name == "queue_remove":
        if args.get("undo"):
            _, restored = undo_last_delete(args.get("scope"))
            return restored
        item_id = args.get("item_id")
        scope = (
            find_item_scope(read_state(), str(item_id), args.get("scope"))
            if item_id and item_id != "__last__"
            else resolve_default_scope(args.get("scope"))
        )
        _, res = remove_items(
            scope=scope,
            item_id=item_id,
            clear_all=bool(args.get("clear_all", False)),
        )
        return {"scope": scope, **res}

    if name == "queue_set_paused":
        scope = resolve_default_scope(args.get("scope"))
        result: Dict[str, Any] = {"scope": scope}
        if isinstance(args.get("paused"), bool):
            _, q = set_queue_paused(
                scope=scope,
                paused=args["paused"],
                reason=str(args.get("reason") or ""),
            )
            result["paused"] = q["paused"]
            result["pauseReason"] = q["pauseReason"]

        settings_patch = {
            k: args[k]
            for k in ("pauseOnError", "requireFullyIdle", "consumeGlobalQueue")
            if isinstance(args.get(k), bool)
        }
        if settings_patch:
            _, s = update_settings(settings_patch)
            result["settings"] = s
        return result

    raise ValueError(f"未知 MCP 工具: {name}")


def send_jsonrpc(obj: Dict[str, Any], use_content_length: bool = False) -> None:
    raw = json.dumps(obj, ensure_ascii=False)
    if use_content_length:
        encoded = raw.encode("utf-8")
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        sys.stdout.buffer.write(header + encoded)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(raw + "\n")
        sys.stdout.flush()


def handle_rpc_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = msg.get("id")
    method = msg.get("method", "")
    params = msg.get("params") or {}

    # Notifications have no `id` and must not receive a response
    if req_id is None:
        return None

    if method == "initialize":
        client_ver = (
            params.get("protocolVersion")
            if isinstance(params, dict) and params.get("protocolVersion")
            else "2024-11-05"
        )
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {"tools": {}},
                "serverInfo": {
                    "name": "flow-queue",
                    "version": "1.1.0",
                },
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": TOOLS_SCHEMA},
        }

    if method == "tools/call":
        tool_name = params.get("name", "") if isinstance(params, dict) else ""
        tool_args = params.get("arguments") or {} if isinstance(params, dict) else {}
        try:
            output = dispatch_tool_call(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(output, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"FlowQueue 操作失败: {exc}"}],
                    "isError": True,
                },
            }

    if method in ("resources/list", "prompts/list"):
        key = "resources" if method.startswith("resources") else "prompts"
        return {"jsonrpc": "2.0", "id": req_id, "result": {key: []}}

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> int:
    stdin_buf = sys.stdin.buffer
    while True:
        first_line = stdin_buf.readline()
        if not first_line:
            return 0

        stripped = first_line.strip()
        if not stripped:
            continue

        use_cl = False
        if stripped.lower().startswith(b"content-length:"):
            use_cl = True
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin_buf.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stdin_buf.read(length)
            if not body:
                return 0
            raw_text = body.decode("utf-8", errors="replace")
        else:
            raw_text = stripped.decode("utf-8", errors="replace")

        try:
            msg = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            send_jsonrpc(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc}"},
                },
                use_content_length=use_cl,
            )
            continue

        if isinstance(msg, dict):
            resp = handle_rpc_message(msg)
            if resp is not None:
                send_jsonrpc(resp, use_content_length=use_cl)


if __name__ == "__main__":
    raise SystemExit(serve_stdio())
