#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交接批量转移接口的进程内假实现（不监听端口、不建立网络连接）。

与 spec/handover-api.openapi.yaml 同一契约，供联调与幂等用例直接调用：
  ping()                                      健康检查
  transfer(handover_id, key, payload)         批量转移
  list_transfers(handover_id)                 查询转移记录

契约要点：
  - 必须提供幂等键；缺失抛 400 IDEMPOTENCY_KEY_REQUIRED；
  - 同一键重复提交返回首次结果并置 replayed=true；
  - 同一键携带不同请求体抛 409 IDEMPOTENCY_KEY_REUSED；
  - 未知 category 抛 422 UNKNOWN_CATEGORY；
  - 单批条数超过该类别 batch_limit 抛 413 BATCH_TOO_LARGE。

真实接口接入时替换本实现即可，用例与校验器不变；本模块不含任何监听地址或端口配置。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

CATEGORIES: Dict[str, int] = {
    'member_enterprise': 200,
    'lead': 100,
    'opportunity': 100,
    'sop_task': 500,
    'quote': 50,
    'approval': 50,
    'event': 1,
    'event_registration': 1000,
    'knowledge_doc': 200,
}


class ApiError(Exception):
    """携带 HTTP 状态码与业务错误码的异常，字段与真实接口的错误响应一致。"""

    def __init__(self, status: int, code: str, **extra: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.extra = extra

    def to_dict(self) -> Dict[str, Any]:
        body: Dict[str, Any] = {'code': self.code}
        body.update(self.extra)
        return body


class FakeHandoverApi:
    """进程内实现：状态只保存在实例里，每个用例可独立实例化，互不干扰。"""

    def __init__(self, batch_limits: Optional[Dict[str, int]] = None) -> None:
        self.batch_limits = dict(CATEGORIES)
        if batch_limits:
            self.batch_limits.update(batch_limits)
        self._by_key: Dict[str, Dict[str, Any]] = {}
        self._by_handover: Dict[str, List[Dict[str, Any]]] = {}
        self._seq = 0

    def ping(self) -> Dict[str, str]:
        return {'status': 'ok'}

    def transfer(self, handover_id: str, idempotency_key: Optional[str], payload: Any) -> Dict[str, Any]:
        if not idempotency_key:
            raise ApiError(400, 'IDEMPOTENCY_KEY_REQUIRED')
        if not isinstance(payload, dict):
            raise ApiError(400, 'INVALID_BODY')
        category = payload.get('category')
        if category not in self.batch_limits:
            raise ApiError(422, 'UNKNOWN_CATEGORY', category=category)
        ids = payload.get('ids')
        if not isinstance(ids, list) or not ids or not all(isinstance(item, str) and item for item in ids):
            raise ApiError(400, 'INVALID_IDS')
        limit = self.batch_limits[category]
        if len(ids) > limit:
            raise ApiError(413, 'BATCH_TOO_LARGE', limit=limit)
        to_user_id = payload.get('to_user_id')
        if not isinstance(to_user_id, str) or not to_user_id:
            raise ApiError(400, 'INVALID_TO_USER')

        normalized = {'category': category, 'to_user_id': to_user_id, 'ids': list(ids)}
        record = self._by_key.get(idempotency_key)
        if record is not None:
            if record['payload'] != normalized:
                raise ApiError(409, 'IDEMPOTENCY_KEY_REUSED')
            body = dict(record['response'])
            body['replayed'] = True
            return body

        self._seq += 1
        body = {
            'transfer_id': 'tr-%06d' % self._seq,
            'handover_id': handover_id,
            'category': category,
            'to_user_id': to_user_id,
            'accepted': len(ids),
            'skipped': 0,
            'replayed': False,
            'items': [{'item_id': item, 'status': 'transferred'} for item in ids],
        }
        self._by_key[idempotency_key] = {'payload': normalized, 'response': dict(body)}
        self._by_handover.setdefault(handover_id, []).append(body)
        return body

    def list_transfers(self, handover_id: str) -> Dict[str, List[Dict[str, Any]]]:
        return {'items': list(self._by_handover.get(handover_id, []))}


def new_client(**kwargs: Any) -> FakeHandoverApi:
    """便捷构造：用例里通常直接 FakeHandoverApi()。"""
    return FakeHandoverApi(**kwargs)
