#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交接批量转移接口桩（仅标准库，供联调与幂等用例使用）。

实现 SOP 6.1-6.6 涉及的交接转移端点的最小契约：
  GET  /healthz
  POST /api/v1/handover/{handover_id}/transfer
  GET  /api/v1/handover/{handover_id}/transfers

契约要点：
  - 必须携带 Idempotency-Key 头；缺失返回 400 IDEMPOTENCY_KEY_REQUIRED；
  - 同一 key 重复提交返回首次结果并置 replayed=true；
  - 同一 key 携带不同请求体返回 409 IDEMPOTENCY_KEY_REUSED；
  - 未知 category 返回 422 UNKNOWN_CATEGORY；
  - 单批条数超过该类别 batch_limit 返回 413 BATCH_TOO_LARGE。

真实接口的字段与错误码见 spec/handover-api.openapi.yaml。
"""
from __future__ import annotations

import argparse
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CATEGORIES = {
    'member_enterprise': 200,
    'lead': 100,
    'opportunity': 100,
    'sop_todo': 500,
    'quote': 50,
    'approval': 50,
    'event': 1,
    'event_registration': 1000,
    'knowledge_doc': 200,
}

TRANSFER_PATH = re.compile(r'^/api/v1/handover/([A-Za-z0-9_-]+)/transfers?$')


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.by_key = {}
        self.by_handover = {}
        self.seq = 0

    def transfer(self, handover_id, key, payload):
        with self.lock:
            if key in self.by_key:
                record = self.by_key[key]
                if record['payload'] != payload:
                    return 409, {'code': 'IDEMPOTENCY_KEY_REUSED', 'message': 'same key with different payload'}
                body = dict(record['response'])
                body['replayed'] = True
                return 200, body
            self.seq += 1
            items = [{'item_id': item, 'status': 'transferred'} for item in payload['ids']]
            response = {
                'transfer_id': 'tr-%06d' % self.seq,
                'handover_id': handover_id,
                'category': payload['category'],
                'to_user_id': payload['to_user_id'],
                'accepted': len(items),
                'skipped': 0,
                'replayed': False,
                'items': items,
            }
            self.by_key[key] = {'payload': payload, 'response': dict(response)}
            self.by_handover.setdefault(handover_id, []).append(response)
            return 200, response

    def list_for(self, handover_id):
        with self.lock:
            return list(self.by_handover.get(handover_id, []))


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, fmt, *args):
            pass

        def _send(self, status, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _body(self):
            length = int(self.headers.get('Content-Length') or 0)
            if length <= 0:
                return None
            try:
                return json.loads(self.rfile.read(length).decode('utf-8'))
            except ValueError:
                return None

        def do_GET(self):
            if self.path == '/healthz':
                self._send(200, {'status': 'ok'})
                return
            match = TRANSFER_PATH.match(self.path)
            if match:
                self._send(200, {'items': store.list_for(match.group(1))})
                return
            self._send(404, {'code': 'NOT_FOUND'})

        def do_POST(self):
            match = TRANSFER_PATH.match(self.path)
            if not match:
                self._send(404, {'code': 'NOT_FOUND'})
                return
            handover_id = match.group(1)
            key = self.headers.get('Idempotency-Key')
            if not key:
                self._send(400, {'code': 'IDEMPOTENCY_KEY_REQUIRED'})
                return
            payload = self._body()
            if not isinstance(payload, dict):
                self._send(400, {'code': 'INVALID_BODY'})
                return
            category = payload.get('category')
            if category not in CATEGORIES:
                self._send(422, {'code': 'UNKNOWN_CATEGORY', 'category': category})
                return
            ids = payload.get('ids')
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
                self._send(400, {'code': 'INVALID_IDS'})
                return
            if len(ids) > CATEGORIES[category]:
                self._send(413, {'code': 'BATCH_TOO_LARGE', 'limit': CATEGORIES[category]})
                return
            if not isinstance(payload.get('to_user_id'), str) or not payload['to_user_id']:
                self._send(400, {'code': 'INVALID_TO_USER'})
                return
            normalized = {'category': category, 'to_user_id': payload['to_user_id'], 'ids': list(ids)}
            status, body = store.transfer(handover_id, key, normalized)
            self._send(status, body)

    return Handler


def make_server(host: str = '127.0.0.1', port: int = 0) -> ThreadingHTTPServer:
    store = Store()
    server = ThreadingHTTPServer((host, port), make_handler(store))
    server.store = store
    return server


def main() -> int:
    parser = argparse.ArgumentParser(description='交接批量转移接口桩')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    args = parser.parse_args()
    server = make_server(args.host, args.port)
    print('stub listening on %s:%d' % (args.host, server.server_address[1]), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
