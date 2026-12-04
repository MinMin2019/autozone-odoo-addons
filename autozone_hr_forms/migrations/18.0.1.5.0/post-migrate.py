from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields


def migrate(cr, version):
    """พนักงานที่อยู่ระหว่างทดลองงานตอนติดตั้ง: สร้างรายการติดตาม (ไม่ส่งข้อความวันแรกย้อนหลัง)
    รอบที่ถึงกำหนดแจ้งเตือนแล้ว cron รายวันจะแจ้งผู้ประเมินเอง"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    today = fields.Date.context_today(env["hr.probation"])
    Probation = env["hr.probation"]
    contracts = env["hr.contract"].search([("state", "=", "open"), ("employee_id.active", "=", True),
                                           ("date_start", ">=", today - timedelta(days=118))])
    for c in contracts:
        days = c.probation_days if "probation_days" in c._fields and c.probation_days else 119
        if c.date_start + timedelta(days=days - 1) < today:
            continue
        if Probation.search_count([("employee_id", "=", c.employee_id.id), ("date_start", "=", c.date_start)]):
            continue
        p = Probation.create({"employee_id": c.employee_id.id, "contract_id": c.id,
                              "date_start": c.date_start, "probation_days": days})
        # รอบที่เลยกำหนดไปแล้ว: ไม่ต้องให้ cron เตือน/แจ้งเลยกำหนดย้อนหลัง — HR ตรวจบันทึกครั้งเดียว
        past = p.round_ids.filtered(lambda r: r.date_due < today)
        if past:
            past.write({"state": "reminded", "escalated": True})
            p._az_todo(p.hr_user_id, "บันทึกผลประเมินทดลองงานย้อนหลัง: %s" % p.employee_id.name,
                       "ติดตั้งระบบระหว่างทดลองงาน: %s ครบกำหนดไปแล้ว กรอกผลจากใบประเมินกระดาษ · "
                       "ครบทดลองงาน %s" % (", ".join(past.mapped("name")), p.date_end))
