# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    # คำนำหน้าชื่อ (นาย/นาง/นางสาว/Mr./Miss ฯลฯ) แยกจาก name เพื่อให้ avatar/การค้นหา
    # ใช้ชื่อจริง ส่วนเอกสารทางการประกอบเป็น "คำนำหน้า + ชื่อ" ได้
    # groups=hr_user: ฟิลด์ที่ไม่มีใน hr.employee.public ต้องจำกัดกลุ่ม ไม่งั้น user ไม่มีสิทธิ์ HR
    # อ่านช่องใดก็ตามของพนักงาน (เช่นชื่อในรายงาน) แล้ว prefetch ลากช่องนี้ไปด้วย → AccessError
    title_th = fields.Char(string='คำนำหน้า', tracking=True, groups='hr.group_hr_user')

    # DEPRECATED (3.4.1): ซ่อนจากฟอร์มแล้ว ใช้ hr.job.job_level ของ autozone_org_chart แทน
    # ห้ามลบฟิลด์จนกว่า HR ตรวจ 33 คนที่ระดับไม่ตรงตำแหน่งเสร็จ (ลบ = คอลัมน์หาย ข้อมูลหาย)
    # ระดับตำแหน่งตามโครงสร้างองค์กรใหม่ (G2-G5, S2-S4, SC, M1, P2, TM1-TM2)
    # เก็บเป็น Char เพราะโครงสร้างยังไม่ final
    job_level = fields.Char(string='ระดับตำแหน่ง (Job Level)', tracking=True, groups='hr.group_hr_user')

    # เพิ่มระดับวุฒิการศึกษาแบบไทยตามข้อมูลจริงของบริษัท
    # (แทรกก่อน Graduate เพื่อให้ dropdown เรียงจากต่ำไปสูง)
    certificate = fields.Selection(
        selection_add=[
            ('primary_3', 'ประถมศึกษาปีที่ 3 (ป.3)'),
            ('primary_6', 'ประถมศึกษาปีที่ 6 (ป.6)'),
            ('secondary_3', 'มัธยมศึกษาปีที่ 3 (ม.3)'),
            ('secondary_6', 'มัธยมศึกษาปีที่ 6 (ม.6)'),
            ('nfe', 'กศน. (การศึกษานอกระบบ)'),
            ('vocational_cert', 'ปวช.'),
            ('technical_cert', 'ปวท.'),
            ('high_vocational', 'ปวส.'),
            ('graduate',),
        ],
        ondelete={
            'primary_3': 'set null',
            'primary_6': 'set null',
            'secondary_3': 'set null',
            'secondary_6': 'set null',
            'nfe': 'set null',
            'vocational_cert': 'set null',
            'technical_cert': 'set null',
            'high_vocational': 'set null',
        },
    )

    # 3.9.0: บัญชีกำหนดเองว่าเงินเดือนคนนี้แบ่งเท่ากันลงสาขาไหนบ้าง (เช่น ผู้จัดการ AKT ดูแล AKT+AMU)
    # ใส่แล้วใช้แทนการหาจากผังองค์กร (แผนก "ภาค n") ว่าง = ใช้ผังองค์กรเหมือนเดิม
    az_payroll_split_analytic_ids = fields.Many2many(
        'account.analytic.account', 'hr_employee_az_payroll_split_rel', 'employee_id', 'analytic_id',
        string='แบ่งเงินเดือนลงสาขา', tracking=True, groups='hr_payroll.group_hr_payroll_user',
        help='ลงบัญชีเงินเดือนของพนักงานคนนี้แบ่งเท่ากันทุกสาขาที่เลือก (ใบสำคัญละสาขา) '
             'ว่าง = ผู้จัดการภาคแบ่งตามสาขาใต้แผนก "ภาค n" ในผังองค์กร คนอื่นลงสาขาตามสัญญาจ้าง')
    # 3.14.0: ปัดแบบชีตบัญชี -- ทุกสาขาปัดเป็นบาท สาขานี้รับเศษที่เหลือ (ว่าง = สาขาสุดท้ายตามรหัส)
    az_payroll_remainder_analytic_id = fields.Many2one(
        'account.analytic.account', string='สาขาที่รับเศษปัด', tracking=True,
        groups='hr_payroll.group_hr_payroll_user',
        help='ตอนแบ่งเงินเดือนผู้จัดการภาค ทุกสาขาปัดเป็นบาทเต็ม (เศษ .50 ขึ้นไปปัดขึ้น) แล้วสาขานี้รับยอดที่เหลือ '
             'ตั้งให้ตรงกับสาขาที่บัญชีให้รับเศษในชีต ว่าง = สาขาสุดท้ายตามรหัสสาขา')

    # 3.10.0: เงินเดือนจ่ายนอกระบบ (ไม่ผ่าน Odoo) -- Generate Payslips ไม่ดึงมา, Import ข้ามแถวของคนนี้พร้อมเตือน
    az_payroll_external = fields.Boolean(
        string='จ่ายเงินเดือนนอกระบบ', tracking=True, groups='hr_payroll.group_hr_payroll_user',
        help='ติ๊ก = เงินเดือนคนนี้ไม่จ่ายผ่าน Odoo: ไม่ถูกสร้างสลิปตอน Generate Payslips '
             'และแถวของคนนี้ในไฟล์ Business Plus จะถูกข้ามตอน Import (ไม่ฟ้อง error)')

    # 3.11.0: วิธีจ่ายเงินเดือน -- ใบสำคัญแยกบรรทัดค่าจ้างค้างจ่ายเป็น เงินสด / โอนธนาคาร ตามช่องนี้
    az_payment_method = fields.Selection(
        [('bank', 'โอนธนาคาร'), ('cash', 'เงินสด')], string='วิธีจ่ายเงินเดือน', default='bank',
        tracking=True, groups='hr_payroll.group_hr_payroll_user',
        help='ใบสำคัญเงินเดือนแยกบรรทัดค่าจ้างค้างจ่าย (NET) เป็น "เงินสด" กับ "โอนธนาคาร" ตามช่องนี้')

    @api.constrains('birthday', 'departure_date')
    def _check_az_gregorian_year(self):
        """กันพิมพ์ปี พ.ศ. ในช่องวันที่ (วันเกิด 2543 = อายุติดลบ, วันออก 2569 = ระบบนึกว่ายังไม่ออก)"""
        for employee in self:
            for name in ('birthday', 'departure_date'):
                value = employee[name]
                if value and value.year > 2400:
                    raise ValidationError(_(
                        "%(employee)s: ช่อง %(field)s ใส่ปี %(year)s ซึ่งเป็นปี พ.ศ.\n"
                        "ช่องวันที่ของ Odoo ใช้ปี ค.ศ. กรุณาใส่ %(fixed)s",
                        employee=employee.name, field=employee._fields[name].string,
                        year=value.year, fixed=value.year - 543))
