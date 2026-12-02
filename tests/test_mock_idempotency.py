#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import http.client
import json
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mocks'))

from handover_api_stub import make_server  # noqa: E402


class IdempotencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server(port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, body=None, key=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        headers = {'Content-Type': 'application/json'}
        if key:
            headers['Idempotency-Key'] = key
        payload = json.dumps(body).encode('utf-8') if body is not None else None
        conn.request(method, path, body=payload, headers=headers)
        res = conn.getresponse()
        data = json.loads(res.read().decode('utf-8'))
        conn.close()
        return res.status, data

    def test_healthz(self):
        status, data = self.request('GET', '/healthz')
        self.assertEqual(status, 200)
        self.assertEqual(data['status'], 'ok')

    def test_first_and_replayed_transfer(self):
        body = {'category': 'member_enterprise', 'to_user_id': 'U-1024', 'ids': ['E-1', 'E-2', 'E-3']}
        key = 'HD-2026-0001:member_enterprise:U-1024:1'
        status, first = self.request('POST', '/api/v1/handover/HD-2026-0001/transfer', body, key)
        self.assertEqual(status, 200)
        self.assertFalse(first['replayed'])
        self.assertEqual(first['accepted'], 3)
        status, second = self.request('POST', '/api/v1/handover/HD-2026-0001/transfer', body, key)
        self.assertEqual(status, 200)
        self.assertTrue(second['replayed'])
        self.assertEqual(second['transfer_id'], first['transfer_id'])

    def test_missing_key_rejected(self):
        body = {'category': 'sop_todo', 'to_user_id': 'U-1024', 'ids': ['T-1']}
        status, data = self.request('POST', '/api/v1/handover/HD-2026-0002/transfer', body)
        self.assertEqual(status, 400)
        self.assertEqual(data['code'], 'IDEMPOTENCY_KEY_REQUIRED')

    def test_reused_key_with_different_payload_rejected(self):
        key = 'HD-2026-0003:quote:U-1024:1'
        first = {'category': 'quote', 'to_user_id': 'U-1024', 'ids': ['Q-1']}
        second = {'category': 'quote', 'to_user_id': 'U-2048', 'ids': ['Q-1']}
        self.assertEqual(self.request('POST', '/api/v1/handover/HD-2026-0003/transfer', first, key)[0], 200)
        status, data = self.request('POST', '/api/v1/handover/HD-2026-0003/transfer', second, key)
        self.assertEqual(status, 409)
        self.assertEqual(data['code'], 'IDEMPOTENCY_KEY_REUSED')

    def test_unknown_category_rejected(self):
        body = {'category': 'office_supplies', 'to_user_id': 'U-1024', 'ids': ['X-1']}
        status, data = self.request('POST', '/api/v1/handover/HD-2026-0004/transfer', body, 'k-1')
        self.assertEqual(status, 422)
        self.assertEqual(data['code'], 'UNKNOWN_CATEGORY')

    def test_batch_limit_enforced(self):
        body = {'category': 'event', 'to_user_id': 'U-1024', 'ids': ['EV-1', 'EV-2']}
        status, data = self.request('POST', '/api/v1/handover/HD-2026-0005/transfer', body, 'k-2')
        self.assertEqual(status, 413)
        self.assertEqual(data['code'], 'BATCH_TOO_LARGE')

    def test_transfer_list(self):
        body = {'category': 'knowledge_doc', 'to_user_id': 'U-1024', 'ids': ['D-1']}
        self.request('POST', '/api/v1/handover/HD-2026-0006/transfer', body, 'k-3')
        status, data = self.request('GET', '/api/v1/handover/HD-2026-0006/transfers')
        self.assertEqual(status, 200)
        self.assertEqual(len(data['items']), 1)
        self.assertEqual(data['items'][0]['category'], 'knowledge_doc')


if __name__ == '__main__':
    unittest.main(verbosity=2)
