"""แก้ HR ผู้ดูแลใบติดตามทดลองงานที่ได้คนนอกฝ่ายบุคคล

1.5.0 สร้างใบย้อนหลังด้วย hr_people("hr.group_hr_user")[:1] ซึ่งตอนนั้นเรียงตามตัวอักษร
กลุ่มนั้นมีคนนอก HR หลายคน ทุกใบจึงได้คนแรก (Jeenapa — ฝ่ายวัตถุดิบ) พร้อมงานเตือนทั้งหมด
ตอนนี้ hr_people() ให้ "HR ผู้ดูแลงานบุคคล" ใน Settings ก่อน (autozone_hr_recruitment 1.10.0)
ใบที่ HR ผู้ดูแลไม่ได้อยู่แผนกบุคคล -> โอนให้คนนั้น พร้อมย้ายงาน (activity) ที่ยังเปิดอยู่
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def _in_hr_dept(user):
    dept = user.employee_ids[:1].department_id
    name = (dept.complete_name or dept.name or "") if dept else ""
    return "บุคคล" in name or "human" in name.lower()


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Prob = env["hr.probation"].with_context(active_test=False)
    moved = 0
    for company in env["res.company"].search([]):
        new = env["autozone.manpower.approver"].with_company(company).hr_people("hr.group_hr_user")[:1]
        if not new or not _in_hr_dept(new):
            _logger.warning("probation HR fix: no HR-department owner for %s, skipped", company.name)
            continue
        for p in Prob.search([("employee_id.company_id", "=", company.id)]):
            old = p.hr_user_id
            if old == new or (old and _in_hr_dept(old)):
                continue
            p.hr_user_id = new
            acts = env["mail.activity"].search([("res_model", "=", "hr.probation"), ("res_id", "=", p.id),
                                                 ("user_id", "=", old.id)]) if old else env["mail.activity"]
            # quick_update: ไม่ส่งอีเมล "มอบหมายงานให้คุณ" ทีละใบ (หลายสิบฉบับ)
            acts.with_context(mail_activity_quick_update=True).write({"user_id": new.id})
            moved += 1
    _logger.info("probation HR fix: %s records reassigned", moved)
