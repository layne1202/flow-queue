#!/usr/bin/env python3
"""
Antigravity Lifecycle Hook Handler for FlowQueue (`PreInvocation` + `Stop`) — v1.1.0

- `PreInvocation`:
  1. Records live session activity (`status: "running"`), workspace paths, and title.
  2. Pops any staged `pendingEcho[conversationId]` entries and injects inline
     `metadata.user_markdown` steps so commands & attachments dispatched from FlowQueue
     are ALWAYS visibly displayed in the left main chat stream (with 0 duplicate model tokens).
- `Stop`:
  1. Auto-pauses queue on abnormal stops (`ERROR`, `USER_CANCELED`, etc.) when `pauseOnError` is true.
  2. Waits safely while background tasks (`fullyIdle == false`) are running.
  3. Atomically pops the #1 `ready` item (materializing any image/file attachments into the
     conversation brain directory), stages a left-chat visual echo for the immediate next
     `PreInvocation`, and returns `{"decision": "continue", "reason": ...}`.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
from typing import Any, Dict, List

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from queue_store import (  # noqa: E402
    ECHO_TTL_SECONDS,
    MAX_SESSIONS,
    SESSION_ID_RE,
    build_dispatch_prompt,
    clean_session_title,
    ensure_queue,
    format_echo_markdown,
    make_id,
    materialize_attachments_for_session,
    mutate_state,
    utc_now_iso,
)

ABNORMAL_STOP_REASONS = {
    "ERROR",
    "USER_CANCELED",
    "MAX_INVOCATIONS",
    "MAX_TOKEN_BUDGET_EXCEEDED",
}

REASON_LABELS_ZH = {
    "ERROR": "执行报错 (ERROR)",
    "USER_CANCELED": "用户手动中断 (USER_CANCELED)",
    "MAX_INVOCATIONS": "达到单轮最大步数上限 (MAX_INVOCATIONS)",
    "MAX_TOKEN_BUDGET_EXCEEDED": "达到上下文预算上限 (MAX_TOKEN_BUDGET_EXCEEDED)",
}

REASON_LABELS_EN = {
    "ERROR": "Execution Error (ERROR)",
    "USER_CANCELED": "Canceled by User (USER_CANCELED)",
    "MAX_INVOCATIONS": "Max Invocations Reached (MAX_INVOCATIONS)",
    "MAX_TOKEN_BUDGET_EXCEEDED": "Token Budget Exceeded (MAX_TOKEN_BUDGET_EXCEEDED)",
}


def is_english(settings: Dict[str, Any]) -> bool:
    return settings.get("lang") == "en"


def prune_old_sessions(sessions: Dict[str, Dict[str, Any]]) -> None:
    if len(sessions) <= MAX_SESSIONS:
        return
    ordered = sorted(
        sessions.values(), key=lambda item: item.get("updatedAt", ""), reverse=True
    )
    keep_ids = {item["id"] for item in ordered[:MAX_SESSIONS]}
    for sid in list(sessions.keys()):
        if sid not in keep_ids:
            sessions.pop(sid, None)


def handle_pre_invocation(payload: Dict[str, Any]) -> Dict[str, Any]:
    conv_id = str(payload.get("conversationId") or "").strip()
    if not SESSION_ID_RE.match(conv_id):
        return {}

    last_input = str(payload.get("lastUserInput") or "").strip()
    workspaces = [
        str(p) for p in (payload.get("workspacePaths") or []) if isinstance(p, str)
    ][:8]

    def _op(state: Dict[str, Any]) -> List[Dict[str, Any]]:
        now = utc_now_iso()
        existing = state["sessions"].get(conv_id)
        if existing:
            existing["status"] = "running"
            if workspaces:
                existing["workspacePaths"] = workspaces
            if existing["title"].startswith("会话 ") and last_input:
                existing["title"] = clean_session_title(last_input, conv_id)
            existing["updatedAt"] = now
        else:
            state["sessions"][conv_id] = {
                "id": conv_id,
                "title": clean_session_title(last_input, conv_id),
                "status": "running",
                "workspacePaths": workspaces,
                "lastTerminationReason": "",
                "updatedAt": now,
            }
            prune_old_sessions(state["sessions"])

        if conv_id in state["queues"]:
            q = state["queues"][conv_id]
            if q["title"].startswith("会话 ") and state["sessions"][conv_id]["title"]:
                q["title"] = state["sessions"][conv_id]["title"]

        # Pop any staged FlowQueue visual echoes for left main chat inline rendering!
        echoes = state.get("pendingEcho", {}).pop(conv_id, [])
        if not echoes or not state["settings"].get("echoToChat", True):
            return []

        now_ts = time.time()
        lang = "en" if is_english(state["settings"]) else "zh"
        inject_steps: List[Dict[str, Any]] = []
        for entry in echoes:
            if (now_ts - float(entry.get("createdAtEpoch") or now_ts)) > ECHO_TTL_SECONDS:
                continue
            md = format_echo_markdown(entry, lang=lang)
            inject_steps.append(
                {
                    "systemMessage": {
                        "systemMessage": "",
                        "metadata": {
                            "user_markdown": md,
                        },
                    }
                }
            )
        return inject_steps

    _, steps = mutate_state(_op)
    if steps:
        return {"injectSteps": steps}
    return {}


def handle_stop(payload: Dict[str, Any]) -> Dict[str, Any]:
    conv_id = str(payload.get("conversationId") or "").strip()
    if not SESSION_ID_RE.match(conv_id):
        return {}

    term_reason = str(payload.get("terminationReason") or "NO_TOOL_CALL").strip()
    err_text = str(payload.get("error") or "").strip()
    fully_idle = payload.get("fullyIdle", True)
    last_input = str(payload.get("lastUserInput") or "").strip()
    workspaces = [
        str(p) for p in (payload.get("workspacePaths") or []) if isinstance(p, str)
    ][:8]

    def _op(state: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now_iso()
        settings = state["settings"]

        sess = state["sessions"].get(conv_id)
        if not sess:
            sess = {
                "id": conv_id,
                "title": clean_session_title(last_input, conv_id),
                "status": "idle",
                "workspacePaths": workspaces,
                "lastTerminationReason": term_reason,
                "updatedAt": now,
            }
            state["sessions"][conv_id] = sess
            prune_old_sessions(state["sessions"])
        else:
            sess["status"] = "idle"
            sess["lastTerminationReason"] = term_reason
            if workspaces:
                sess["workspacePaths"] = workspaces
            if sess["title"].startswith("会话 ") and last_input:
                sess["title"] = clean_session_title(last_input, conv_id)
            sess["updatedAt"] = now

        session_q = state["queues"].get(conv_id)
        global_q = state["queues"].get("global")

        has_pending_ready = bool(
            (session_q and any(it.get("status") == "ready" for it in session_q["items"]))
            or (
                settings.get("consumeGlobalQueue", True)
                and global_q
                and not global_q.get("paused")
                and any(it.get("status") == "ready" for it in global_q["items"])
            )
        )

        # 1. Safety auto-pause on error / manual cancel / budget exhaustion
        if term_reason in ABNORMAL_STOP_REASONS or bool(err_text):
            if settings.get("pauseOnError", True) and has_pending_ready:
                q = ensure_queue(state, conv_id, sess["title"])
                q["paused"] = True
                if is_english(settings):
                    human_reason = REASON_LABELS_EN.get(term_reason, term_reason)
                    q["pauseReason"] = (
                        f"Queue auto-paused after {human_reason} to protect session context."
                    )
                else:
                    human_reason = REASON_LABELS_ZH.get(term_reason, term_reason)
                    if err_text and term_reason != "USER_CANCELED":
                        q["pauseReason"] = f"上一轮因 {human_reason} 停止，已自动暂停后续队列保护上下文"
                    else:
                        q["pauseReason"] = f"检测到 {human_reason}，已自动暂停后续排队任务"
                q["updatedAt"] = now
            return {}

        # 2. Only auto-dispatch on clean natural turn completion
        if term_reason != "NO_TOOL_CALL":
            return {}

        # 3. Wait if background tasks/subagents are still running
        if settings.get("requireFullyIdle", True) and fully_idle is False:
            return {}

        # 4. Pop first `ready` item
        candidate_scopes = [conv_id]
        if settings.get("consumeGlobalQueue", True):
            candidate_scopes.append("global")

        popped_item = None
        popped_scope = ""
        for sc in candidate_scopes:
            q = state["queues"].get(sc)
            if not q or q.get("paused"):
                continue
            ready_idx = next(
                (i for i, it in enumerate(q["items"]) if it.get("status") == "ready"),
                -1,
            )
            if ready_idx != -1:
                popped_item = q["items"].pop(ready_idx)
                popped_scope = sc
                q["updatedAt"] = now
                break

        if not popped_item:
            return {}

        rem_session = sum(
            1
            for it in (state["queues"].get(conv_id, {}).get("items") or [])
            if it.get("status") == "ready"
        )
        rem_global = (
            sum(
                1
                for it in (state["queues"].get("global", {}).get("items") or [])
                if it.get("status") == "ready"
            )
            if settings.get("consumeGlobalQueue", True)
            and not state["queues"]["global"].get("paused")
            else 0
        )
        remaining_total = rem_session + rem_global

        # Materialize attachments into the active conversation's brain dir
        mat_atts = materialize_attachments_for_session(
            popped_item.get("attachments") or [], conv_id
        )
        lang = "en" if is_english(settings) else "zh"
        full_prompt = build_dispatch_prompt(popped_item["prompt"], mat_atts, lang=lang)

        # Stage visual echo so the very next `PreInvocation` renders it inline in left chat!
        if settings.get("echoToChat", True):
            echo_bucket = state["pendingEcho"].setdefault(conv_id, [])
            echo_bucket.append(
                {
                    "echoId": make_id("echo"),
                    "prompt": popped_item["prompt"],
                    "note": popped_item.get("note", ""),
                    "attachments": mat_atts,
                    "via": "stop_hook",
                    "createdAtEpoch": time.time(),
                }
            )

        sess["status"] = "running"
        hist_entry = {
            "id": popped_item["id"],
            "prompt": popped_item["prompt"],
            "note": popped_item.get("note", ""),
            "priority": popped_item.get("priority", "normal"),
            "attachments": mat_atts,
            "fromScope": popped_scope,
            "targetSessionId": conv_id,
            "dispatchedVia": "stop_hook",
            "dispatchedAt": now,
        }
        state["history"] = [hist_entry] + state["history"][:59]

        if lang == "en":
            scope_badge = "Session Queue" if popped_scope == conv_id else "Global Queue"
            note_line = f"\nNote: {popped_item['note']}" if popped_item.get("note") else ""
            reason_msg = (
                f"[FlowQueue Auto-Continue · Source: {scope_badge} · Remaining Ready: {remaining_total}]"
                f"{note_line}\n"
                f"The previous turn finished cleanly. Execute the user's next queued request below and reply directly to the user:\n\n"
                f"<USER_QUEUED_TASK>\n{full_prompt}\n</USER_QUEUED_TASK>"
            )
        else:
            scope_badge = "当前会话队列" if popped_scope == conv_id else "全局共享队列"
            note_line = (
                f"\n附注说明：{popped_item['note']}" if popped_item.get("note") else ""
            )
            reason_msg = (
                f"[FlowQueue 自动续接 · 来源：{scope_badge} · 队列剩余就绪：{remaining_total} 条]"
                f"{note_line}\n"
                f"上一轮任务已顺利完成。请将下方排队指令视为用户的新一轮正式请求直接执行并回复用户：\n\n"
                f"<USER_QUEUED_TASK>\n{full_prompt}\n</USER_QUEUED_TASK>"
            )

        return {
            "decision": "continue",
            "reason": reason_msg,
        }

    _, hook_response = mutate_state(_op)
    return hook_response


def main() -> int:
    parser = argparse.ArgumentParser(description="FlowQueue lifecycle hook")
    parser.add_argument("--event", default="Stop", choices=["PreInvocation", "Stop"])
    args = parser.parse_args()

    raw_stdin = sys.stdin.read().strip()
    if not raw_stdin:
        sys.stdout.write("{}\n")
        return 0

    try:
        payload = json.loads(raw_stdin)
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        sys.stdout.write("{}\n")
        return 0

    try:
        if args.event == "PreInvocation":
            out = handle_pre_invocation(payload)
        else:
            out = handle_stop(payload)
    except Exception as exc:
        sys.stderr.write(f"[flow-queue hook error] {exc}\n")
        out = {}

    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
