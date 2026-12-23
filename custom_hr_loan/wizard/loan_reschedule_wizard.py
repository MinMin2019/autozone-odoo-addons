# -*- coding: utf-8 -*-
from dateutil.relativedelta import relativedelta
from markupsafe import Markup

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HrEmployeeLoanRescheduleWizard(models.TransientModel):
    """ปรับยอดผ่อนของสัญญาที่กำลังผ่อน: ลบงวดที่ยังรอหัก แล้วสร้างงวดใหม่จากเงินต้นที่ยังไม่ได้ตัด

    งวดที่หักแล้ว/ชำระเองแล้ว/ค้างอยู่ในสลิป ไม่แตะ — ใช้เป็นฐานคิดยอดที่เหลือ
    """
    _name = 'hr.employee.loan.reschedule.wizard'
    _description = 'Employee Loan Reschedule Wizard (ปรับยอดผ่อน)'

    loan_id = fields.Many2one('hr.employee.loan', string='เงินกู้', required=True, readonly=True)
    currency_id = fields.Many2one(related='loan_id.currency_id')
    old_installment = fields.Monetary(
        related='loan_id.installment_amount', string='ยอดผ่อนเดิม')
    balance = fields.Monetary(
        string='เงินต้นที่ต้องผ่อนต่อ', compute='_compute_balance',
        help="เงินต้น − งวดที่หักแล้ว/ชำระเองแล้ว/ค้างอยู่ในสลิป")
    open_count = fields.Integer(string='งวดรอหักเดิม', compute='_compute_balance')
    new_installment = fields.Monetary(string='ยอดผ่อนใหม่ต่อเดือน', required=True)
    date_first_due = fields.Date(
        string='เริ่มหักยอดใหม่เดือน', required=True,
        help="ปกติ = เดือนของงวดแรกที่ยังรอหัก")
    reason = fields.Char(string='เหตุผล', required=True)
    new_count = fields.Integer(string='จำนวนงวดใหม่', compute='_compute_preview')
    new_last_due = fields.Date(string='งวดสุดท้ายเดือน', compute='_compute_preview')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        loan = self.env['hr.employee.loan'].browse(res.get('loan_id'))
        if loan:
            open_lines = loan.line_ids.filtered(lambda l: l.state == 'open').sorted('date_due')
            if open_lines:
                res.setdefault('date_first_due', open_lines[0].date_due)
            elif loan.line_ids:
                res.setdefault('date_first_due',
                               max(loan.line_ids.mapped('date_due')) + relativedelta(months=1))
            else:
                res.setdefault('date_first_due', loan.date_first_due)
            res.setdefault('new_installment', loan.installment_amount)
        return res

    @api.depends('loan_id')
    def _compute_balance(self):
        for wiz in self:
            loan = wiz.loan_id
            kept = loan.line_ids.filtered(lambda l: l.state != 'open')
            wiz.balance = loan.principal_amount - sum(kept.mapped('amount'))
            wiz.open_count = len(loan.line_ids) - len(kept)

    @api.depends('loan_id', 'new_installment', 'date_first_due')
    def _compute_preview(self):
        for wiz in self:
            if wiz.loan_id and wiz.new_installment > 0 and wiz.date_first_due \
                    and wiz.currency_id.compare_amounts(wiz.balance, 0) > 0:
                lines = wiz.loan_id._build_schedule(
                    wiz.balance, wiz.new_installment, wiz.date_first_due, 1)
                wiz.new_count = len(lines)
                wiz.new_last_due = lines[-1]['date_due']
            else:
                wiz.new_count = 0
                wiz.new_last_due = False

    def action_apply(self):
        self.ensure_one()
        loan = self.loan_id
        if loan.state != 'running':
            raise UserError(_("ปรับยอดผ่อนได้เฉพาะเงินกู้ที่กำลังผ่อน"))
        if self.currency_id.compare_amounts(self.new_installment, 0) <= 0:
            raise UserError(_("ยอดผ่อนใหม่ต้องมากกว่า 0"))
        if self.currency_id.compare_amounts(self.balance, 0) <= 0:
            raise UserError(_("ไม่มีเงินต้นเหลือให้ผ่อนแล้ว — กดปิดยอดได้เลย"))
        if self.currency_id.compare_amounts(self.new_installment, self.balance) > 0:
            raise UserError(_(
                "ยอดผ่อนใหม่ (%(new)s) มากกว่าเงินต้นที่เหลือ (%(bal)s)\n"
                "ถ้าจะหักปิดในงวดเดียว ให้ใส่เท่ากับเงินต้นที่เหลือ"
            ) % {'new': f"{self.new_installment:,.2f}", 'bal': f"{self.balance:,.2f}"})
        kept = loan.line_ids.filtered(lambda l: l.state != 'open')
        if kept and self.date_first_due < max(kept.mapped('date_due')).replace(day=1):
            raise UserError(_("เดือนเริ่มหักต้องไม่ก่อนงวดที่หักไปแล้ว"))

        old_installment = loan.installment_amount
        old_open = loan.line_ids.filtered(lambda l: l.state == 'open')
        old_desc = "%d งวด รวม %s" % (len(old_open), f"{sum(old_open.mapped('amount')):,.2f}")
        start_number = max(kept.mapped('number') or [0]) + 1
        old_open.unlink()
        new_lines = self.env['hr.employee.loan.line'].create(loan._build_schedule(
            self.balance, self.new_installment, self.date_first_due, start_number))
        loan.installment_amount = self.new_installment
        loan.message_post(body=Markup(_(
            "ปรับยอดผ่อน %(old)s → %(new)s ต่อเดือน (เหตุผล: %(reason)s)<br/>"
            "งวดรอหักเดิม: %(old_desc)s<br/>"
            "งวดใหม่: %(count)d งวด (งวดที่ %(first)d–%(last)d) เดือน %(d1)s ถึง %(d2)s "
            "รวม %(total)s"
        )) % {
            'old': f"{old_installment:,.2f}",
            'new': f"{self.new_installment:,.2f}",
            'reason': self.reason,
            'old_desc': old_desc,
            'count': len(new_lines),
            'first': start_number,
            'last': start_number + len(new_lines) - 1,
            'd1': min(new_lines.mapped('date_due')).strftime('%m/%Y'),
            'd2': max(new_lines.mapped('date_due')).strftime('%m/%Y'),
            'total': f"{sum(new_lines.mapped('amount')):,.2f}",
        })
        return {'type': 'ir.actions.act_window_close'}
