#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import unittest
from datetime import date, datetime, time

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'tools'))

from workday_deadline import CST, WorkCalendar, compute_deadline  # noqa: E402


def cal(holidays=(), makeup=()):
    return WorkCalendar(
        holidays=frozenset(date.fromisoformat(d) for d in holidays),
        makeup_workdays=frozenset(date.fromisoformat(d) for d in makeup),
    )


class DeadlineTests(unittest.TestCase):
    def test_friday_confirm_cross_weekend(self):
        r = compute_deadline(datetime.fromisoformat('2026-12-04T16:30:00+08:00'), cal())
        self.assertEqual(r['start_date'], '2026-12-05')
        self.assertEqual(r['counted_working_days'], ['2026-12-07', '2026-12-08', '2026-12-09'])
        self.assertEqual(r['deadline_at'], '2026-12-09T18:00:00+08:00')
        self.assertEqual(r['total_hours'], 24)

    def test_wednesday_confirm_cross_weekend(self):
        r = compute_deadline(datetime.fromisoformat('2026-12-02T09:00:00+08:00'), cal())
        self.assertEqual(r['counted_working_days'], ['2026-12-03', '2026-12-04', '2026-12-07'])
        self.assertEqual(r['deadline_at'], '2026-12-07T18:00:00+08:00')

    def test_cross_month_with_new_year_holiday(self):
        r = compute_deadline(
            datetime.fromisoformat('2026-12-30T10:00:00+08:00'),
            cal(holidays=['2027-01-01']),
        )
        self.assertEqual(r['counted_working_days'], ['2026-12-31', '2027-01-04', '2027-01-05'])
        self.assertEqual(r['deadline_at'], '2027-01-05T18:00:00+08:00')

    def test_national_day_block(self):
        holidays = ['2026-10-%02d' % d for d in range(1, 8)]
        r = compute_deadline(
            datetime.fromisoformat('2026-09-30T15:00:00+08:00'),
            cal(holidays=holidays),
        )
        self.assertEqual(r['counted_working_days'], ['2026-10-08', '2026-10-09', '2026-10-12'])
        self.assertEqual(r['deadline_at'], '2026-10-12T18:00:00+08:00')

    def test_makeup_workday_counts_as_working_day(self):
        holidays = ['2026-10-%02d' % d for d in range(1, 8)]
        confirmed = datetime.fromisoformat('2026-10-08T09:00:00+08:00')
        with_makeup = compute_deadline(confirmed, cal(holidays=holidays, makeup=['2026-10-10']))
        without = compute_deadline(confirmed, cal(holidays=holidays))
        self.assertEqual(with_makeup['counted_working_days'], ['2026-10-09', '2026-10-10', '2026-10-12'])
        self.assertEqual(with_makeup['deadline_at'], '2026-10-12T18:00:00+08:00')
        self.assertEqual(without['counted_working_days'], ['2026-10-09', '2026-10-12', '2026-10-13'])
        self.assertEqual(without['deadline_at'], '2026-10-13T18:00:00+08:00')

    def test_saturday_confirm(self):
        r = compute_deadline(datetime.fromisoformat('2026-12-05T10:00:00+08:00'), cal())
        self.assertEqual(r['start_date'], '2026-12-06')
        self.assertEqual(r['deadline_at'], '2026-12-09T18:00:00+08:00')

    def test_naive_input_treated_as_utc8(self):
        naive = compute_deadline(datetime.fromisoformat('2026-12-04T16:30:00'), cal())
        aware = compute_deadline(datetime.fromisoformat('2026-12-04T16:30:00+08:00'), cal())
        self.assertEqual(naive['deadline_at'], aware['deadline_at'])
        self.assertEqual(naive['confirmed_at'], '2026-12-04T16:30:00+08:00')

    def test_utc_input_converted_to_utc8(self):
        r = compute_deadline(datetime.fromisoformat('2026-12-04T08:30:00+00:00'), cal())
        self.assertEqual(r['confirmed_at'], '2026-12-04T16:30:00+08:00')
        self.assertEqual(r['deadline_at'], '2026-12-09T18:00:00+08:00')

    def test_midnight_boundary(self):
        early = compute_deadline(datetime.fromisoformat('2026-12-02T00:00:00+08:00'), cal())
        late = compute_deadline(datetime.fromisoformat('2026-12-02T23:59:59+08:00'), cal())
        self.assertEqual(early['start_date'], '2026-12-03')
        self.assertEqual(late['start_date'], '2026-12-03')
        self.assertEqual(early['deadline_at'], late['deadline_at'])

    def test_custom_cutoff_time(self):
        r = compute_deadline(
            datetime.fromisoformat('2026-12-04T10:00:00+08:00'),
            cal(),
            cutoff=time(17, 30),
        )
        self.assertEqual(r['deadline_at'], '2026-12-09T17:30:00+08:00')

    def test_invalid_working_days_rejected(self):
        with self.assertRaises(ValueError):
            compute_deadline(datetime.fromisoformat('2026-12-04T10:00:00+08:00'), cal(), working_days=0)

    def test_calendar_source_flag(self):
        self.assertEqual(compute_deadline(datetime.fromisoformat('2026-12-04T10:00:00+08:00'), cal())['calendar_source'], 'weekend_only')
        self.assertEqual(
            compute_deadline(datetime.fromisoformat('2026-12-04T10:00:00+08:00'), cal(holidays=['2026-12-07']))['calendar_source'],
            'weekend_plus_overrides',
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
