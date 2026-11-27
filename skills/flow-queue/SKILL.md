---
name: flow-queue
description: Manage Antigravity's visual reorderable prompt queue (FlowQueue · 灵流队列). Use when the user asks to open the queue panel, queue up follow-up tasks, reorder/prioritize queued prompts, pause/hold queued steps, or split a multi-step plan into an auto-executing prompt queue.
---

# FlowQueue · 灵流队列

FlowQueue brings **Codex & Claude IDE-style prompt queuing and steering** to Antigravity through three tightly integrated layers:

1. **Auxiliary Side Pane UI (`sidecar://flow-queue/panel/`)**: Drag-and-drop reordering, 1-click pin-to-top (`⤒`), inline editing (`✎`), per-item Hold (`⏸`), smart batch splitting (`📑`), safety auto-pause, and immediate steering (`⚡`).
2. **Lifecycle Hook (`Stop` + `PreInvocation`)**: Automatically pops and continues with the `#1` ready task whenever the current turn completes cleanly (`NO_TOOL_CALL` + `fullyIdle`), while auto-pausing if an error or cancellation occurs.
3. **MCP Tools (`flow-queue`)**: Lets you inspect, populate, reorder, hold, or edit the user's visual queue directly from chat.

## Opening the Visual Queue Panel

Whenever the user wants to view or interact with the visual queue panel, include this clickable pill in your reply so they can toggle it in the right-hand Auxiliary Pane with one click:

[FlowQueue · 灵流队列](sidecar://flow-queue/panel/)

## Using MCP Queue Tools

When the user asks you to break a plan into queued tasks, add tasks, or reorder their queue:

- **`queue_list`**: Inspect the active session queue (`scope`: current `conversationId` or `"global"`).
- **`queue_add`**: Add single `prompt`, ordered `prompts` array, or `batch_text` (auto-splits numbered lists, `- [ ]` checklists, or `---` blocks). Set `position: "top"` to jump the line to `#1`, or `status: "held"` to stage drafts without auto-running yet.
- **`queue_reorder`**: Reorder via `ordered_ids` or move a specific `item_id` (`direction: "top" | "bottom" | "up" | "down"`, or `target_index`).
- **`queue_update`**: Edit `prompt`, `note`, `priority` (`"normal" | "high" | "check"`), `status` (`"ready" | "held"`), or move between session and `"global"` (`target_scope`).
- **`queue_remove`**: Remove an item, clear a queue (`clear_all: true`), or undo the last deletion (`undo: true`).
- **`queue_set_paused`**: Pause/resume automatic turn-by-turn dispatch or adjust `pauseOnError`, `requireFullyIdle`, and `consumeGlobalQueue`.
