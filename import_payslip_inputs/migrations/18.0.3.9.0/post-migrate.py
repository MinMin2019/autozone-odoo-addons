# -*- coding: utf-8 -*-
# ตั้ง "แบ่งเงินเดือนลงสาขา" ให้ผู้จัดการ AKT (12629) = AKT + AMU ตามที่บัญชีกระจายใน Payrollbreakdown
# ไม่ทับถ้ามีค่าอยู่แล้ว / หาคนหรือสาขาไม่เจอ = ข้าม พร้อมบันทึก ir.logging
import re

from odoo import SUPERUSER_ID, api

SPLITS = {'12629': ['AKT', 'AMU']}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Analytic = env['account.analytic.account']
    notes = []
    for code, branches in SPLITS.items():
        emp = env['hr.employee'].with_context(active_test=False).search([('registration_number', '=', code)])
        if len(emp) != 1:
            notes.append('%s: พบพนักงาน %s คน ข้าม' % (code, len(emp)))
            continue
        if emp.az_payroll_split_analytic_ids:
            notes.append('%s: ตั้งไว้แล้ว ไม่ทับ' % code)
            continue
        found = Analytic
        for b in branches:
            a = Analytic.search([('code', '!=', False)]).filtered(
                lambda x: re.sub(r'^\d+\s+', '', x.code).strip().upper() == b)
            if len(a) != 1:
                notes.append('%s: Analytic %s พบ %s กอง ข้าม' % (code, b, len(a)))
                found = None
                break
            found |= a
        if found:
            emp.az_payroll_split_analytic_ids = found
            notes.append('%s: ตั้งแบ่ง %s' % (code, ', '.join(branches)))
    env['ir.logging'].create({
        'name': 'import_payslip_inputs', 'type': 'server', 'level': 'INFO', 'dbname': cr.dbname,
        'message': '\n'.join(notes) or 'nothing', 'path': 'migrations', 'func': '18.0.3.9.0', 'line': '0'})
