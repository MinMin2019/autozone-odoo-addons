# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """สัญญาที่เพิ่งสร้างแล้วยังไม่มีกอง Analytic: เติมให้ตอน Upgrade ไม่ทับกองที่มีอยู่แล้ว"""
    env = api.Environment(cr, SUPERUSER_ID, {})
    contracts = env['hr.contract'].search([('analytic_account_id', '=', False), ('state', 'in', ('draft', 'open'))])
    filled = contracts._az_fill_missing_analytic()
    env['ir.logging'].sudo().create({
        'name': 'import_payslip_inputs', 'type': 'server', 'level': 'INFO', 'path': 'migrate', 'line': '0',
        'func': '18.0.3.8.0',
        'message': 'เติมกอง Analytic ให้สัญญา %s ใบ: %s | ยังเดาไม่ได้ %s ใบ: %s' % (
            len(filled), ', '.join(filled.mapped('employee_id.registration_number')),
            len(contracts - filled), ', '.join((contracts - filled).mapped('employee_id.registration_number'))),
    })
