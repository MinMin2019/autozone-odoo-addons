# -*- coding: utf-8 -*-
# ตั้ง "สาขาที่รับเศษปัด" ให้ผู้จัดการภาคตามชีต credit ของบัญชี (Payrollbreakdown 10/69 Rev.2)
#   13051 (HTR/AHC/LPA/ISK) -> ISK ,  13230 (TIY/TPL/TMC) -> TMC
# คนอื่นสาขาสุดท้ายตามรหัสตรงกับชีตอยู่แล้ว ไม่ทับถ้ามีค่าอยู่แล้ว / หาไม่เจอ = ข้าม พร้อมบันทึก ir.logging
import re

from odoo import SUPERUSER_ID, api

REMAINDER = {'13051': 'ISK', '13230': 'TMC'}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Analytic = env['account.analytic.account']
    notes = []
    for code, branch in REMAINDER.items():
        emp = env['hr.employee'].with_context(active_test=False).search([('registration_number', '=', code)])
        if len(emp) != 1:
            notes.append('%s: พบพนักงาน %s คน ข้าม' % (code, len(emp)))
            continue
        if emp.az_payroll_remainder_analytic_id:
            notes.append('%s: ตั้งไว้แล้ว ไม่ทับ' % code)
            continue
        found = Analytic.search([('code', '!=', False)]).filtered(
            lambda x: re.sub(r'^\d+\s+', '', x.code).strip().upper() == branch)
        if len(found) != 1:
            notes.append('%s: Analytic %s พบ %s กอง ข้าม' % (code, branch, len(found)))
            continue
        emp.az_payroll_remainder_analytic_id = found
        notes.append('%s: สาขาที่รับเศษปัด = %s' % (code, branch))
    env['ir.logging'].create({
        'name': 'import_payslip_inputs', 'type': 'server', 'level': 'INFO', 'dbname': cr.dbname,
        'message': '\n'.join(notes) or 'nothing', 'path': 'migrations', 'func': '18.0.3.14.0', 'line': '0'})
