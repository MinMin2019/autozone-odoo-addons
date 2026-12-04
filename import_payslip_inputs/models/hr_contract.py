# -*- coding: utf-8 -*-
import re
from collections import Counter

from odoo import _, api, models
from odoo.exceptions import ValidationError

# สาขาที่ชื่อ Work Location ไม่ตรงกับรหัสกอง Analytic (ยืนยันโดยผู้ใช้ 27 ส.ค. 2026)
SPECIAL_CODES = {'AZG': 'H.O.'}


class HrContract(models.Model):
    _inherit = 'hr.contract'

    def _az_guess_analytic(self):
        """กอง Analytic (ต้นทุนเงินเดือนรายสาขา) ของสัญญานี้ ว่าง = เดาไม่ได้

        1) สาขาที่ทำงานของพนักงาน (Work Location) = รหัสกอง ไม่นับเลขลำดับนำหน้า ("4 ICR")
           ข้อมูลจริง 9 พ.ย. 2569 ตรงทั้ง 421 สัญญา
        2) ไม่มี Work Location: กองที่สัญญาอื่นในแผนกเดียวกันใช้มากที่สุด
           (ไม่ใช้แผนกเป็นหลัก เพราะบางแผนกมีคนจากหลายสาขา)
        """
        self.ensure_one()
        Analytic = self.env['account.analytic.account'].sudo()
        company = self.company_id or self.env.company
        location = (self.employee_id.work_location_id.name or '').strip().upper()
        if location:
            code = SPECIAL_CODES.get(location, location)
            found = Analytic.search([('code', '!=', False), ('company_id', 'in', (False, company.id))]).filtered(
                lambda a: re.sub(r'^\d+\s+', '', a.code).strip().upper() == code)
            if len(found) == 1:
                return found
        department = self.department_id or self.employee_id.department_id
        if department:
            others = self.sudo().search([
                ('department_id', '=', department.id), ('analytic_account_id', '!=', False),
                ('state', 'in', ('open', 'close')), ('id', '!=', self._origin.id or 0)])
            if others:
                top = Counter(c.analytic_account_id.id for c in others)
                return Analytic.browse(top.most_common(1)[0][0])
        return Analytic

    @api.onchange('employee_id', 'department_id')
    def _onchange_az_analytic(self):
        for contract in self:
            if not contract.analytic_account_id and contract.employee_id:
                contract.analytic_account_id = contract._az_guess_analytic()

    @api.model_create_multi
    def create(self, vals_list):
        contracts = super().create(vals_list)
        contracts._az_fill_missing_analytic()
        return contracts

    def write(self, vals):
        res = super().write(vals)
        if {'employee_id', 'department_id', 'state'} & set(vals) and 'analytic_account_id' not in vals:
            self._az_fill_missing_analytic()
        return res

    def _az_fill_missing_analytic(self):
        """เติมเฉพาะสัญญาที่ยังไม่มีกอง ไม่ทับค่าที่ HR เลือกเอง คืนสัญญาที่เติมได้"""
        filled = self.browse()
        for contract in self.filtered(lambda c: not c.analytic_account_id and c.employee_id):
            analytic = contract._az_guess_analytic()
            if analytic:
                contract.analytic_account_id = analytic
                filled |= contract
        return filled

    @api.constrains('date_start', 'date_end', 'trial_date_end')
    def _check_az_gregorian_year(self):
        """กันพิมพ์ปี พ.ศ. ในช่องวันที่ (02/09/2569 จะถูกเก็บเป็น ค.ศ. 2569 แล้ว Generate Payslips ข้ามสัญญานี้)"""
        for contract in self:
            for name in ('date_start', 'date_end', 'trial_date_end'):
                value = contract[name] if name in contract._fields else False
                if value and value.year > 2400:
                    raise ValidationError(_(
                        "สัญญา %(contract)s: ช่อง %(field)s ใส่ปี %(year)s ซึ่งเป็นปี พ.ศ.\n"
                        "ช่องวันที่ของ Odoo ใช้ปี ค.ศ. กรุณาใส่ %(fixed)s",
                        contract=contract.name, field=contract._fields[name].string,
                        year=value.year, fixed=value.year - 543))
