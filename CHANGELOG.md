# Changelog / 更新日志

All notable changes to **FlowQueue · 灵流队列** are documented in this file.

## [1.0.0] - 2026-11-27

### Added / 新增特性
- **Auxiliary Side Pane UI (`sidecar://flow-queue/panel/`)**:
  - 60fps pointer-event spring drag-and-drop reordering with live insertion indicator and viewport edge auto-scrolling.
  - One-click Pin-to-Top (`⤒`), Up/Down step buttons, Reverse order (`⇅`), and full keyboard navigation (`Alt+↑`/`↓`/`Home`, `Space` Hold, `Enter` Edit, `Delete` Remove).
  - Per-item **Hold / Ready (`⏸ / ▶`)** draft staging alongside global Auto-Run pause/resume toggle.
  - Click/double-click inline editing (`✎`) and **Claude Code-style `↑` recall** on empty composer input.
  - **Code-fence-aware Smart Batch Split (`📑`)** supporting `---` blocks, `- [ ]` checklists, numbered lists, and blank-line paragraphs with live split preview.
  - **Zero-loss Immediate Steer (`⚡` / `⌘+Enter`)** and **New Session Launch (`🚀`)** via `window.sidecar.agent.sendMessage` and `agentapi`.
  - Session-isolated queues + shared **Global Pool** + **Dispatch History** with 1-click re-queue + **Trash Undo** toast + Markdown checklist export (`📋`).
  - Instant **Chinese / English (`中 / EN`)** live switching and **Auto / Dark / Light** adaptive glass theme.
- **Lifecycle Hooks (`hooks.json`)**:
  - `PreInvocation` live session status & title tracking (without touching internal system logs).
  - `Stop` hook automatic `#1 ready` continuation (`NO_TOOL_CALL` + `fullyIdle`), skipping `held` items, with **automatic error/cancellation pause protection** (`ERROR`, `USER_CANCELED`, `MAX_INVOCATIONS`, `MAX_TOKEN_BUDGET_EXCEEDED`).
- **Stdio MCP Server (`mcp_config.json`) & `/flow-queue` Skill**:
  - Zero-dependency JSON-RPC 2.0 server exposing `queue_list`, `queue_add`, `queue_reorder`, `queue_update`, `queue_remove`, and `queue_set_paused`.
