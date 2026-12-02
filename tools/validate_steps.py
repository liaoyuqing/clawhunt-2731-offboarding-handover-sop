#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交接步骤 JSON 校验器。

两层校验：
  1) JSON Schema（Draft 2020-12）结构校验；
  2) 业务断言：六类齐备、每类有确认方式与转移操作、幂等键齐全、总时限 = 3 个工作日。

用法：
  python tools/validate_steps.py
  python tools/validate_steps.py --steps spec/handover-steps.json --schema spec/handover-steps.schema.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

REQUIRED_CATEGORIES = [
    'member_enterprise',
    'lead_opportunity',
    'sop_todo',
    'quote_approval',
    'event',
    'knowledge_doc',
]
SIGNOFF_ORDER = ['handover_from', 'handover_to', 'supervisor']


class CheckFailed(AssertionError):
    pass


def load_json(path: Path) -> dict:
    with path.open('r', encoding='utf-8') as fh:
        return json.load(fh)


def check(code: str, title: str, fn) -> tuple:
    try:
        detail = fn()
        return True, code, title, detail or ''
    except CheckFailed as exc:
        return False, code, title, str(exc)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='交接步骤 JSON 校验')
    parser.add_argument('--steps', default='spec/handover-steps.json')
    parser.add_argument('--schema', default='spec/handover-steps.schema.json')
    args = parser.parse_args(argv)

    steps_path = Path(args.steps)
    schema_path = Path(args.schema)
    if not steps_path.exists():
        sys.stderr.write('ERROR: steps file not found: %s\n' % steps_path)
        return 2
    if not schema_path.exists():
        sys.stderr.write('ERROR: schema file not found: %s\n' % schema_path)
        return 2

    doc = load_json(steps_path)
    schema = load_json(schema_path)
    steps = doc['steps']
    roles = {r['id'] for r in doc['roles']}
    category_steps = [s for s in steps if isinstance(s.get('category'), str)]

    def c01():
        Draft202012Validator.check_schema(schema)
        return 'Draft 2020-12，%d 个 $defs' % len(schema.get('$defs', {}))

    def c02():
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
        if errors:
            details = []
            for err in errors[:4]:
                path = '/'.join(str(p) for p in err.absolute_path) or '<root>'
                details.append('%s[%s]' % (path, err.validator))
            raise CheckFailed('共 %d 处不符合 schema：%s' % (len(errors), '; '.join(details)))
        return '结构与 schema 完全一致'

    def c03():
        ids = [c['id'] for c in doc['categories']]
        if ids != REQUIRED_CATEGORIES:
            raise CheckFailed('类别顺序或名称不符：%r' % (ids,))
        orders = [c['order'] for c in doc['categories']]
        if orders != [1, 2, 3, 4, 5, 6]:
            raise CheckFailed('order 应为 1..6，实际 %r' % (orders,))
        return '六类：' + ' / '.join(c['name'] for c in doc['categories'])

    def c04():
        covered = [s['category'] for s in category_steps]
        if sorted(covered) != sorted(REQUIRED_CATEGORIES):
            raise CheckFailed('类别步骤覆盖不完整：%r' % (covered,))
        if len(covered) != len(set(covered)):
            raise CheckFailed('同一类别出现多个步骤：%r' % (covered,))
        return '%d 个类别步骤一一对应' % len(category_steps)

    def c05():
        problems = []
        for step in category_steps:
            confirm = step.get('confirm') or {}
            if confirm.get('by_role') not in roles:
                problems.append('%s confirm.by_role=%r 不在角色表' % (step['step_id'], confirm.get('by_role')))
            if len(confirm.get('action', '')) < 20 or len(confirm.get('evidence', '')) < 8:
                problems.append('%s confirm 缺少动作或证据' % step['step_id'])
        if problems:
            raise CheckFailed('; '.join(problems))
        return '每类均由角色表内角色确认，且写明动作与留痕证据'

    def c06():
        problems = []
        for step in category_steps:
            transfer = step.get('transfer') or {}
            idem = transfer.get('idempotency') or {}
            if not transfer.get('endpoint') or not transfer.get('page_action'):
                problems.append('%s 缺少接口或页面动作' % step['step_id'])
            if len(idem.get('key', '')) < 8 or len(idem.get('behavior', '')) < 20:
                problems.append('%s 幂等键或幂等行为不完整' % step['step_id'])
            if idem.get('retry_safe') is not True:
                problems.append('%s 未声明 retry_safe' % step['step_id'])
            if not isinstance(transfer.get('batch_limit'), int) or transfer['batch_limit'] < 1:
                problems.append('%s batch_limit 非法' % step['step_id'])
        if problems:
            raise CheckFailed('; '.join(problems))
        return '六类均有接口 + 页面动作 + 幂等键 + 重试安全声明'

    def c07():
        problems = []
        for step in category_steps:
            incomplete = step.get('on_incomplete') or {}
            if len(incomplete.get('action', '')) < 20:
                problems.append('%s on_incomplete.action 过短' % step['step_id'])
            if incomplete.get('escalate_to') not in roles:
                problems.append('%s 升级对象不在角色表' % step['step_id'])
            if incomplete.get('fallback_owner') not in roles:
                problems.append('%s 代管人不在角色表' % step['step_id'])
        if problems:
            raise CheckFailed('; '.join(problems))
        return '六类均有未完成处理、升级对象与代管人'

    def c08():
        deadline = doc['deadline']
        if deadline['working_days'] != 3:
            raise CheckFailed('deadline.working_days=%r' % deadline['working_days'])
        if deadline['total_hours'] != deadline['working_days'] * deadline['hours_per_working_day']:
            raise CheckFailed('total_hours 与工作日 × 每日工时不一致')
        total = sum(s['sla']['hours'] for s in steps)
        if abs(total - deadline['total_hours']) > 1e-9:
            raise CheckFailed('步骤时限合计 %r 工时，应等于 %r' % (total, deadline['total_hours']))
        late = [s['step_id'] for s in steps if s['sla']['deadline_working_day'] > deadline['working_days']]
        if late:
            raise CheckFailed('步骤 %r 超出 3 个工作日' % (late,))
        return '3 个工作日 × 8 工时 = %d 工时，步骤合计 %g 工时' % (deadline['total_hours'], total)

    def c09():
        ids = [s['step_id'] for s in steps]
        if len(ids) != len(set(ids)):
            raise CheckFailed('step_id 重复：%r' % (ids,))
        orders = [s['order'] for s in steps]
        if sorted(orders) != list(range(1, len(steps) + 1)):
            raise CheckFailed('order 应为 1..N 连续，实际 %r' % (orders,))
        return '%d 个步骤，编号与顺序均唯一连续' % len(steps)

    def c10():
        problems = []
        for step in steps:
            if step['owner_role'] not in roles:
                problems.append('%s owner_role=%r' % (step['step_id'], step['owner_role']))
            for role in step['participants']:
                if role not in roles:
                    problems.append('%s participants 含未知角色 %r' % (step['step_id'], role))
        if problems:
            raise CheckFailed('; '.join(problems))
        return '所有步骤责任角色与参与角色均在角色表内'

    def c11():
        signoff = doc['signoff']
        if signoff['order'] != SIGNOFF_ORDER:
            raise CheckFailed('签署顺序应为 %r，实际 %r' % (SIGNOFF_ORDER, signoff['order']))
        if set(signoff['required_roles']) != set(SIGNOFF_ORDER):
            raise CheckFailed('三方签署角色不全：%r' % (signoff['required_roles'],))
        for required in ('通过', '驳回'):
            if required not in signoff['conclusion_values']:
                raise CheckFailed('结论缺少 %s' % required)
        if len(signoff['effective_when']) < 3:
            raise CheckFailed('生效条件少于 3 条')
        return '交出人 → 接收人 → 主管，%d 条生效条件' % len(signoff['effective_when'])

    def c12():
        levels = [e['level'] for e in doc['escalation']]
        if levels != sorted(levels) or len(set(levels)) != len(levels):
            raise CheckFailed('升级级别应唯一且递增：%r' % (levels,))
        if 3 not in levels:
            raise CheckFailed('缺少截止时刻的 L3 强制接管级别')
        for item in doc['escalation']:
            for role in item['notify_roles']:
                if role not in roles:
                    raise CheckFailed('升级通知含未知角色 %r' % role)
        return '%d 级升级路径，L3 覆盖截止时刻' % len(levels)

    checks = [
        ('C01', 'schema 自身合法', c01),
        ('C02', '步骤 JSON 通过 schema', c02),
        ('C03', '六类交接项齐备且顺序稳定', c03),
        ('C04', '每类恰有一个类别步骤', c04),
        ('C05', '每类写明接收人确认方式', c05),
        ('C06', '每类写明系统批量转移与幂等', c06),
        ('C07', '每类写明未完成处理与代管', c07),
        ('C08', '总时限等于 3 个工作日', c08),
        ('C09', '步骤编号唯一且顺序连续', c09),
        ('C10', '角色引用全部有效', c10),
        ('C11', '三方签署顺序与生效条件完整', c11),
        ('C12', '升级路径含截止时刻强制接管', c12),
    ]

    print('== 校验目标 ==')
    print('steps  : %s' % steps_path.as_posix())
    print('schema : %s' % schema_path.as_posix())
    print('sop_id : %s  version %s' % (doc['sop_id'], doc['version']))
    print('steps  : %d 条（类别步骤 %d 条），角色 %d 个' % (len(steps), len(category_steps), len(roles)))
    print('')
    print('== 检查项 ==')

    passed = 0
    failed = 0
    for code, title, fn in checks:
        ok, _, _, detail = check(code, title, fn)
        if ok:
            passed += 1
            print('[PASS] %s %s —— %s' % (code, title, detail))
        else:
            failed += 1
            print('[FAIL] %s %s —— %s' % (code, title, detail))

    print('')
    print('== 结果 ==')
    print('%s %d/%d 通过，失败 %d' % ('PASS' if failed == 0 else 'FAIL', passed, passed + failed, failed))
    return 0 if failed == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
