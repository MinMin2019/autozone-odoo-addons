# -*- coding: utf-8 -*-
from odoo import models
from odoo.osv import expression


class HrPayslipEmployees(models.TransientModel):
    _inherit = 'hr.payslip.employees'

    def _get_available_contracts_domain(self):
        # 3.10.0: คนที่ติ๊ก "จ่ายเงินเดือนนอกระบบ" ไม่ต้องมีสลิปใน Batch
        return expression.AND([super()._get_available_contracts_domain(), [('az_payroll_external', '=', False)]])
