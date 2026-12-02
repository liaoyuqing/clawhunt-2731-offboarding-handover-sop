#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工作日时限计算：离职确认后 3 个工作日的截止时刻。

规则（与 docs/handover-sop.md 第 4 节一致）：
  T0            离职确认生效时刻（带时区；缺省按 UTC+8 解释）
  起算日        T0 所在自然日的次日 00:00（当日不计）
  截止时刻      起算日起第 N 个工作日的 18:00（可用 --cutoff 修改）
  工作日        周一至周五；排除 holidays；makeup_workdays 优先级最高
  时区          中国无夏令时，统一按固定 UTC+8 计算，不做时区换算

用法：
  python tools/workday_deadline.py --confirmed-at 2026-12-04T16:30:00+08:00
  python tools/workday_deadline.py --confirmed-at 2026-12-30T10:00:00+08:00 --holidays 2027-01-01
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

CST = timezone(timedelta(hours=8), 'UTC+08:00')
DEFAULT_WORKING_DAYS = 3
DEFAULT_CUTOFF = time(18, 0)
HOURS_PER_WORKING_DAY = 8


@dataclass(frozen=True)
class WorkCalendar:
    """工作日日历：周末 + 法定节假日排除，调休补班日强制计入。"""

    holidays: frozenset = field(default_factory=frozenset)
    makeup_workdays: frozenset = field(default_factory=frozenset)

    def is_working_day(self, d: date) -> bool:
        if d in self.makeup_workdays:
            return True
        if d in self.holidays:
            return False
        return d.weekday() < 5

    def next_working_day(self, d: date) -> date:
        cur = d
        while not self.is_working_day(cur):
            cur += timedelta(days=1)
        return cur

    def nth_working_day(self, start: date, n: int) -> date:
        """返回 start 当日或之后（按工作日计）的第 n 个工作日。"""
        if n < 1:
            raise ValueError('n must be >= 1, got %r' % (n,))
        cur = self.next_working_day(start)
        counted = 1
        while counted < n:
            cur = self.next_working_day(cur + timedelta(days=1))
            counted += 1
        return cur

    def working_days_in(self, start: date, end: date) -> list:
        """枚举 [start, end] 内的全部工作日，用于输出核对明细。"""
        days = []
        cur = start
        while cur <= end:
            if self.is_working_day(cur):
                days.append(cur)
            cur += timedelta(days=1)
        return days


def normalize(confirmed_at: datetime) -> datetime:
    """无时区输入按 UTC+8 解释，其余统一换算到 UTC+8。"""
    if confirmed_at.tzinfo is None:
        return confirmed_at.replace(tzinfo=CST)
    return confirmed_at.astimezone(CST)


def compute_deadline(
    confirmed_at: datetime,
    calendar: WorkCalendar = None,
    working_days: int = DEFAULT_WORKING_DAYS,
    cutoff: time = DEFAULT_CUTOFF,
) -> dict:
    """计算截止时刻，返回可直接落库的 dict。"""
    calendar = calendar or WorkCalendar()
    if working_days < 1:
        raise ValueError('working_days must be >= 1, got %r' % (working_days,))
    t0 = normalize(confirmed_at)
    start_date = t0.date() + timedelta(days=1)
    deadline_date = calendar.nth_working_day(start_date, working_days)
    deadline_at = datetime.combine(deadline_date, cutoff, tzinfo=CST)
    counted = calendar.working_days_in(calendar.next_working_day(start_date), deadline_date)
    return {
        'confirmed_at': t0.isoformat(),
        'timezone': 'UTC+08:00',
        'working_days': working_days,
        'start_date': start_date.isoformat(),
        'counted_working_days': [d.isoformat() for d in counted],
        'deadline_date': deadline_date.isoformat(),
        'deadline_at': deadline_at.isoformat(),
        'hours_per_working_day': HOURS_PER_WORKING_DAY,
        'total_hours': working_days * HOURS_PER_WORKING_DAY,
        'calendar_source': 'weekend_only' if not (calendar.holidays or calendar.makeup_workdays) else 'weekend_plus_overrides',
        'holidays': sorted(d.isoformat() for d in calendar.holidays),
        'makeup_workdays': sorted(d.isoformat() for d in calendar.makeup_workdays),
    }


def parse_date_list(raw: str) -> frozenset:
    if not raw:
        return frozenset()
    out = set()
    for token in raw.replace(';', ',').split(','):
        token = token.strip()
        if not token:
            continue
        out.add(datetime.strptime(token, '%Y-%m-%d').date())
    return frozenset(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description='离职确认后 N 个工作日的截止时刻计算')
    p.add_argument('--confirmed-at', required=True, help='离职确认时刻，ISO 8601，例：2026-12-04T16:30:00+08:00')
    p.add_argument('--days', type=int, default=DEFAULT_WORKING_DAYS, help='工作日天数，默认 3')
    p.add_argument('--cutoff', default='18:00', help='截止时刻（当日），默认 18:00')
    p.add_argument('--holidays', default='', help='法定节假日，逗号分隔，例：2026-10-01,2026-10-02')
    p.add_argument('--makeup-workdays', default='', help='调休补班日，逗号分隔，例：2026-10-10')
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cutoff = datetime.strptime(args.cutoff, '%H:%M').time()
        calendar = WorkCalendar(
            holidays=parse_date_list(args.holidays),
            makeup_workdays=parse_date_list(args.makeup_workdays),
        )
        result = compute_deadline(
            datetime.fromisoformat(args.confirmed_at),
            calendar=calendar,
            working_days=args.days,
            cutoff=cutoff,
        )
    except ValueError as exc:
        sys.stderr.write('ERROR: %s\n' % exc)
        return 2
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
