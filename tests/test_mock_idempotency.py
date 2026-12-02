#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容用例：验证沿用旧模块名的调用方式仍然可用，且仍走进程内假实现。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'mocks'))

from handover_api_stub import ApiError, HandoverApi  # noqa: E402


class LegacyAliasTests(unittest.TestCase):
    def test_legacy_module_name_forwards_to_in_process_fake(self):
        api = HandoverApi()
        self.assertEqual(api.ping()['status'], 'ok')
        with self.assertRaises(ApiError) as ctx:
            api.transfer('HD-2026-0009', None, {'category': 'event', 'to_user_id': 'U-1024', 'ids': ['EV-1']})
        self.assertEqual(ctx.exception.code, 'IDEMPOTENCY_KEY_REQUIRED')


if __name__ == '__main__':
    unittest.main(verbosity=2)
