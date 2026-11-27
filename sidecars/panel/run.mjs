#!/usr/bin/env node
/**
 * FlowQueue Sidecar Entrypoint (`run.mjs` — v1.1.0)
 *
 * Serves the Auxiliary Pane Web UI, Queue Action RPCs, and Attachment Thumbnails.
 */

import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  executeQueueAction,
  readStateWithSessions,
  resolveAttachmentById,
} from './lib/store.mjs';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const pluginRoot = path.resolve(__dirname, '..', '..');
const webDir = path.join(__dirname, 'web');

process.on('uncaughtException', (err) => {
  console.error('[flow-queue sidecar] Uncaught exception:', err);
});

process.on('unhandledRejection', (reason) => {
  console.error('[flow-queue sidecar] Unhandled rejection:', reason);
});

let SidecarAppClass = null;
let SidecarResponseClass = null;

try {
  const sdk = await import('sidecar_sdk');
  SidecarAppClass = sdk.SidecarApp;
  SidecarResponseClass = sdk.Response;
} catch {
  // Standalone mode outside Antigravity host
}

function readWebAsset(filename) {
  return fs.readFileSync(path.join(webDir, filename), 'utf-8');
}

function getInitialActiveSessionId(state) {
  if (process.env.ANTIGRAVITY_CONVERSATION_ID?.trim()) {
    return process.env.ANTIGRAVITY_CONVERSATION_ID.trim();
  }
  const list = Object.values(state.sessions || {});
  if (list.length === 0) return null;
  list.sort((a, b) => String(b.updatedAt || '').localeCompare(String(a.updatedAt || '')));
  return list[0].id;
}

if (SidecarAppClass && SidecarResponseClass) {
  const app = new SidecarAppClass();

  const withErrorHandling = (handler) => async (data) => {
    try {
      return await handler(data || {});
    } catch (err) {
      const status = err.statusCode || 500;
      console.error(`[flow-queue] API error (${status}):`, err.message);
      return new SidecarResponseClass(
        JSON.stringify({ error: err.message || 'Internal error', statusCode: status }),
        {
          contentType: 'application/json; charset=utf-8',
          status,
        }
      );
    }
  };

  const serveHtml = () =>
    new SidecarResponseClass(readWebAsset('index.html'), {
      contentType: 'text/html; charset=utf-8',
      headers: { 'Cache-Control': 'no-store' },
    });

  app.page('/', serveHtml);
  app.page('/index.html', serveHtml);
  app.page('/app.js', () =>
    new SidecarResponseClass(readWebAsset('app.js'), {
      contentType: 'application/javascript; charset=utf-8',
      headers: { 'Cache-Control': 'no-store' },
    })
  );

  app.api(
    '/styles.css',
    () =>
      new SidecarResponseClass(readWebAsset('styles.css'), {
        contentType: 'text/css; charset=utf-8',
        headers: { 'Cache-Control': 'no-store' },
      }),
    'GET'
  );

  app.api(
    '/assets/logo.svg',
    () =>
      new SidecarResponseClass(
        fs.readFileSync(path.join(pluginRoot, 'assets', 'logo.svg'), 'utf-8'),
        { contentType: 'image/svg+xml' }
      ),
    'GET'
  );

  app.api(
    '/api/attachment',
    withErrorHandling((data) => {
      const found = resolveAttachmentById(data.id);
      if (!found) {
        const err = new Error('Attachment not found');
        err.statusCode = 404;
        throw err;
      }
      const headers = {
        'Cache-Control': 'private, max-age=3600',
        'X-Content-Type-Options': 'nosniff',
      };
      if (found.ext === '.svg') {
        headers['Content-Security-Policy'] = "default-src 'none'; sandbox";
      }
      return new SidecarResponseClass(fs.readFileSync(found.filePath), {
        contentType: found.mimeType,
        status: 200,
        headers,
      });
    }),
    'GET'
  );

  app.api(
    '/api/health',
    () => ({
      status: 'ok',
      version: '1.1.0',
      mode: 'sidecar_sdk',
      uptime: process.uptime(),
      timestamp: new Date().toISOString(),
    }),
    'GET'
  );

  app.api(
    '/api/state',
    withErrorHandling(() => {
      const state = readStateWithSessions();
      return {
        state,
        activeSessionId: getInitialActiveSessionId(state),
        serverTime: new Date().toISOString(),
      };
    }),
    'GET'
  );

  app.api(
    '/api/action',
    withErrorHandling(async (data) => executeQueueAction(data)),
    'POST'
  );

  await app.run();
} else {
  const port = Number(process.env.PORT || process.env.ANTIGRAVITY_SIDECAR_WEB_PORT || 4399);
  const server = http.createServer(async (req, res) => {
    try {
      const url = new URL(req.url || '/', `http://${req.headers.host || '127.0.0.1'}`);
      const p = url.pathname;

      if (req.method === 'GET' && (p === '/' || p === '/index.html')) {
        res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
        res.end(readWebAsset('index.html'));
        return;
      }
      if (req.method === 'GET' && p === '/preload.js') {
        res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8' });
        res.end('/* standalone mode */\n');
        return;
      }
      if (req.method === 'GET' && p === '/app.js') {
        res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8', 'Cache-Control': 'no-store' });
        res.end(readWebAsset('app.js'));
        return;
      }
      if (req.method === 'GET' && p === '/styles.css') {
        res.writeHead(200, { 'Content-Type': 'text/css; charset=utf-8', 'Cache-Control': 'no-store' });
        res.end(readWebAsset('styles.css'));
        return;
      }
      if (req.method === 'GET' && p === '/assets/logo.svg') {
        res.writeHead(200, { 'Content-Type': 'image/svg+xml' });
        res.end(fs.readFileSync(path.join(pluginRoot, 'assets', 'logo.svg'), 'utf-8'));
        return;
      }
      if (req.method === 'GET' && p === '/api/attachment') {
        const found = resolveAttachmentById(url.searchParams.get('id'));
        if (!found) {
          res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
          res.end(JSON.stringify({ error: 'Attachment not found' }));
          return;
        }
        const headers = {
          'Content-Type': found.mimeType,
          'X-Content-Type-Options': 'nosniff',
        };
        if (found.ext === '.svg') {
          headers['Content-Security-Policy'] = "default-src 'none'; sandbox";
        }
        res.writeHead(200, headers);
        res.end(fs.readFileSync(found.filePath));
        return;
      }
      if (req.method === 'GET' && p === '/api/health') {
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ status: 'ok', version: '1.1.0', mode: 'standalone_http', port }));
        return;
      }
      if (req.method === 'GET' && p === '/api/state') {
        const state = readStateWithSessions();
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(
          JSON.stringify({
            state,
            activeSessionId: getInitialActiveSessionId(state),
            serverTime: new Date().toISOString(),
          })
        );
        return;
      }
      if (req.method === 'POST' && p === '/api/action') {
        const chunks = [];
        for await (const ch of req) chunks.push(ch);
        const body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf-8')) : {};
        const out = await executeQueueAction(body);
        res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify(out));
        return;
      }

      res.writeHead(404, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: 'Not Found' }));
    } catch (err) {
      const status = err.statusCode || 500;
      res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ error: err.message || 'Server error', statusCode: status }));
    }
  });

  server.listen(port, '127.0.0.1', () => {
    console.log(`[flow-queue] Standalone server listening on http://127.0.0.1:${server.address().port}`);
  });
}
