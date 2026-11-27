# Changelog / 更新日志

All notable changes to **FlowQueue · 灵流队列** are documented in this file.

## [1.1.0] - 2026-11-27

### Added / 新增与升级
- **左侧主对话内嵌回显 (`PreInvocation` `metadata.user_markdown`)**：修复通过侧边栏投喂或 `Stop` 钩子自动续接时主对话流隐藏 `<SYSTEM_MESSAGE>` 导致看不到用户指令的问题，现支持在左侧主对话内嵌显示完整指令、备注与附件链接（且零重复消耗模型上下文 Token）。
- **全场景图片与文件附件支持**：
  - 支持输入框直接 **`⌘+V` / `Ctrl+V` 粘贴剪贴板截图**、**从访达拖拽文件入框** 以及 **`📎 附图/文件` 选择器**。
  - 队列卡片、行内编辑器、撤回功能与历史记录完整保留图片缩略图预览（支持点击放大灯箱预览）及附件标签；投喂时自动挂载至当前会话目录并引导 Agent 调用多模态 `read_file` 查看。
- **整卡任意位置拖拽**：无需对准左上角小图标，按住卡片非按钮区域即可丝滑上下拖拽调序。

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
