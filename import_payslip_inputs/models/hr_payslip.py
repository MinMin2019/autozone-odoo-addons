# -*- coding: utf-8 -*-
import re
from collections import defaultdict

from markupsafe import Markup

from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round, plaintext2html


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    # ผู้จัดการภาคลงบัญชีหลายใบ (ใบละสาขา) แต่ move_id เก็บได้ใบเดียว — เก็บครบที่นี่ไว้ยกเลิก/เปิดดู
    az_split_move_ids = fields.Many2many(
        'account.move', 'hr_payslip_az_split_move_rel', 'slip_id', 'move_id',
        string='ใบสำคัญที่แบ่งตามสาขา', readonly=True, copy=False)

    def action_payslip_cancel(self):
        (self.az_split_move_ids - self.move_id).exists()._unlink_or_reverse()
        return super().action_payslip_cancel()

    def _legacy_structures(self):
        """โครงสร้างเงินเดือนของโมดูลนี้ (Legacy/โรงงาน/สำนักงาน/ผู้บริหาร) — ยอดทุกบรรทัดมาจากการ import"""
        ids = self.env['ir.model.data'].sudo().search([
            ('module', '=', 'import_payslip_inputs'),
            ('model', '=', 'hr.payroll.structure'),
        ]).mapped('res_id')
        return self.env['hr.payroll.structure'].browse(ids)

    def action_payslip_done(self):
        # กันกด "Create Draft Entry" ก่อน import: สลิปโครงสร้าง Legacy ที่ยังไม่มีรายการจากไฟล์/BPlus
        # จะได้ยอด 0 หรือยอดค้างจากที่กรอกมือ แล้วลงบัญชีผิดทั้งก้อน
        legacy = self._legacy_structures()
        not_imported = self.filtered(
            lambda s: s.struct_id in legacy and not s.input_line_ids.filtered('is_imported'))
        if not_imported:
            names = '\n'.join('- %s' % n for n in not_imported[:15].mapped('employee_id.name'))
            more = len(not_imported) - 15
            if more > 0:
                names += '\n' + _('... และอีก %s คน', more)
            raise UserError(_(
                "ยังไม่ได้นำเข้ายอดเงินเดือน %(count)s สลิป จึงยังสร้างรายการบัญชีไม่ได้\n"
                "กรุณากด \"Import Inputs (Excel)\" บน Payslip Batch แล้วดึงจาก Business Plus ก่อน\n\n%(names)s",
                count=len(not_imported), names=names))
        return super().action_payslip_done()

    def _action_create_account_move(self):
        # สลิปโครงสร้าง Legacy: แยกใบสำคัญ 1 ใบต่อสาขา (Analytic บนสัญญาจ้าง) — บัญชีขอให้แยกใบรายสาขา
        # ทำของเราก่อน (ได้ move_id แล้ว) จากนั้น super จะกรอง not slip.move_id เหลือเฉพาะสลิปโครงสร้างอื่น
        all_payslips = self
        for run in self.payslip_run_id:
            if run._are_payslips_ready():
                all_payslips |= run.slip_ids
        legacy_structs = self._legacy_structures()
        legacy = all_payslips.filtered(
            lambda s: s.state == 'done' and not s.move_id and s.struct_id in legacy_structs)
        if legacy:
            legacy._create_branch_account_moves()
        return super()._action_create_account_move()

    def _az_net_accounts(self):
        """บัญชีค่าจ้างค้างจ่าย = บัญชีของ rule NET ในโครงสร้างของสลิป"""
        rules = self.struct_id.rule_ids.filtered(lambda r: r.code == 'NET')
        return rules.account_credit | rules.account_debit

    def _az_slip_lines(self, date):
        """บรรทัดบัญชีของสลิปใบเดียว (ไม่รวมกับใบอื่น) + แยกค่าจ้างค้างจ่ายตามวิธีจ่ายเงินของพนักงาน

        ชื่อบรรทัดต่อท้าย (เงินสด)/(โอนธนาคาร) ให้ใบสำคัญแยกเป็น 2 บรรทัด ถ้าบัญชีตั้งรหัสบัญชีไว้ที่
        System Parameter import_payslip_inputs.cash_net_account (เงินสด) / import_payslip_inputs.bank_net_account
        (โอนธนาคาร, 3.12.0) บรรทัดนั้นจะลงบัญชีที่ตั้งแทนบัญชีค่าจ้างค้างจ่าย -- ไม่ตั้ง = ลงค้างจ่ายตามเดิม
        """
        self.ensure_one()
        lines = self._prepare_slip_lines(date, [])
        net_accounts = self._az_net_accounts()
        cash = self.employee_id.sudo().az_payment_method == 'cash'
        param = 'import_payslip_inputs.cash_net_account' if cash else 'import_payslip_inputs.bank_net_account'
        pay_account = False
        code = self.env['ir.config_parameter'].sudo().get_param(param)
        if code and code.strip():
            pay_account = self.env['account.account'].sudo().search(
                [('code', '=', code.strip()), ('company_ids', 'in', self.company_id.id)], limit=1)
            if not pay_account:
                raise UserError(_("ไม่พบบัญชีรหัส %(code)s ที่ตั้งไว้ใน System Parameter %(param)s",
                                  code=code, param=param))
        for line in lines:
            if line['account_id'] in net_accounts.ids and line['credit']:
                line['name'] = '%s (%s)' % (line['name'], _('เงินสด') if cash else _('โอนธนาคาร'))
                if pay_account:
                    line['account_id'] = pay_account.id
        return lines

    def _az_accounting_date(self):
        """วันที่ลงบัญชีเงินเดือน = วันที่ 30 ของเดือนที่งวดสิ้นสุด (ก.พ. = วันสิ้นเดือน) ตามที่บัญชีกำหนด

        ไม่ใช้ slip.date เพราะช่องนั้นถูกเขียนทับตอนลงบัญชีรอบก่อน ยกเลิกแล้วลงใหม่จะติดวันเก่าไปด้วย
        """
        self.ensure_one()
        last = fields.Date.end_of(self.date_to, 'month')
        return last.replace(day=min(30, last.day))

    def _az_region_branch_analytics(self):
        """กอง Analytic ของสาขาที่ผู้จัดการภาคคนนี้ดูแล ว่าง = ไม่ต้องแบ่ง

        ถ้าตั้ง "แบ่งเงินเดือนลงสาขา" ไว้ที่พนักงาน (az_payroll_split_analytic_ids) ใช้ตามนั้นเลย

        ดูจากผังองค์กร: แผนก "ภาค n" ที่พนักงานคนนี้เป็น manager_id และสาขาใต้ภาคนั้น คนรักษาการเป็นระเบียน
        แทนตัวที่ไม่มีสัญญา/สลิป ("ภวัต สวัสดิวร (รักษาการผู้จัดการภาค)") จึงไม่ถูกแบ่ง เงินเดือนลงที่ตำแหน่งหลักเหมือนเดิม
        """
        self.ensure_one()
        Analytic = self.env['account.analytic.account'].sudo()
        # 3.9.0: บัญชีกำหนดสาขาไว้ที่พนักงานเอง ใช้อันนั้นก่อนผังองค์กร
        manual = self.employee_id.sudo().az_payroll_split_analytic_ids
        if manual:
            return manual.sorted(lambda a: re.sub(r'^\d+\s+', '', a.code or '') or a.name or '')
        branches = self.env['hr.department'].sudo().search(
            [('manager_id', '=', self.employee_id.id), ('name', '=like', 'ภาค%')]).child_ids
        if not branches:
            return Analytic
        # รหัสกองบางสาขามีเลขลำดับนำหน้า ("2 BPD") จับคู่ด้วยรหัสสาขาล้วน
        by_code = defaultdict(lambda: Analytic)
        for analytic in Analytic.search([('code', '!=', False), ('company_id', 'in', (False, self.company_id.id))]):
            by_code[re.sub(r'^\d+\s+', '', analytic.code).strip().upper()] |= analytic
        result, problems = Analytic, []
        for branch in branches.sorted('name'):
            code = re.sub(r'^สาขา\s*', '', branch.name or '').strip().upper()
            found = by_code[code]
            if len(found) == 1:
                result |= found
            else:
                problems.append(_('%(branch)s (พบกอง Analytic %(count)s กอง)', branch=branch.name, count=len(found)))
        if problems:
            raise UserError(_(
                "แบ่งเงินเดือนผู้จัดการภาค %(who)s ไม่ได้ ต้องมีกอง Analytic ที่รหัสตรงกับสาขา สาขาละ 1 กอง:\n%(list)s",
                who=self.employee_id.name, list='\n'.join(problems)))
        return result

    def _az_pay_account_ids(self):
        """บัญชีของบรรทัดเงินได้สุทธิ (NET): ค่าจ้างค้างจ่ายใน rule NET + บัญชีเงินสด/ธนาคารที่ตั้งใน System Parameter"""
        Account = self.env['account.account'].sudo()
        ids = set(self.mapped('struct_id').rule_ids.filtered(lambda r: r.code == 'NET')
                  .mapped(lambda r: r.account_credit | r.account_debit).ids)
        for key in ('import_payslip_inputs.cash_net_account', 'import_payslip_inputs.bank_net_account'):
            code = (self.env['ir.config_parameter'].sudo().get_param(key) or '').strip()
            if code:
                ids |= set(Account.search([('code', '=', code), ('company_ids', 'in', self.mapped('company_id').ids)]).ids)
        return ids

    @staticmethod
    def _az_net_off_pay_lines(lines, pay_ids, round_):
        """3.14.1: บรรทัด NET ฝั่ง Dr กับ Cr ในใบเดียวกัน (บัญชี/ชื่อ/คู่ค้า/Analytic เดียวกัน) หักกลบเหลือบรรทัดเดียว

        Dr NET เกิดจากใบต้นสังกัดของผู้จัดการภาค (รายการหักเต็มจำนวน > ส่วนแบ่ง 1/n) ถ้าปล่อยไว้
        บัญชีธนาคารจะมี Dr ที่ไม่มีเงินเข้าจริง ยอดรวมทุกบัญชีไม่เปลี่ยน
        """
        def same(a, b):
            return (a['name'] == b['name'] and a['account_id'] == b['account_id']
                    and a.get('partner_id') == b.get('partner_id')
                    and {str(k): v for k, v in (a.get('analytic_distribution') or {}).items()}
                    == {str(k): v for k, v in (b.get('analytic_distribution') or {}).items()})

        result = []
        for line in lines:
            target = line['account_id'] in pay_ids and next(
                (t for t in result if t['account_id'] in pay_ids and same(t, line)), None)
            if target:
                balance = round_(target['debit'] - target['credit'] + line['debit'] - line['credit'])
                target['debit'] = max(balance, 0.0)
                target['credit'] = max(-balance, 0.0)
            else:
                result.append(line)
        return [line for line in result if line['debit'] or line['credit']]

    def _az_split_lines(self, date, analytics):
        """บรรทัดบัญชีของสลิปนี้ แบ่งตาม analytics คืน {analytic: [line vals]}

        แบ่งเท่ากัน: บรรทัดค่าใช้จ่าย (บัญชีกลุ่ม expense: เงินเดือน สวัสดิการ ปกส.นายจ้าง และรายการหักที่ลดค่าใช้จ่าย
        เช่น หักมาสาย) + ประกันสังคม (3.14.0) ส่วนบรรทัดงบดุล/รายได้อื่น (ภาษี กยศ เงินกู้ เงินเบิก เงินค้ำ
        ดอกเบี้ยรับ ...) ไม่แบ่ง ลงเต็มจำนวนบรรทัดเดียวที่สาขาต้นสังกัด (Analytic ในสัญญาจ้าง) ถ้าต้นสังกัด
        ไม่อยู่ในสาขาที่แบ่ง ลงที่สาขาแรก (ตามชีตบัญชี เช่น ผู้จัดการสัญญา H.O. -> สาขาแรกของภาค)
        บรรทัดค่าจ้างค้างจ่าย (NET) เป็นตัวทำให้แต่ละใบลงตัว: สาขาที่แบ่ง Cr NET เท่าส่วนค่าใช้จ่าย,
        ต้นสังกัด Dr NET เท่ารายการที่ไม่แบ่ง รวมทุกใบ = NET ของสลิปพอดี
        ปัดเศษทีละบรรทัด สาขาสุดท้ายรับยอดที่เหลือ จึงเท่าสลิปพอดีทุกบัญชี ไม่เกิดบรรทัด Adjustment Entry
        """
        self.ensure_one()
        round_ = self.company_id.currency_id.round
        Account = self.env['account.account'].sudo()
        base = self._az_slip_lines(date)
        own_analytic = self.contract_id.analytic_account_id
        own = own_analytic.id
        pay_ids = self._az_pay_account_ids()
        net_lines = [line for line in base if line['account_id'] in pay_ids]
        if len(net_lines) != 1:
            raise UserError(_("แบ่งเงินเดือนผู้จัดการภาค %(who)s ไม่ได้: หาบรรทัดค่าจ้างค้างจ่ายได้ %(n)s บรรทัด (ต้องมี 1)",
                              who=self.employee_id.name, n=len(net_lines)))
        net_line = net_lines[0]
        groups = {line['account_id']: Account.browse(line['account_id']).internal_group for line in base}
        # 3.14.0: ประกันสังคม (ส่วนลูกจ้าง+นายจ้าง) แบ่งตามสาขาเหมือนค่าใช้จ่าย ตามชีตบัญชี
        # และ Dr ปกส.นายจ้าง = Cr ปกส.ค้างจ่าย ในใบเดียวกัน -- ภาษี กยศ เงินกู้ เงินเบิก เงินค้ำ รายได้อื่น ไม่แบ่ง
        shared_rules = self.struct_id.rule_ids.filtered(lambda r: r.code in ('SSO', 'SSO_EMPLOYER'))
        shared_ids = set((shared_rules.mapped('account_debit') | shared_rules.mapped('account_credit')).ids)

        def shared(line):
            return groups[line['account_id']] == 'expense' or line['account_id'] in shared_ids

        split = [line for line in base if line is not net_line and shared(line)]
        whole = [line for line in base if line is not net_line and not shared(line)]

        def with_net(lines, analytic_id):
            """เติมบรรทัด NET ให้กองบรรทัดนี้ลงตัว (ค่าจ้างค้างจ่ายฝั่ง Cr หรือ Dr แล้วแต่ยอด)"""
            balance = round_(sum(l['debit'] for l in lines) - sum(l['credit'] for l in lines))
            if balance:
                lines.append(dict(net_line, debit=max(-balance, 0.0), credit=max(balance, 0.0),
                                  analytic_distribution={analytic_id: 100} if analytic_id else net_line['analytic_distribution']))
            return [l for l in lines if l['debit'] or l['credit']]

        def baht(amount):
            """3.14.0: ส่วนแบ่งปัดเป็นบาทเต็ม เศษต่ำกว่า 0.50 ปัดลง ตั้งแต่ 0.50 ขึ้นไปปัดขึ้น
            สาขาสุดท้ายรับยอดที่เหลือ (รวมสตางค์ที่มีอยู่เดิมในสลิป) ยอดรวมทุกสาขาจึงเท่าสลิปพอดี"""
            return float_round(amount, precision_digits=0, rounding_method='HALF-UP')

        left = [[line['debit'], line['credit']] for line in split]
        # สาขาที่รับเศษปัดอยู่ท้ายสุด (ตามที่ตั้งในหน้าพนักงาน ให้ตรงชีตบัญชี)
        remainder = self.employee_id.sudo().az_payroll_remainder_analytic_id
        if remainder and remainder in analytics and analytics[-1] != remainder:
            analytics = (analytics - remainder) | remainder
        count = len(analytics)
        parts = {}
        for position, analytic in enumerate(analytics):
            last = position == count - 1
            lines = []
            for index, line in enumerate(split):
                keep = line['analytic_distribution'] and own not in line['analytic_distribution']
                lines.append(dict(
                    line,
                    debit=round_(left[index][0]) if last else baht(line['debit'] / count),
                    credit=round_(left[index][1]) if last else baht(line['credit'] / count),
                    analytic_distribution=line['analytic_distribution'] if keep else {analytic.id: 100},
                ))
            for index, line in enumerate(lines):
                left[index][0] -= line['debit']
                left[index][1] -= line['credit']
            parts[analytic] = lines
        # รายการที่ไม่แบ่ง: ลงที่ต้นสังกัดถ้าอยู่ในสาขาที่แบ่ง ไม่งั้นสาขาแรก (ตามชีตบัญชี) -- อยู่ในใบเดียวกับส่วนแบ่ง
        # ของสาขานั้น NET หักกลบเป็นบรรทัดเดียว และใช้ Analytic ของสาขานั้น
        home = own_analytic if own_analytic in analytics else analytics[0]
        parts[home] = parts[home] + [
            dict(line, analytic_distribution=line['analytic_distribution']
                 if line['analytic_distribution'] and own not in line['analytic_distribution'] else {home.id: 100})
            for line in whole]
        return {analytic: with_net(lines, analytic.id) for analytic, lines in parts.items()}

    @staticmethod
    def _az_merge_lines(target, lines):
        keys = ('name', 'account_id', 'partner_id', 'analytic_distribution')
        for line in lines:
            same = next((t for t in target if all(t[k] == line[k] for k in keys)
                         and bool(t['debit']) == bool(line['debit'])), None)
            if same:
                same['debit'] += line['debit']
                same['credit'] += line['credit']
            else:
                target.append(line)

    def _create_branch_account_moves(self):
        """ดัดแปลงจาก hr_payroll_account _action_create_account_move: จัดกลุ่ม (สมุดรายวัน, เดือน, สาขา)
        แทน (สมุดรายวัน, เดือน) — ยอดในแต่ละใบลงตัวเองเพราะทุกบรรทัดของสลิปถือ Analytic สาขาเดียวกัน"""
        precision = self.env['decimal.precision'].precision_get('Payroll')
        if any(not structure.journal_id for structure in self.mapped('struct_id')):
            raise UserError(_('One of the payroll structures has no account journal defined on it.'))

        groups = defaultdict(lambda: self.env['hr.payslip'])
        shares = {}  # (กลุ่ม, สลิป) -> บรรทัดส่วนแบ่งของผู้จัดการภาคในใบนั้น
        for slip in self:
            date = slip._az_accounting_date()
            analytics = slip._az_region_branch_analytics()
            if analytics:
                for analytic, lines in slip._az_split_lines(date, analytics).items():
                    key = (slip.struct_id.journal_id.id, date, analytic)
                    groups[key] |= slip
                    label = _(' (แบ่งเท่ากัน 1/%s)', len(analytics)) if analytic in analytics \
                        else _(' (รายการหัก/งบดุล เต็มจำนวน ไม่แบ่ง)')
                    shares[(key, slip)] = (lines, label)
            else:
                groups[(slip.struct_id.journal_id.id, date, slip.contract_id.analytic_account_id)] |= slip

        def sort_key(key):
            branch = key[2]
            return (key[0], key[1], re.sub(r'^\d+\s+', '', branch.code or '') or branch.name or '')

        account_move_vals = []
        slips_date_tuples = []
        for key in sorted(groups, key=sort_key):
            journal_id, date, branch = key
            slips = groups[key]
            month = fields.Date.end_of(slips[0].date_to, 'month').strftime('%B %Y')
            # รหัส analytic บางกลุ่มบัญชีใส่เลขลำดับนำหน้า ("1 ATP", "2 HTR") — ชื่อใบสำคัญใช้แค่รหัสสาขา
            branch_label = re.sub(r'^\d+\s+', '', branch.code or '') or branch.name or _('ไม่ระบุสาขา')
            move_dict = {
                'narration': '',
                'ref': '%s - %s' % (month, branch_label),
                'journal_id': journal_id,
                'date': date,
            }
            line_ids = []
            for slip in slips:
                share = shares.get((key, slip))
                label = share[1] if share else ''
                move_dict['narration'] += plaintext2html('%s - %s%s' % (slip.number or '', slip.employee_id.name or '', label))
                move_dict['narration'] += Markup('<br/>')
                if share:
                    self._az_merge_lines(line_ids, share[0])
                else:
                    self._az_merge_lines(line_ids, slip._az_slip_lines(date))
            if any(share_key[0] == key for share_key in shares):
                line_ids = self._az_net_off_pay_lines(
                    line_ids, slips._az_pay_account_ids(), slips[0].company_id.currency_id.round)

            debit_sum = sum(line['debit'] for line in line_ids)
            credit_sum = sum(line['credit'] for line in line_ids)
            if float_compare(credit_sum, debit_sum, precision_digits=precision) == -1:
                slips[-1]._prepare_adjust_line(line_ids, 'credit', debit_sum, credit_sum, date)
            elif float_compare(debit_sum, credit_sum, precision_digits=precision) == -1:
                slips[-1]._prepare_adjust_line(line_ids, 'debit', debit_sum, credit_sum, date)

            move_dict['line_ids'] = [(0, 0, line_vals) for line_vals in line_ids]
            account_move_vals.append(move_dict)
            slips_date_tuples.append((slips, date, key))

        moves = self._create_account_move(account_move_vals)
        for move, (slips, date, key) in zip(moves, slips_date_tuples):
            slips.write({'move_id': move.id, 'date': date})
            slips.filtered(lambda slip, key=key: (key, slip) in shares).write({'az_split_move_ids': [(4, move.id)]})
            # Batch เก็บได้ใบเดียว (ปุ่ม Journal Entry) — ใส่ใบแรก, action_open_move ของ Batch เปิดครบทุกใบ
            slips.payslip_run_id.filtered(lambda r: not r.move_id).write({'move_id': move.id})
        return moves


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    def action_open_move(self):
        moves = self.slip_ids.move_id | self.slip_ids.az_split_move_ids
        if len(moves) <= 1:
            return super().action_open_move()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Journal Entries'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', moves.ids)],
        }
