#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mocks'))

from handover_api_fake import ApiError, FakeHandoverApi  # noqa: E402


class IdempotencyTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeHandoverApi()

    def test_ping(self):
        self.assertEqual(self.api.ping()['status'], 'ok')

    def test_first_and_replayed_transfer(self):
        body = {'category': 'member_enterprise', 'to_user_id': 'U-1024', 'ids': ['E-1', 'E-2', 'E-3']}
        key = 'HD-2026-0001:member_enterprise:U-1024:1'
        first = self.api.transfer('HD-2026-0001', key, body)
        self.assertFalse(first['replayed'])
        self.assertEqual(first['accepted'], 3)
        second = self.api.transfer('HD-2026-0001', key, body)
        self.assertTrue(second['replayed'])
        self.assertEqual(second['transfer_id'], first['transfer_id'])

    def test_missing_key_rejected(self):
        body = {'category': 'sop_task', 'to_user_id': 'U-1024', 'ids': ['T-1']}
        with self.assertRaises(ApiError) as ctx:
            self.api.transfer('HD-2026-0002', None, body)
        self.assertEqual(ctx.exception.status, 400)
        self.assertEqual(ctx.exception.code, 'IDEMPOTENCY_KEY_REQUIRED')

    def test_reused_key_with_different_payload_rejected(self):
        key = 'HD-2026-0003:quote:U-1024:1'
        first = {'category': 'quote', 'to_user_id': 'U-1024', 'ids': ['Q-1']}
        second = {'category': 'quote', 'to_user_id': 'U-2048', 'ids': ['Q-1']}
        self.api.transfer('HD-2026-0003', key, first)
        with self.assertRaises(ApiError) as ctx:
            self.api.transfer('HD-2026-0003', key, second)
        self.assertEqual(ctx.exception.status, 409)
        self.assertEqual(ctx.exception.code, 'IDEMPOTENCY_KEY_REUSED')

    def test_unknown_category_rejected(self):
        body = {'category': 'office_supplies', 'to_user_id': 'U-1024', 'ids': ['X-1']}
        with self.assertRaises(ApiError) as ctx:
            self.api.transfer('HD-2026-0004', 'k-1', body)
        self.assertEqual(ctx.exception.status, 422)
        self.assertEqual(ctx.exception.code, 'UNKNOWN_CATEGORY')

    def test_batch_limit_enforced(self):
        body = {'category': 'event', 'to_user_id': 'U-1024', 'ids': ['EV-1', 'EV-2']}
        with self.assertRaises(ApiError) as ctx:
            self.api.transfer('HD-2026-0005', 'k-2', body)
        self.assertEqual(ctx.exception.status, 413)
        self.assertEqual(ctx.exception.code, 'BATCH_TOO_LARGE')

    def test_transfer_list(self):
        body = {'category': 'knowledge_doc', 'to_user_id': 'U-1024', 'ids': ['D-1']}
        self.api.transfer('HD-2026-0006', 'k-3', body)
        items = self.api.list_transfers('HD-2026-0006')['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['category'], 'knowledge_doc')


if __name__ == '__main__':
    unittest.main(verbosity=2)
