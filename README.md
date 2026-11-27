<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="FlowQueue Logo" />

# FlowQueue · 灵流队列

**为 Google Antigravity 打造的 Codex & Claude IDE 风格可视化任务队列插件**

60fps 整卡丝滑拖拽换序 · `⌘V` 贴图与文件附件 · 左侧主对话内嵌回显 · 单条暂挂（Hold）· 批量拆条 · 异常自动熔断 · 中英双语实时切换

[**简体中文**](./README.md) · [**English**](./README.en.md) · [**更新日志 (CHANGELOG)**](./CHANGELOG.md) · [**MIT License**](./LICENSE)

</div>

---

## 为什么需要 FlowQueue？

Antigravity 原生聊天框排队仅支持固定 **FIFO（先进先出）**，无法自由拖拽调序、无法将某条想法先暂挂（Hold）保留位置、也无法把一整段多步计划一键拆成独立排队卡片。

**FlowQueue（灵流队列）** 融合了 **OpenAI Codex**（`Queue` vs `Steer` 分离、拖拽重排、单条 Hold 呼声特性）与 **Claude Code**（空框按 `↑` 撤回末条编辑、报错/中断自动停机保护）的交互精华，基于 Antigravity 官方 **Auxiliary Pane UI Extension (`sidecar_sdk`) + Lifecycle Hooks (`Stop` / `PreInvocation`) + MCP Server** 原生构建，**零侵入、零外部依赖、开箱即用**。

---

## 核心特性

| 维度 | 功能亮点 |
| :--- | :--- |
| **丝滑调序** | **60fps 整卡指针拖拽排序**（按住卡片非按钮区域即可上下拖拽、精准落点指示 + 边缘自动滚屏）、一键 **`⤒ 置顶`**、`↑ / ↓` 微调、`⇅ 倒序`，以及卡片键盘快捷键（`Alt + ↑/↓/Home`）。 |
| **多模态附图附件** | 支持输入框直接 **`⌘ + V` 粘贴剪贴板截图**、从访达拖拽图片/PDF/代码文件入框或 `📎` 多选上传；卡片展示实时缩略图与灯箱放大预览，投喂时自动挂载至会话目录供 Agent 多模态读取。 |
| **主对话内嵌回显** | 接入 `PreInvocation` 的 `metadata.user_markdown` 通道：无论是手动投喂/直发还是回合结束自动续接，均在左侧主对话流内嵌显示你的完整指令与附件链接（且模型侧零重复 Token 消耗）。 |
| **Queue vs Steer** | `Enter` 追加队尾 · `⌥ + Enter` 直接置顶 `#1` · `⌘ + Enter` **立即插队直发（Steer）** · 空框按 **`↑`** 一键连同附件撤回末条重新编辑。 |
| **单条暂挂 (Hold)** | 支持将任意卡片设为 **`⏸ 暂挂`**（虚线草稿态）：保留在队列原位，但自动续接时智能跳过，就绪后再点 `▶ 就绪`。 |
| **智能批量拆条** | 切换至 **`📑 批量拆条`** 模式，粘贴 `1. 2. 3.`、`- [ ]` 清单、空行段落或 `---` 分隔块（自动保护 ```` ``` ```` 代码块不被误切），实时预览并一键入队。 |
| **安全护栏熔断** | `Stop` 钩子自动检测会话结束原因：若上一轮出现 `ERROR`、`USER_CANCELED` 或后台子任务未空闲（`fullyIdle=false`），**自动暂停连发并提示原因**，绝不盲目污染错误上下文。 |
| **会话隔离 + 全局池** | 自动绑定当前活跃会话队列，同时提供 **🌐 全局共享池**（跨会话迁移任务）与 **🕒 投喂历史**（一键重排入队 / 在全新独立会话启动 `🚀`）。 |
| **AI 原生协同 (MCP)** | 内置零依赖 MCP Server（`queue_list` / `queue_add` / `queue_reorder` / `queue_update` / `queue_remove` / `queue_set_paused`），可直接在聊天框让 Agent 帮你拆解并重排队列。 |
| **中英双语 & 自适应外观** | 顶栏一键 **`中 / EN`** 零延迟切换（含内置快捷模板双语自适应），自动适配 Antigravity 深浅色与 Obsidian Prism 主题变量。 |

---

## 快捷键一览

### 底部编排输入框
| 快捷键 | 行为 |
| :--- | :--- |
| `Enter` | 加入当前队列末尾（批量拆条模式下支持正常换行） |
| `Shift + Enter` | 输入框内换行 |
| `Option(Alt) + Enter` | **置顶入队 (`#1`)**：直接插入到队列最优先位置 |
| `Cmd(Ctrl) + Enter` | 单条模式下 **立即直发 (Steer)**；批量模式下 **一键拆分入队** |
| `↑`（输入框为空时） | **Claude Code 同款撤回**：将队列最后一条任务拉回输入框编辑 |

### 队列卡片聚焦时（Tab 选中卡片）
| 快捷键 | 行为 |
| :--- | :--- |
| `Alt + ↑` / `Alt + ↓` | 上移 / 下移当前卡片 |
| `Alt + Home` | 将当前卡片一键置顶至 `#1` |
| `Space` | 切换该卡片 `⏸ 暂挂` / `▶ 就绪` 状态 |
| `Enter` 或 `E` | 打开行内编辑器（编辑中按 `Enter` / `⌘Enter` 保存，`Esc` 取消） |
| `Delete` / `Backspace` | 删除卡片（底部弹出**一键撤销 Undo** 提示条） |

---

## 快速安装与卸载

### 1. 一键安装（macOS / Linux）
```bash
git clone https://github.com/layne1202/flow-queue.git
cd flow-queue
sh ./install.sh
```
安装完成后**重启 Antigravity**（或重新加载窗口），即可：
1. 在右侧辅助面板（Auxiliary Pane）打开 **FlowQueue · 灵流队列**；
2. 或在对话中输入 `/flow-queue` 唤起一键面板胶囊。

### 2. 独立浏览器本地预览调试（无需重启宿主）
```bash
python3 ./scripts/preview_server.py --port 4399
# 浏览器打开 http://127.0.0.1:4399 即可体验完整队列面板
```

### 3. 运行自动化测试与打包发布归档
```bash
# 运行完整测试套件（含多进程并发锁、Hook 状态机、MCP 协议、WebKit JS 语法与双语校验）
python3 ./tests/test_flow_queue.py

# 构建可发布 Release 压缩包（输出至 release/ 目录）
python3 ./scripts/build_release.py
```

### 4. 卸载
```bash
sh ./uninstall.sh              # 卸载插件但保留历史队列数据
sh ./uninstall.sh --purge-data # 卸载插件并彻底清理队列数据
```

---

## 架构说明

```text
flow-queue/
├── plugin.json                  # Antigravity 官方插件清单
├── hooks.json                   # PreInvocation 会话状态追踪 + Stop 自动续接/异常熔断钩子
├── mcp_config.json              # 零依赖本地 Stdio MCP 服务配置
├── assets/logo.svg              # 高对比度矢量图标
├── scripts/
│   ├── queue_store.py           # 跨进程 POSIX 原子锁 (state.lock) + 原子落盘存储引擎
│   ├── stop_hook.py             # 生命周期钩子处理器（<15ms 极速响应）
│   ├── mcp_server.py            # JSON-RPC 2.0 MCP 工具服务
│   ├── queue_cli.py             # 命令行与脚本编排入口
│   ├── preview_server.py        # 独立本地 HTTP 预览服务
│   └── build_release.py         # Release 打包与 SHA-256 校验生成器
├── sidecars/panel/
│   ├── sidecar.json             # 右侧辅助面板 (AUX_PANE) UI Extension 声明
│   ├── run.mjs                  # 基于官方 sidecar_sdk 的服务端入口（含独立 HTTP 回退）
│   ├── lib/store.mjs            # 与 Python 100% 协议互通的零依赖 Node.js 原子存储层
│   └── web/                     # 原生零构建前端（index.html + styles.css + app.js）
├── skills/flow-queue/SKILL.md   # /flow-queue 技能与面板唤起指引
└── tests/test_flow_queue.py     # 端到端自动化测试套件
```
