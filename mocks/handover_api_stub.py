#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""兼容模块：保留旧的接口桩模块名，转发到进程内假实现 handover_api_fake。

历史上的接口桩会监听本地端口；本模块不监听任何地址或端口，仅做名称转发，
方便既有的导入语句继续工作。新代码请直接使用 handover_api_fake。
"""
from __future__ import annotations

from handover_api_fake import CATEGORIES, ApiError, FakeHandoverApi, new_client

HandoverApi = FakeHandoverApi
make_client = new_client

__all__ = ['ApiError', 'CATEGORIES', 'FakeHandoverApi', 'HandoverApi', 'make_client', 'new_client']
