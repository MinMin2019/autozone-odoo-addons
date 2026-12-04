# -*- coding: utf-8 -*-
# ตั้ง "จ่ายเงินเดือนนอกระบบ" ให้ 13641 และ 14421 ตามที่ HR/บัญชีแจ้ง 10 พ.ย. 2569 -- บันทึกผลใน ir.logging
from odoo import SUPERUSER_ID, api

CODES = ['13641', '14421']


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    notes = []
    for code in CODES:
        emp = env['hr.employee'].with_context(active_test=False).search([('registration_number', '=', code)])
        if len(emp) != 1:
            notes.append('%s: พบพนักงาน %s คน ข้าม' % (code, len(emp)))
            continue
        emp.az_payroll_external = True
        notes.append('%s %s: ตั้งจ่ายนอกระบบ' % (code, emp.name))
    env['ir.logging'].create({
        'name': 'import_payslip_inputs', 'type': 'server', 'level': 'INFO', 'dbname': cr.dbname,
        'message': '\n'.join(notes), 'path': 'migrations', 'func': '18.0.3.10.0', 'line': '0'})
