#!/usr/bin/env python3
"""
Command-line JSON utility for FlowQueue (`queue_cli.py` — v1.1.0).
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
from typing import Any, Dict

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from queue_store import (  # noqa: E402
    SESSION_ID_RE,
    add_items,
    cancel_pending_echo,
    clear_history,
    pop_for_dispatch,
    read_state,
    record_direct_history,
    remove_items,
    reorder_items,
    requeue_history_item,
    save_uploaded_attachment,
    set_all_items_status,
    set_queue_paused,
    split_batch_text,
    stage_pending_echo,
    undo_last_delete,
    update_item,
    update_settings,
)


def run_action(action: str, data: Dict[str, Any]) -> Any:
    scope = str(data.get("scope") or "global")
    if action == "state":
        return read_state()
    if action == "split_preview":
        parts = split_batch_text(str(data.get("text") or ""))
        return {"parts": parts, "count": len(parts)}
    if action == "upload_attachment":
        att = save_uploaded_attachment(
            filename=str(data.get("filename") or "attachment"),
            data_base64=str(data.get("dataBase64") or ""),
            mime_type=str(data.get("mimeType") or ""),
        )
        return {"attachment": att}
    if action == "stage_echo":
        state, res = stage_pending_echo(
            target_session_id=str(data.get("targetSessionId") or ""),
            prompt=str(data.get("prompt") or ""),
            note=str(data.get("note") or ""),
            attachments=data.get("attachments"),
            via=str(data.get("via") or "ui_send"),
        )
        return {"state": state, **res}
    if action == "cancel_echo":
        state, _ = cancel_pending_echo(
            target_session_id=str(data.get("targetSessionId") or ""),
            echo_id=str(data.get("echoId") or ""),
        )
        return {"state": state}
    if action == "add":
        prompts = data.get("prompts")
        if not isinstance(prompts, list):
            if data.get("batch"):
                prompts = split_batch_text(str(data.get("prompt") or data.get("text") or ""))
            else:
                raw_p = str(data.get("prompt") or "").strip()
                prompts = [raw_p] if raw_p else []
        state, created = add_items(
            scope=scope,
            prompts=prompts,
            position=data.get("position", "end"),
            priority=str(data.get("priority") or "normal"),
            status=str(data.get("status") or "ready"),
            note=str(data.get("note") or ""),
            attachments=data.get("attachments"),
            source=str(data.get("source") or "cli"),
        )
        return {"state": state, "created": created}
    if action == "reorder":
        state, q = reorder_items(
            scope=scope,
            ordered_ids=data.get("orderedIds") or data.get("ordered_ids"),
            item_id=data.get("itemId") or data.get("item_id"),
            direction=data.get("direction"),
            target_index=data.get("targetIndex") if "targetIndex" in data else data.get("target_index"),
            reverse=bool(data.get("reverse", False)),
        )
        return {"state": state, "queue": q}
    if action == "update":
        state, item = update_item(
            scope=scope,
            item_id=str(data.get("itemId") or data.get("item_id") or ""),
            prompt=data.get("prompt"),
            note=data.get("note"),
            priority=data.get("priority"),
            status=data.get("status"),
            attachments=data.get("attachments"),
            target_scope=data.get("targetScope") or data.get("target_scope"),
        )
        return {"state": state, "item": item}
    if action == "remove":
        state, res = remove_items(
            scope=scope,
            item_id=data.get("itemId") or data.get("item_id"),
            clear_all=bool(data.get("clearAll") or data.get("clear_all")),
        )
        return {"state": state, **res}
    if action == "undo":
        state, res = undo_last_delete(data.get("scope"))
        return {"state": state, **res}
    if action == "pause":
        state, q = set_queue_paused(
            scope=scope,
            paused=bool(data.get("paused")),
            reason=str(data.get("reason") or ""),
        )
        return {"state": state, "queue": q}
    if action == "settings":
        state, s = update_settings(data)
        return {"state": state, "settings": s}
    if action == "pop":
        state, popped = pop_for_dispatch(
            scope=scope,
            item_id=data.get("itemId") or data.get("item_id"),
            target_session_id=data.get("targetSessionId"),
            via=str(data.get("via") or "ui_send"),
            allow_global_fallback=bool(data.get("allowGlobalFallback", False)),
            respect_paused=bool(data.get("respectPaused", False)),
        )
        return {"state": state, "popped": popped}
    if action == "requeue_history":
        state, created = requeue_history_item(
            scope=scope,
            history_id=str(data.get("historyId") or data.get("history_id") or ""),
            position=str(data.get("position") or "end"),
        )
        return {"state": state, "created": created}
    if action == "clear_history":
        state, _ = clear_history()
        return {"state": state}
    if action == "record_history":
        state, entry = record_direct_history(
            scope=scope,
            prompt=str(data.get("prompt") or ""),
            target_session_id=str(data.get("targetSessionId") or ""),
            via=str(data.get("via") or "steer_now"),
            note=str(data.get("note") or ""),
            priority=str(data.get("priority") or "high"),
            attachments=data.get("attachments"),
        )
        return {"state": state, "entry": entry}
    if action == "set_all_status":
        state, q = set_all_items_status(scope=scope, status=str(data.get("status") or "ready"))
        return {"state": state, "queue": q}
    if action == "dispatch_agentapi":
        prompt_txt = str(data.get("prompt") or "").strip()
        if not prompt_txt:
            raise ValueError("发送内容不能为空")
        bin_path = pathlib.Path.home() / ".gemini" / "antigravity" / "bin" / "agentapi"
        cmd_bin = str(bin_path) if bin_path.exists() else "agentapi"
        mode = str(data.get("mode") or "send-message")
        if mode == "new-conversation":
            args = [cmd_bin, "new-conversation"]
            if data.get("title"):
                args.append(f"--title={str(data['title']).strip()[:60]}")
            args.extend(["--", prompt_txt])
        else:
            sess_id = str(data.get("targetSessionId") or "").strip()
            if not SESSION_ID_RE.match(sess_id):
                raise ValueError("缺少有效会话 ID")
            args = [cmd_bin, "send-message", sess_id, prompt_txt]
        proc = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"agentapi exited {proc.returncode}")
        return {"ok": True, "stdout": proc.stdout.strip()}
    raise ValueError(f"Unknown action: {action}")


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "state"
    raw_arg = sys.argv[2] if len(sys.argv) > 2 else ""
    if not raw_arg and not sys.stdin.isatty():
        raw_arg = sys.stdin.read().strip()

    payload = json.loads(raw_arg) if raw_arg else {}
    try:
        out = run_action(action, payload)
        sys.stdout.write(json.dumps({"ok": True, "data": out}, ensure_ascii=False) + "\n")
        return 0
    except Exception as exc:
        sys.stdout.write(
            json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False) + "\n"
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
