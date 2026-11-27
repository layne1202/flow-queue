<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="FlowQueue Logo" />

# FlowQueue

**A Codex & Claude IDE-Inspired Visual Prompt Queue Plugin for Google Antigravity**

60fps Whole-Card Drag-and-Drop · `⌘V` Image Paste & File Attachments · Inline Main-Chat Echo · Per-Item Hold · Fence-Safe Batch Split · Live Bilingual UI (EN / 中文)

[**简体中文**](./README.md) · [**English**](./README.en.md) · [**Changelog**](./CHANGELOG.md) · [**MIT License**](./LICENSE)

</div>

---

## Overview

Antigravity's built-in composer queue is strictly **FIFO** — you cannot drag queued prompts to reorder priority, stage draft steps on **Hold**, or split a multi-step checklist into individual reorderable tasks.

**FlowQueue** brings the best workflow ergonomics from **OpenAI Codex** (`Queue` vs `Steer`, drag reordering, per-item Hold) and **Claude Code** (`↑` recall on empty input, automatic pause on error/cancel) natively to Antigravity using only documented, official APIs: **Auxiliary Pane UI Extensions (`sidecar_sdk`) + Lifecycle Hooks (`Stop` / `PreInvocation`) + Stdio MCP Server** — with **zero external dependencies**.

---

## Key Highlights

- **Silky-Smooth 60fps Whole-Card Reordering**: Drag anywhere on a card to reorder (zero conflict with buttons or inline editing), plus 1-click **`⤒ Top`**, `↑ / ↓`, `⇅ Reverse`, and keyboard card shortcuts (`Alt + ↑/↓/Home`).
- **Multimodal Image & File Attachments**: Paste screenshots straight from clipboard (`⌘ + V`), drag-and-drop files from Finder, or pick files via `📎 Attach` (up to 20 MB/file), with live image thumbnails, lightbox zoom, and automatic multimodal `read_file` handoff.
- **Inline Main-Chat Command Echo**: Uses Antigravity's `PreInvocation` `metadata.user_markdown` channel so prompts and attachment links dispatched from FlowQueue render visibly inline in the left conversation stream (with zero duplicate model tokens).
- **Queue vs. Immediate Steer**:
  - `Enter`: Append to queue
  - `⌥ + Enter` (`Alt + Enter`): Pin straight to `#1` priority slot
  - `⌘ + Enter` (`Ctrl + Enter`): **Steer immediately** into the target session (zero-loss dispatch: pops only after host accepts)
  - `↑` on empty input: **Recall last queued item** back into the composer for quick tweaks
- **Per-Item Hold (`⏸`) & Bulk Hold/Ready**: Stage rough ideas in place without auto-running them; `Stop` hook cleanly skips `Held` items and runs the next `Ready` item.
- **Fence-Aware Batch Split (`📑`)**: Paste numbered lists (`1. 2.`), Markdown task lists (`- [ ]`), paragraphs, or `---` blocks (preserving ```` ``` ```` code fences intact) with live split preview.
- **Smart Safety Guardrails**: Automatically pauses queue execution with a clear diagnostic banner if a turn ends with `ERROR`, `USER_CANCELED`, or `MAX_INVOCATIONS`, or waits while background tasks (`fullyIdle === false`) finish.
- **Session Isolation + Global Pool + History**: Auto-binds to `window.sidecar.conversationId`, includes a cross-session **Global Pool**, **Dispatch History** (1-click re-queue or launch in a **New Conversation `🚀`**), and **Undo Toast** on delete/clear.
- **Agent-Aware MCP Tools**: Bundles a zero-dependency stdio MCP server (`queue_list`, `queue_add`, `queue_reorder`, `queue_update`, `queue_remove`, `queue_set_paused`) so Antigravity itself can populate and reorganize your queue on request.

---

## Installation

```bash
git clone https://github.com/layne1202/flow-queue.git
cd flow-queue
sh ./install.sh
```

Restart Antigravity after installing, then open **FlowQueue** from the right-hand Auxiliary Side Pane (or run `/flow-queue` in chat).

### Standalone Browser Preview & Tests

```bash
# Preview the UI locally in any browser
python3 ./scripts/preview_server.py --port 4399

# Run full automated test suite
python3 ./tests/test_flow_queue.py

# Build distributable .zip & .tar.gz release bundles
python3 ./scripts/build_release.py
```
