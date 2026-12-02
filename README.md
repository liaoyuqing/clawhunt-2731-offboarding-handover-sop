# 会员空间平台 · 员工离职交接 SOP（SOP-HR-OFFBOARD-019）

本仓库是「员工离职交接 SOP：交接清单与时限」的完整交付：**流程文档 + 交接清单模板 + 交接步骤 JSON + 交接确认单**，附可运行的 JSON 校验器、工作日时限计算器、进程内接口假实现与用例。

- 交接项 6 类，每类写明接收人确认方式、系统批量转移操作（接口 + 页面动作 + 幂等要求）与未完成处理；
- 时限 3 个工作日，起算点、工作日日历口径、截止时刻、延期与升级全部可计算、可校验；
- 确认单由交出人、接收人、主管三方按固定顺序签署，生效条件写死；
- 全部数据为虚构示例，不含任何真实个人信息、企业信息与客户名称。

## 目录结构

    docs/handover-sop.md              SOP 正文：角色、时限规则、六类细则、三方确认、异常处理
    templates/handover-checklist.md   交接清单模板：六类逐行，含责任人 / 接收人 / 确认状态
    templates/handover-confirm.md     交接确认单：三方签署栏、签署顺序与生效条件
    spec/handover-steps.json          交接步骤 JSON：10 个步骤，六类各一条，含时限与幂等键
    spec/handover-steps.schema.json   JSON Schema（Draft 2020-12）
    spec/handover-api.openapi.yaml    六类转移接口与转办接口的契约（OpenAPI 3.1）
    tools/validate_steps.py           schema 校验 + 业务断言（六类齐备、确认方式、转移操作、总时限）
    tools/workday_deadline.py         工作日时限计算：T0 → 第 3 个工作日 18:00
    mocks/handover_api_fake.py        接口假实现：进程内、无网络，实现转移接口与幂等语义
    mocks/handover_api_stub.py        兼容转发：沿用旧模块名，不监听任何地址或端口
    tests/                            时限用例 12 条 + 幂等用例 7 条 + 旧模块名兼容用例 1 条
    evidence/                         实跑输出（校验、单测、时限样例、负例）

## 环境

- Python 3.11+；运行期只用到标准库，校验器额外依赖 jsonschema 4.x。
- 无 Node、无数据库、无网络依赖。

    python -m pip install -r requirements.txt

## 快速开始

### 1. 校验交接步骤 JSON

    python tools/validate_steps.py

期望：12 项检查全部 [PASS]，末行 PASS 12/12 通过，失败 0，退出码 0。除 schema 结构校验外，还会断言：六类交接项齐备、每类恰有一个类别步骤、每类都有接收人确认方式、批量转移接口与幂等键、未完成处理与代管人、步骤时限合计 24 工时 = 3 个工作日 × 8 工时。

### 2. 跑用例

    python -m unittest discover -s tests -v

期望：Ran 20 tests，OK，退出码 0。其中时限用例覆盖跨周末、跨月、周五确认、周六确认、国庆长假、调休补班、午夜边界、UTC 输入换算；幂等用例覆盖首次提交、重复提交重放、缺少幂等键、同键不同请求体、未知类别、超批量上限、转移记录查询。

### 3. 计算时限

    python tools/workday_deadline.py --confirmed-at 2026-12-04T16:30:00+08:00

期望输出（节选）：start_date=2026-12-05，counted_working_days=[2026-12-07, 2026-12-08, 2026-12-09]，deadline_at=2026-12-09T18:00:00+08:00，total_hours=24。

带节假日与时区参数：

    python tools/workday_deadline.py --confirmed-at 2026-12-30T10:00:00+08:00 --holidays 2027-01-01
    python tools/workday_deadline.py --confirmed-at 2026-09-30T15:00:00+08:00 --holidays 2026-10-01,2026-10-02,2026-10-03,2026-10-04,2026-10-05,2026-10-06,2026-10-07 --makeup-workdays 2026-10-10

### 4. 校验器负例（证明断言有效）

    python tools/validate_steps.py --steps <删掉“活动负责事项”步骤的 JSON>

期望：C04 与 C08 报 [FAIL]，退出码 1。实跑记录见 evidence/04-negative-check.txt。

## 六类交接项与步骤对应

| 类别（JSON 取值） | 步骤 | 接收人确认方式 | 系统批量转移 | 转移后幂等键 |
| --- | --- | --- | --- | --- |
| 负责的会员企业（member_enterprise） | S10 | 条数核对 + 二次输入总数后批量确认 | POST /api/v1/handover/{handover_id}/transfer | handover_id:category:to_user_id:batch_no |
| 未结线索与商机（lead_opportunity） | S11 | 条数与金额合计核对，差异逐条处理 | 同上，线索与商机分两批 | handover_id:category:to_user_id:batch_no |
| 进行中的 SOP 待办（sop_task） | S12 | 逐条开始处理或批量确认，条数闭合 | PATCH /api/v1/sop/tasks/batch-reassign | task_id + assignee_id |
| 未完成的报价与审批（quote_approval） | S13 | 逐单接收 + 审批中心待办可见 | POST /quotes/{id}/reassign 与 /approvals/{id}/delegate | quote_id + to_user_id；instance_id + to_user_id + version |
| 活动负责事项（event） | S14 | 逐场接手 + 交接说明，进行中需主管双确认 | POST /events/{id}/owner（If-Match）与名单转移 | event_id + version |
| 知识库中由其负责的文档（knowledge_doc） | S15 | 接收人接收维护 + 管理员抽检 ≥10% | POST /kb/docs/batch-owner | doc_id + to_user_id |

## 时限规则摘要

- T0 = HR 系统「离职确认」通过时刻；当日不计，次日 00:00 起算；
- 第 3 个工作日 18:00 为截止时刻；工作日排除周六周日与 holidays 参数，makeup_workdays 优先计为工作日；
- 中国无夏令时，统一固定 UTC+8；
- 延期最多一次、不超过 3 个工作日，需主管发起 + HRBP 审批；
- 逾期按 L1（第 1 日 12:00）→ L2（第 2 日 12:00）→ L3（截止时刻强制接管）→ L4（逾期 1 个工作日）升级。

## 对接点

本单无上游依赖。真实系统中需要对接的外部能力与本仓库的对接位置：

| 对接点 | 说明 | 位置 |
| --- | --- | --- |
| HR 系统离职事件 | 消费 hr.offboarding.confirmed，取 T0 与员工工号 | docs/handover-sop.md 第 5 节 S01；spec/handover-steps.json 的 S01.inputs |
| 会员、线索商机、SOP、报价审批、活动、知识库六个模块 | 提供批量改 owner / 改派 / 转办接口 | spec/handover-api.openapi.yaml |
| 接口假实现 | 未拿到真实接口前，用进程内实现提供同契约响应与幂等语义 | mocks/handover_api_fake.py（用例直接实例化 FakeHandoverApi，不监听端口、不建网络连接） |
| 节假日日历 | 平台不内置节假日表，由调用方传入 holidays 与 makeup_workdays | tools/workday_deadline.py 的 --holidays / --makeup-workdays |

假实现的字段、错误码与真实接口一致；接入真实接口时只需把 mocks/handover_api_fake.py 换成真实客户端实现，校验器与用例不用改。

## 数据与合规

- 全部示例（HD-2026-0001、U-1024、ORG-DEMO 等）均为虚构标识；
- 交付物不出现客户名称，统一称「会员空间平台」；
- 金额字段一律以分存整数；
- 不引入任何向境外发送数据的第三方依赖。

## 验收对照

| 验收条件 | 落点 | 证据 |
| --- | --- | --- |
| 交接项不少于 6 类，每类写明接收人确认方式 | docs/handover-sop.md 6.1-6.6；templates/handover-checklist.md 六行；spec 六类步骤的 confirm 字段 | validate_steps.py C03/C04/C05；evidence/01 |
| 写明 3 个工作日的完成时限 | docs 第 4 节；spec.deadline；templates 截止时刻字段 | validate_steps.py C08；12 条时限用例；evidence/03 |
| 确认单三方确认 | templates/handover-confirm.md 第三节与第四节；spec.signoff | validate_steps.py C11 |
