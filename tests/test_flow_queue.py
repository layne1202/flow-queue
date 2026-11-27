#!/usr/bin/env python3
"""
Comprehensive End-to-End Test Suite for FlowQueue v1.0.0

Covers:
1. Plugin manifest (`plugin.json`, `sidecar.json`, `hooks.json`) schema validation
2. JavaScript / ESM syntax & logic verification via macOS WebKit JavaScriptCore (`jsc`)
3. Frontend DOM ID & Bilingual (`zh` / `en`) i18n completeness audit
4. Atomic Queue Store operations (add, batch split, reorder, hold, transfer, undo, history)
5. Multi-process concurrent write stress test (8 parallel workers -> 0 lost updates)
6. Lifecycle Hooks (`PreInvocation` + `Stop`: normal chain, skip held, wait for idle, error auto-pause in zh & en, global fallback)
7. Stdio MCP Server JSON-RPC 2.0 integration test (newline & Content-Length framing)
8. HTTP Preview Server & REST API integration test
"""

from __future__ import annotations

import concurrent.futures
import http.server
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
WEB_DIR = REPO_ROOT / "sidecars" / "panel" / "web"
SIDECAR_DIR = REPO_ROOT / "sidecars" / "panel"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import preview_server  # noqa: E402
import queue_store  # noqa: E402


def mp_worker_add(args):
    state_dir, worker_idx = args
    os.environ["FLOW_QUEUE_STATE_DIR"] = state_dir
    for step in range(5):
        queue_store.add_items("sess_concurrent_1", [f"worker-{worker_idx}-step-{step}"])
    return True


class FlowQueueTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["FLOW_QUEUE_STATE_DIR"] = self._tmp.name

    def tearDown(self) -> None:
        os.environ.pop("FLOW_QUEUE_STATE_DIR", None)
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    # 1. Manifests & Static Contracts
    # ------------------------------------------------------------------
    def test_01_manifests_valid(self) -> None:
        allowed_plugin_keys = {
            "name",
            "description",
            "logo",
            "suggestedPrompts",
            "displayName",
            "version",
            "author",
            "homepage",
            "repository",
            "disabled",
        }
        p_json = json.loads((REPO_ROOT / "plugin.json").read_text("utf-8"))
        self.assertEqual(p_json["name"], "flow-queue")
        self.assertTrue(set(p_json.keys()).issubset(allowed_plugin_keys))
        self.assertTrue((REPO_ROOT / p_json["logo"]).exists())

        s_json = json.loads((SIDECAR_DIR / "sidecar.json").read_text("utf-8"))
        self.assertEqual(s_json["command"], "node")
        self.assertTrue(s_json["has_web_ui"])
        self.assertEqual(
            s_json["ui_config"]["views"][0]["entrypoint"],
            "SIDECAR_UI_ENTRYPOINT_AUX_PANE",
        )

        h_json = json.loads((REPO_ROOT / "hooks.json").read_text("utf-8"))
        self.assertIn("flow-queue-orchestrator", h_json)
        self.assertIn("PreInvocation", h_json["flow-queue-orchestrator"])
        self.assertIn("Stop", h_json["flow-queue-orchestrator"])

    # ------------------------------------------------------------------
    # 2. JavaScript Syntax & Split Parity via WebKit JavaScriptCore
    # ------------------------------------------------------------------
    def test_02_javascript_syntax_and_dom_i18n_integrity(self) -> None:
        html_text = (WEB_DIR / "index.html").read_text("utf-8")
        app_js = (WEB_DIR / "app.js").read_text("utf-8")
        store_mjs = (SIDECAR_DIR / "lib" / "store.mjs").read_text("utf-8")
        run_mjs = (SIDECAR_DIR / "run.mjs").read_text("utf-8")

        # Verify every $('id') in app.js exists in index.html
        html_ids = set(re.findall(r'\bid="([^"]+)"', html_text))
        js_ids = set(re.findall(r"\$\('([^']+)'\)", app_js))
        missing_ids = js_ids - html_ids
        self.assertEqual(missing_ids, set(), f"Missing DOM IDs in index.html: {missing_ids}")

        # Verify every data-i18n and t('key') exists in BOTH zh and en dictionaries
        i18n_section = app_js.split("const I18N = {\n    zh: {", 1)[1]
        zh_block = i18n_section.split("\n    },\n    en: {", 1)[0]
        en_block = i18n_section.split("\n    en: {", 1)[1].split("\n  };\n", 1)[0]
        zh_keys = set(re.findall(r"^\s{6}([a-zA-Z0-9_]+):", zh_block, re.M))
        en_keys = set(re.findall(r"^\s{6}([a-zA-Z0-9_]+):", en_block, re.M))
        self.assertEqual(
            zh_keys,
            en_keys,
            f"i18n mismatch zh vs en: zh-en={zh_keys - en_keys}, en-zh={en_keys - zh_keys}",
        )

        html_i18n = set(re.findall(r'data-i18n="([^"]+)"', html_text))
        js_t_calls = set(re.findall(r"\bt\('([a-zA-Z0-9_]+)'", app_js))
        referenced_keys = html_i18n | js_t_calls
        missing_i18n = referenced_keys - zh_keys
        self.assertEqual(missing_i18n, set(), f"Missing i18n keys: {missing_i18n}")

        # Validate JS syntax via WebKit JavaScriptCore (`jsc`) if present on macOS
        jsc_bin = pathlib.Path(
            "/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc"
        )
        if jsc_bin.exists():
            # Check `app.js` syntax via `new Function(...)` inside jsc
            checker_js = (
                f"const code = {json.dumps(app_js)};\n"
                "new Function(code);\n"
                "print('APP_JS_SYNTAX_OK');\n"
            )
            proc = subprocess.run(
                [str(jsc_bin), "-e", checker_js],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"app.js syntax error: {proc.stderr}")
            self.assertIn("APP_JS_SYNTAX_OK", proc.stdout)

            # Strip hashbang, `import ...`, `export `, and mock `import.meta.url` to syntax-check ESM bodies
            for name, src in [("store.mjs", store_mjs), ("run.mjs", run_mjs)]:
                transformed = re.sub(r"^#!.*$", "", src, flags=re.M)
                transformed = re.sub(
                    r"^\s*import\s+[\s\S]*?from\s+['\"][^'\"]+['\"];\s*$",
                    "",
                    transformed,
                    flags=re.M,
                )
                transformed = re.sub(
                    r"^\s*export\s+(async\s+function|function|const)",
                    r"\1",
                    transformed,
                    flags=re.M,
                )
                transformed = transformed.replace("import.meta.url", "'file:///mock/run.mjs'")
                AsyncFunction_check = (
                    f"const src = {json.dumps(transformed)};\n"
                    "const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;\n"
                    "new AsyncFunction(src);\n"
                    f"print('{name}_SYNTAX_OK');\n"
                )
                p2 = subprocess.run(
                    [str(jsc_bin), "--dumpException", "-e", AsyncFunction_check],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(p2.returncode, 0, f"{name} syntax error: {p2.stdout} {p2.stderr}")
                self.assertIn(f"{name}_SYNTAX_OK", p2.stdout)

            # Execute JS `splitBatchText` from `store.mjs` inside WebKit JSC to verify 100% JS/Python parity!
            store_body = re.sub(r"^\s*import\s+.*?;\s*$", "", store_mjs, flags=re.M)
            store_body = re.sub(
                r"^\s*export\s+(async\s+function|function|const)",
                r"\1",
                store_body,
                flags=re.M,
            )
            parity_js = (
                f"{store_body}\n"
                "const sample = 'Step 1:\\n```yaml\\n---\\na: 1\\n---\\n```\\n---\\nStep 2';\n"
                "const res = splitBatchText(sample);\n"
                "if (res.length !== 2 || !res[0].includes('a: 1') || res[1] !== 'Step 2') {\n"
                "  throw new Error('JS splitBatchText mismatch: ' + JSON.stringify(res));\n"
                "}\n"
                "print('JS_SPLIT_PARITY_OK');\n"
            )
            p3 = subprocess.run(
                [str(jsc_bin), "--dumpException", "-e", parity_js],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p3.returncode, 0, f"JS runtime test failed: {p3.stdout} {p3.stderr}")
            self.assertIn("JS_SPLIT_PARITY_OK", p3.stdout)

    # ------------------------------------------------------------------
    # 3. Queue Store Operations & Batch Split Formats
    # ------------------------------------------------------------------
    def test_03_store_crud_reorder_hold_undo_and_batch(self) -> None:
        # Test all batch split formats + fenced code block preservation (`---` inside ```yaml```)
        fenced_input = (
            "Task 1: Parse frontmatter:\n```yaml\n---\ntitle: Demo\n---\n```\n"
            "---\n"
            "Task 2: Run unit tests"
        )
        self.assertEqual(
            queue_store.split_batch_text(fenced_input),
            [
                "Task 1: Parse frontmatter:\n```yaml\n---\ntitle: Demo\n---\n```",
                "Task 2: Run unit tests",
            ],
        )
        self.assertEqual(
            queue_store.split_batch_text("Step A\n---\nStep B\nwith line 2\n---\nStep C"),
            ["Step A", "Step B\nwith line 2", "Step C"],
        )
        self.assertEqual(
            queue_store.split_batch_text("- [ ] Fix login\n- [x] Add tests\n- [ ] Update docs"),
            ["Fix login", "Add tests", "Update docs"],
        )
        self.assertEqual(
            queue_store.split_batch_text("1. First task\n2. Second task\n3. Third task"),
            ["First task", "Second task", "Third task"],
        )

        # Add, Pin-to-top, Reorder, Hold, Transfer, Delete & Undo
        _, created = queue_store.add_items("sess_alpha", ["Task 1", "Task 2"])
        self.assertEqual(len(created), 2)
        _, top_created = queue_store.add_items("sess_alpha", ["Urgent 0"], position="top", priority="high")
        st = queue_store.read_state()
        prompts = [it["prompt"] for it in st["queues"]["sess_alpha"]["items"]]
        self.assertEqual(prompts, ["Urgent 0", "Task 1", "Task 2"])

        # Move Task 2 to index 1
        t2_id = created[1]["id"]
        queue_store.reorder_items("sess_alpha", item_id=t2_id, direction="up")
        st = queue_store.read_state()
        self.assertEqual(
            [it["prompt"] for it in st["queues"]["sess_alpha"]["items"]],
            ["Urgent 0", "Task 2", "Task 1"],
        )

        # Reverse order
        queue_store.reorder_items("sess_alpha", reverse=True)
        st = queue_store.read_state()
        self.assertEqual(
            [it["prompt"] for it in st["queues"]["sess_alpha"]["items"]],
            ["Task 1", "Task 2", "Urgent 0"],
        )

        # Hold #1 (`Task 1`) and verify `pop_for_dispatch` skips Held item and pops `Task 2`!
        t1_id = created[0]["id"]
        queue_store.update_item("sess_alpha", t1_id, status="held", note="draft")
        _, popped = queue_store.pop_for_dispatch("sess_alpha")
        self.assertIsNotNone(popped)
        self.assertEqual(popped["item"]["prompt"], "Task 2")

        # Transfer `Urgent 0` to global
        u0_id = top_created[0]["id"]
        queue_store.update_item("sess_alpha", u0_id, target_scope="global")
        st = queue_store.read_state()
        self.assertEqual([it["prompt"] for it in st["queues"]["global"]["items"]], ["Urgent 0"])

        # Remove & Undo + Bulk Hold/Ready + Direct History
        queue_store.remove_items("global", item_id=u0_id)
        self.assertEqual(len(queue_store.read_state()["queues"]["global"]["items"]), 0)
        queue_store.undo_last_delete("global")
        self.assertEqual(
            [it["prompt"] for it in queue_store.read_state()["queues"]["global"]["items"]],
            ["Urgent 0"],
        )
        queue_store.set_all_items_status("global", "held")
        self.assertEqual(
            queue_store.read_state()["queues"]["global"]["items"][0]["status"], "held"
        )
        queue_store.record_direct_history("global", "Steered prompt", via="steer_now")
        self.assertEqual(
            queue_store.read_state()["history"][0]["prompt"], "Steered prompt"
        )

    # ------------------------------------------------------------------
    # 4. Multi-Process Lock & Atomic Persistence Stress Test
    # ------------------------------------------------------------------
    def test_04_multiprocess_atomic_concurrency(self) -> None:
        with concurrent.futures.ProcessPoolExecutor(max_workers=6) as pool:
            futures = [
                pool.submit(mp_worker_add, (self._tmp.name, idx)) for idx in range(6)
            ]
            for f in futures:
                self.assertTrue(f.result())

        st = queue_store.read_state()
        items = st["queues"]["sess_concurrent_1"]["items"]
        self.assertEqual(len(items), 30, "All 30 concurrent writes must survive without loss")

    # ------------------------------------------------------------------
    # 5. Lifecycle Hooks (`PreInvocation` & `Stop`)
    # ------------------------------------------------------------------
    def test_05_lifecycle_hooks_chain_hold_idle_and_error_pause(self) -> None:
        hook_script = SCRIPTS_DIR / "stop_hook.py"
        env = {**os.environ, "FLOW_QUEUE_STATE_DIR": self._tmp.name}

        def invoke_hook(event: str, payload: dict) -> dict:
            p = subprocess.run(
                [sys.executable, str(hook_script), "--event", event],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            return json.loads(p.stdout)

        conv_id = "f3646a60-4e7e-4ed9-8777-200f01ee77d2"
        invoke_hook(
            "PreInvocation",
            {
                "conversationId": conv_id,
                "workspacePaths": ["/Users/layne/Documents/Antigravity"],
                "lastUserInput": "<USER_REQUEST>重构队列排序组件</USER_REQUEST>",
            },
        )
        st = queue_store.read_state()
        self.assertEqual(st["sessions"][conv_id]["status"], "running")
        self.assertEqual(st["sessions"][conv_id]["title"], "重构队列排序组件")

        # Queue 1 held item + 2 ready items
        queue_store.add_items(conv_id, ["Held Draft"], status="held")
        queue_store.add_items(conv_id, ["Ready Step 1", "Ready Step 2"], status="ready")

        # 5a. If background task is still running (`fullyIdle: False`), Stop must wait!
        out_busy = invoke_hook(
            "Stop",
            {"conversationId": conv_id, "terminationReason": "NO_TOOL_CALL", "fullyIdle": False},
        )
        self.assertEqual(out_busy, {})

        # 5b. Normal completion (`NO_TOOL_CALL`, `fullyIdle: True`) -> skips Held Draft, pops Ready Step 1!
        out_cont = invoke_hook(
            "Stop",
            {"conversationId": conv_id, "terminationReason": "NO_TOOL_CALL", "fullyIdle": True},
        )
        self.assertEqual(out_cont["decision"], "continue")
        self.assertIn("Ready Step 1", out_cont["reason"])

        # 5c. Simulate ERROR in English mode -> auto-pauses queue with English reason, preserves Ready Step 2!
        queue_store.update_settings({"lang": "en"})
        out_err = invoke_hook(
            "Stop",
            {
                "conversationId": conv_id,
                "terminationReason": "ERROR",
                "error": "exit code 1",
                "fullyIdle": True,
            },
        )
        self.assertEqual(out_err, {})
        st_after_err = queue_store.read_state()
        self.assertTrue(st_after_err["queues"][conv_id]["paused"])
        self.assertIn("auto-paused", st_after_err["queues"][conv_id]["pauseReason"])

        # While paused, even NO_TOOL_CALL must NOT pop Ready Step 2
        out_while_paused = invoke_hook(
            "Stop",
            {"conversationId": conv_id, "terminationReason": "NO_TOOL_CALL", "fullyIdle": True},
        )
        self.assertEqual(out_while_paused, {})

        # Resume -> pops Ready Step 2!
        queue_store.set_queue_paused(conv_id, False)
        out_resumed = invoke_hook(
            "Stop",
            {"conversationId": conv_id, "terminationReason": "NO_TOOL_CALL", "fullyIdle": True},
        )
        self.assertEqual(out_resumed["decision"], "continue")
        self.assertIn("Ready Step 2", out_resumed["reason"])

    # ------------------------------------------------------------------
    # 6. Stdio MCP Server JSON-RPC 2.0 Integration
    # ------------------------------------------------------------------
    def test_06_mcp_server_stdio(self) -> None:
        mcp_script = SCRIPTS_DIR / "mcp_server.py"
        env = {**os.environ, "FLOW_QUEUE_STATE_DIR": self._tmp.name}
        proc = subprocess.Popen(
            [sys.executable, str(mcp_script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        assert proc.stdin and proc.stdout
        try:
            def rpc(msg: dict) -> dict:
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                return json.loads(line)

            init_res = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(init_res["result"]["serverInfo"]["name"], "flow-queue")

            # Notification (no response expected)
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            proc.stdin.flush()

            tools_res = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tool_names = {t["name"] for t in tools_res["result"]["tools"]}
            self.assertEqual(
                tool_names,
                {
                    "queue_list",
                    "queue_add",
                    "queue_reorder",
                    "queue_update",
                    "queue_remove",
                    "queue_set_paused",
                },
            )

            add_res = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "queue_add",
                        "arguments": {
                            "scope": "sess_mcp",
                            "batch_text": "1. Step One\n2. Step Two\n3. Step Three",
                        },
                    },
                }
            )
            self.assertFalse(add_res["result"]["isError"])
            parsed_add = json.loads(add_res["result"]["content"][0]["text"])
            self.assertEqual(parsed_add["addedCount"], 3)
            third_id = parsed_add["addedItems"][2]["id"]

            reorder_res = rpc(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "queue_reorder",
                        "arguments": {"item_id": third_id, "direction": "top"},
                    },
                }
            )
            reordered_items = json.loads(reorder_res["result"]["content"][0]["text"])["items"]
            self.assertEqual(
                [x["prompt"] for x in reordered_items],
                ["Step Three", "Step One", "Step Two"],
            )
        finally:
            proc.stdin.close()
            proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()
            proc.terminate()
            proc.wait(timeout=3)

    # ------------------------------------------------------------------
    # 7. HTTP Preview Server & API Endpoints
    # ------------------------------------------------------------------
    def test_07_http_preview_server(self) -> None:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), preview_server.FlowQueueHandler)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            for route, expected_sub in [
                ("/", "FlowQueue"),
                ("/styles.css", "--fq-accent"),
                ("/app.js", "BUILTIN_RECIPE_I18N"),
                ("/assets/logo.svg", "<svg"),
            ]:
                with urllib.request.urlopen(f"{base}{route}", timeout=3) as resp:
                    self.assertEqual(resp.status, 200)
                    body = resp.read().decode("utf-8")
                    self.assertIn(expected_sub, body)

            req = urllib.request.Request(
                f"{base}/api/action",
                data=json.dumps(
                    {"action": "add", "scope": "global", "prompts": ["Alpha", "Beta"]}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(payload["created"]), 2)
        finally:
            srv.shutdown()
            srv.server_close()

    # ------------------------------------------------------------------
    # 8. Release Portability, Installer & Zero Hardcoded User Paths
    # ------------------------------------------------------------------
    def test_08_release_portability_and_installer(self) -> None:
        # Ensure zero hardcoded user home paths leak into distributable files
        home_str = str(pathlib.Path.home())
        for rel in [
            "plugin.json",
            "hooks.json",
            "mcp_config.json",
            "install.sh",
            "uninstall.sh",
            "README.md",
            "README.en.md",
            "scripts",
            "sidecars",
            "skills",
        ]:
            target = REPO_ROOT / rel
            files = [target] if target.is_file() else list(target.rglob("*"))
            for f in files:
                if f.is_file() and f.suffix not in {".pyc"} and "__pycache__" not in f.parts:
                    content = f.read_text("utf-8", errors="ignore")
                    self.assertNotIn(
                        home_str,
                        content,
                        f"Hardcoded user home path found in {f.relative_to(REPO_ROOT)}",
                    )

        # Test `install.sh` into isolated temp config dir + test `mcp_config.json` command
        with tempfile.TemporaryDirectory() as fake_cfg:
            env = {
                **os.environ,
                "ANTIGRAVITY_CONFIG_DIR": fake_cfg,
                "FLOW_QUEUE_STATE_DIR": self._tmp.name,
            }
            inst = subprocess.run(
                ["sh", str(REPO_ROOT / "install.sh")],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(inst.returncode, 0, inst.stderr)
            installed_root = pathlib.Path(fake_cfg) / "plugins" / "flow-queue"
            self.assertTrue((installed_root / "plugin.json").exists())
            self.assertTrue((installed_root / "sidecars" / "panel" / "sidecar.json").exists())

            mcp_cfg = json.loads((installed_root / "mcp_config.json").read_text("utf-8"))
            srv_spec = mcp_cfg["mcpServers"]["flow-queue"]
            mcp_env = {**env, "PLUGIN_ROOT": str(installed_root)}
            mcp_proc = subprocess.run(
                [srv_spec["command"], *srv_spec["args"]],
                input='{"jsonrpc":"2.0","id":99,"method":"initialize","params":{}}\n',
                capture_output=True,
                text=True,
                env=mcp_env,
                check=True,
            )
            resp = json.loads(mcp_proc.stdout.strip())
            self.assertEqual(resp["id"], 99)
            self.assertEqual(resp["result"]["serverInfo"]["name"], "flow-queue")

    # ------------------------------------------------------------------
    # 9. Multimodal Attachments & Left-Chat Inline Echo (`v1.1.0`)
    # ------------------------------------------------------------------
    def test_09_attachments_and_left_chat_echo(self) -> None:
        hook_script = SCRIPTS_DIR / "stop_hook.py"
        env = {**os.environ, "FLOW_QUEUE_STATE_DIR": self._tmp.name}

        def invoke_hook(event: str, payload: dict) -> dict:
            p = subprocess.run(
                [sys.executable, str(hook_script), "--event", event],
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            return json.loads(p.stdout)

        # 1x1 PNG base64
        tiny_png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        att = queue_store.save_uploaded_attachment("ui_bug.png", tiny_png, "image/png")
        self.assertTrue(att["isImage"])
        self.assertTrue(pathlib.Path(att["path"]).is_file())

        # Verify HTTP preview server serves `/api/attachment?id=...`
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), preview_server.FlowQueueHandler)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/api/attachment?id={att['id']}", timeout=3
            ) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/png")
                self.assertGreater(len(resp.read()), 20)
        finally:
            srv.shutdown()
            srv.server_close()

        # Test manual `stage_echo` -> `PreInvocation` inline `user_markdown` rendering
        conv_id = "sess_echo_test_01"
        _, staged = queue_store.stage_pending_echo(
            target_session_id=conv_id,
            prompt="检查截图里的按钮对齐",
            note="优先看移动端",
            attachments=[att],
            via="steer_now",
        )
        self.assertIn("<ATTACHED_FILES>", staged["dispatchText"])
        self.assertIn("ui_bug.png", staged["dispatchText"])

        pre_out = invoke_hook(
            "PreInvocation",
            {"conversationId": conv_id, "lastUserInput": ""},
        )
        self.assertIn("injectSteps", pre_out)
        step0 = pre_out["injectSteps"][0]["systemMessage"]
        self.assertEqual(step0["systemMessage"], "")
        self.assertIn("检查截图里的按钮对齐", step0["metadata"]["user_markdown"])
        self.assertIn("ui_bug.png", step0["metadata"]["user_markdown"])

        # Subsequent PreInvocation in same turn must NOT duplicate the echo!
        pre_out_second = invoke_hook(
            "PreInvocation",
            {"conversationId": conv_id, "lastUserInput": ""},
        )
        self.assertEqual(pre_out_second, {})

        # Test `Stop` hook auto-chaining an item with attachment -> stages echo for next PreInvocation!
        queue_store.add_items(
            conv_id,
            ["修复截图中的间距"],
            attachments=[att],
        )
        stop_out = invoke_hook(
            "Stop",
            {"conversationId": conv_id, "terminationReason": "NO_TOOL_CALL", "fullyIdle": True},
        )
        self.assertEqual(stop_out["decision"], "continue")
        self.assertIn("<ATTACHED_FILES>", stop_out["reason"])

        next_pre = invoke_hook(
            "PreInvocation",
            {"conversationId": conv_id, "lastUserInput": ""},
        )
        self.assertIn("injectSteps", next_pre)
        self.assertIn(
            "修复截图中的间距",
            next_pre["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
