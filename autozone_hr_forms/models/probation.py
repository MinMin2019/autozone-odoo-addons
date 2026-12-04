"""ติดตามทดลองงาน 30-60-90 วัน (ทดลองงาน 119 วัน)

กติกาจาก HR (2026-11-16), เริ่มนับวันเริ่มงาน = วันที่ 1 (D):
- ประเมิน 3 ครั้ง: ครั้งที่ 1 = D+29 (ครบ 30 วัน), 2 = D+59 (60 วัน), 3 = D+88
  ครั้งที่ 3 ตั้งตามตัวอย่างของ HR (22 ต.ค. -> 18 ม.ค.) = วันสุดท้ายที่แจ้ง "ไม่ผ่าน" ล่วงหน้า 30 วันแล้ว
  ยังมีผลภายใน 119 วัน (D+118)
  + ครั้งที่ 4 = D+118 (ครบ 119 วัน) ประเมินสรุปก่อนบรรจุ (HR เพิ่ม 2026-11-17)
- ทุกรอบมีหัวข้อพิจารณา 10 ข้อ ข้อละ 1-5 คะแนน (เต็ม 50) — CRITERIA
- ทดลองงานสิ้นสุด D+118 ; ไม่มีผลใด ๆ = พ้นทดลองงาน บรรจุอัตโนมัติ D+119
- แจ้งเตือนผู้ประเมินล่วงหน้า 15 วันก่อนครบแต่ละครั้ง
- วันแรก: ส่งตารางประเมินให้ผู้จัดการ (สังกัด) สำเนาผู้จัดการภาคและพนักงานธุรการของสาขา
- ผลแต่ละครั้ง: ผู้จัดการแจ้งพนักงาน พนักงานเซ็นรับทราบ ส่งกลับ HR บันทึก
- ผ่านครบ: ใบ "ผ่านทดลองงาน" (hr.personnel.change) ให้สายงาน (COO/CBO) อนุมัติปรับเงิน -> HR/Payroll บันทึก
- ไม่ผ่าน: ต้องแจ้งพนักงานล่วงหน้าอย่างน้อย 30 วัน (1 งวดเงินเดือน) และต้องมีผลภายในวันสิ้นสุดทดลองงาน
"""
from datetime import timedelta

from markupsafe import Markup

from odoo import _, api, fields, models
from odoo.exceptions import UserError

ROUNDS = [(1, 29, "ครั้งที่ 1 (30 วัน)"), (2, 59, "ครั้งที่ 2 (60 วัน)"), (3, 88, "ครั้งที่ 3 (90 วัน)"),
          # HR 17 พ.ย. 2569: ประเมินครั้งสุดท้ายตอนครบ 119 วัน (D+118 = วันครบทดลองงาน)
          # ผล "ไม่ผ่าน" รอบนี้แจ้งล่วงหน้า 30 วันไม่ทันแล้ว — การไม่ผ่านต้องตัดสินภายในครั้งที่ 3
          (4, 118, "ครั้งที่ 4 (119 วัน)")]
# หัวข้อประเมินแต่ละรอบ ข้อละ 1-5 คะแนน (เต็ม 50) — ใบประเมินผ่านทดลองงานของ HR
CRITERIA = [
    "ความรู้ ความเข้าใจ และความชำนาญในงานที่รับผิดชอบ",
    "ความเรียบร้อยถูกต้อง และรวดเร็ว ในงานที่รับผิดชอบ",
    "ความกระตือรือร้น และความรับผิดชอบเพื่อให้เสร็จตามเป้าหมาย",
    "ความระมัดระวังในการป้องกันความเสียหายในการปฏิบัติงาน",
    "มนุษยสัมพันธ์และความร่วมมือช่วยเหลือในการทำงานร่วมกับผู้อื่น",
    "การปฏิบัติตามคำสั่งของผู้บังคับบัญชา และกฎระเบียบของบริษัทฯ",
    "ความสามารถในการตัดสินใจแก้ไขปัญหาในงานที่รับผิดชอบ",
    "การดูแลรักษาอุปกรณ์เครื่องมือเครื่องใช้ของบริษัทฯ ให้อยู่ในสภาพดี",
    "ความกล้าในการแสดงออกเพื่อแสดงความคิดเห็น",
    "ความคิดริเริ่มเพื่อพัฒนาปรับปรุงงานในหน้าที่ให้มีประสิทธิภาพขึ้น",
]
SCORES = [(str(i), str(i)) for i in range(1, 6)]
REMIND_DAYS = 15
NOTICE_DAYS = 30
RESULTS = [("pass", "ผ่าน"), ("follow", "ติดตามต่อ"), ("fail", "ไม่ผ่าน")]


class HrProbation(models.Model):
    _name = "hr.probation"
    _description = "ติดตามทดลองงาน"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_start desc, id desc"
    _rec_name = "employee_id"

    employee_id = fields.Many2one("hr.employee", string="พนักงาน", required=True, tracking=True, index=True)
    registration_number = fields.Char(related="employee_id.registration_number", string="รหัสพนักงาน")
    job_id = fields.Many2one(related="employee_id.job_id", string="ตำแหน่ง")
    department_id = fields.Many2one(related="employee_id.department_id", string="แผนก/สาขา", store=True)
    contract_id = fields.Many2one("hr.contract", string="สัญญา")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)
    date_start = fields.Date(string="วันเริ่มงาน", required=True, tracking=True)
    probation_days = fields.Integer(string="ทดลองงาน (วัน)", default=119, required=True)
    date_end = fields.Date(string="ครบทดลองงาน", compute="_compute_dates", store=True)
    date_confirm = fields.Date(string="บรรจุอัตโนมัติวันที่", compute="_compute_dates", store=True,
                               help="ไม่มีผลใด ๆ ภายในวันครบทดลองงาน = พ้นทดลองงานตามกฎหมาย")
    date_fail_notice_by = fields.Date(string="แจ้งไม่ผ่านได้ถึงวันที่", compute="_compute_dates", store=True,
                                      help="ต้องแจ้งล่วงหน้าอย่างน้อย 30 วัน และมีผลภายในวันครบทดลองงาน")
    manager_user_id = fields.Many2one("res.users", string="ผู้ประเมิน (สังกัด)", tracking=True)
    regional_user_id = fields.Many2one("res.users", string="ผู้จัดการภาค (สำเนา)")
    admin_user_ids = fields.Many2many("res.users", "hr_probation_admin_rel", "probation_id", "user_id",
                                      string="ธุรการ (สำเนา)")
    hr_user_id = fields.Many2one("res.users", string="HR ผู้ดูแล")
    state = fields.Selection([("running", "อยู่ระหว่างทดลองงาน"), ("passed", "ผ่านทดลองงาน"),
                              ("auto", "พ้นทดลองงาน (ครบกำหนด)"), ("failed", "ไม่ผ่านทดลองงาน"),
                              ("cancel", "ยกเลิก")], default="running", tracking=True, required=True)
    round_ids = fields.One2many("hr.probation.round", "probation_id", string="รอบประเมิน")
    ojt_ids = fields.One2many("hr.ojt.evaluation", "probation_id", string="หัวข้อ OJT (FM-HR-12)")
    personnel_change_id = fields.Many2one("hr.personnel.change", string="ใบผ่านทดลองงาน", readonly=True, copy=False)
    fail_notice_date = fields.Date(string="แจ้งพนักงานว่าไม่ผ่านวันที่", tracking=True, copy=False)
    fail_effective_date = fields.Date(string="ไม่ผ่านมีผลวันที่", tracking=True, copy=False)
    next_round_id = fields.Many2one("hr.probation.round", compute="_compute_next_round", string="ครั้งถัดไป")
    next_due = fields.Date(compute="_compute_next_round", string="ครบกำหนดครั้งถัดไป")
    is_my_turn = fields.Boolean(compute="_compute_is_my_turn", search="_search_is_my_turn")

    _sql_constraints = [("employee_start_uniq", "unique(employee_id, date_start)",
                         "พนักงานคนนี้มีรายการทดลองงานของวันเริ่มงานนี้แล้ว")]

    @api.depends("date_start", "probation_days")
    def _compute_dates(self):
        for rec in self:
            if rec.date_start and rec.probation_days:
                rec.date_end = rec.date_start + timedelta(days=rec.probation_days - 1)
                rec.date_confirm = rec.date_end + timedelta(days=1)
                rec.date_fail_notice_by = rec.date_end - timedelta(days=NOTICE_DAYS)
            else:
                rec.date_end = rec.date_confirm = rec.date_fail_notice_by = False

    def _compute_next_round(self):
        for rec in self:
            rec.next_round_id = rec.round_ids.filtered(lambda r: r.state != "done").sorted("sequence")[:1]
            rec.next_due = rec.next_round_id.date_due

    def _compute_is_my_turn(self):
        for rec in self:
            rec.is_my_turn = rec.state == "running" and rec.manager_user_id == self.env.user and bool(rec.next_round_id)

    def _search_is_my_turn(self, operator, value):
        mine = [("state", "=", "running"), ("manager_user_id", "=", self.env.uid),
                ("round_ids.state", "!=", "done")]
        return mine if (operator == "=") == bool(value) else ["!", "&", "&"] + mine

    # ------------------------------------------------------------ ผู้เกี่ยวข้อง
    @api.model
    def _az_people(self, employee):
        """(ผู้ประเมิน, ผู้จัดการภาค, ธุรการสาขา) เป็น users — ข้ามคนที่ไม่มี login ขึ้นไปหาคนถัดไป"""
        A = self.env["autozone.manpower.approver"]
        employee = employee.sudo()
        dept = employee.department_id
        chain = []
        if employee.parent_id and employee.parent_id != employee:
            chain.append(employee.parent_id)
        d = dept
        while d:
            if d.manager_id and d.manager_id != employee:
                chain.append(d.manager_id)
            d = d.parent_id
        manager = next((u for u in (A._user_of(e) for e in chain) if u), self.env["res.users"])
        regional = self.env["res.users"]
        d = dept
        while d:
            if (d.name or "").startswith("ภาค"):
                regional = A._user_of(d.manager_id)
                break
            d = d.parent_id
        admins = self.env["hr.employee"].sudo().search([
            ("department_id", "=", dept.id), ("id", "!=", employee.id), ("job_id.name", "ilike", "ธุรการ")]).user_id
        return manager, regional, admins

    @api.model_create_multi
    def create(self, vals_list):
        recs = super().create(vals_list)
        for rec in recs:
            rec._az_ensure_rounds()
            if not rec.manager_user_id:
                manager, regional, admins = self._az_people(rec.employee_id)
                rec.write({"manager_user_id": manager.id, "regional_user_id": regional.id,
                           "admin_user_ids": [(6, 0, admins.ids)]})
            if not rec.hr_user_id:
                rec.hr_user_id = self.env["autozone.manpower.approver"].hr_people("hr.group_hr_user")[:1]
        return recs

    def _az_ensure_rounds(self):
        """เติมรอบที่ยังไม่มี (เช่น ครั้งที่ 4 ของใบเก่า) และหัวข้อคะแนนของทุกรอบ — รันซ้ำได้
        คืน (จำนวนรอบที่เพิ่ม, จำนวนรอบที่เติมหัวข้อคะแนน)"""
        added = scored = 0
        for rec in self.sudo():
            if not rec.date_start:
                continue
            have = set(rec.round_ids.mapped("sequence"))
            new = [(0, 0, {"sequence": seq, "name": label,
                           "date_due": rec.date_start + timedelta(days=offset),
                           "date_remind": rec.date_start + timedelta(days=offset - REMIND_DAYS)})
                   for seq, offset, label in ROUNDS if seq not in have]
            if new:
                rec.round_ids = new
                added += len(new)
            for rnd in rec.round_ids.filtered(lambda r: not r.score_ids):
                rnd.score_ids = [(0, 0, {"sequence": i, "name": name}) for i, name in enumerate(CRITERIA, 1)]
                scored += 1
        return added, scored

    @api.model
    def _az_refresh_people(self):
        """ผังเปลี่ยน (รักษาการ/ปิดรักษาการ): คำนวณผู้ประเมิน/ผู้จัดการภาค/ธุรการใหม่ของใบที่ยังเปิด
        งานเตือนที่ค้างกับผู้ประเมินคนเดิมย้ายไปคนใหม่ (ไม่ส่งอีเมลทีละใบ)"""
        Act = self.env["mail.activity"].sudo().with_context(mail_activity_quick_update=True)
        changed = 0
        for p in self.sudo().search([("state", "in", ["running", "auto"])]):
            manager, regional, admins = p._az_people(p.employee_id)
            old = p.manager_user_id
            if manager == old and regional == p.regional_user_id and set(admins.ids) == set(p.admin_user_ids.ids):
                continue
            if manager and old and manager != old:
                Act.search([("res_model", "=", "hr.probation"), ("res_id", "=", p.id),
                            ("user_id", "=", old.id)]).write({"user_id": manager.id})
            p.write({"manager_user_id": manager.id, "regional_user_id": regional.id,
                     "admin_user_ids": [(6, 0, admins.ids)]})
            changed += 1
        return changed

    def _az_todo(self, user, summary, note="", deadline=False):
        user = user or self.hr_user_id
        if user:
            self.env["autozone.manpower.approver"].notifiable(self).sudo().activity_schedule(
                "mail.mail_activity_data_todo", user_id=user.id, summary=summary, note=note,
                date_deadline=deadline or fields.Date.context_today(self))

    def _az_close(self, prefix, feedback):
        acts = self.sudo().activity_ids.filtered(lambda a: (a.summary or "").startswith(prefix))
        if acts:
            acts.action_feedback(feedback=feedback)

    def action_send_kickoff(self):
        """วันแรก: ส่งตารางประเมินให้ผู้จัดการ สำเนาผู้จัดการภาค + ธุรการ และให้ผู้จัดการกำหนดหัวข้อ OJT"""
        for rec in self:
            people = rec.manager_user_id | rec.regional_user_id | rec.admin_user_ids | rec.hr_user_id
            partners = people.filtered(lambda u: u.notification_type == "inbox" or u.partner_id.email).partner_id
            rec.message_subscribe(partner_ids=partners.ids)
            rows = Markup("").join(Markup("<li>%s: ภายใน %s (แจ้งเตือน %s)</li>") % (r.name, r.date_due, r.date_remind)
                                   for r in rec.round_ids.sorted("sequence"))
            body = Markup(
                "<p>พนักงานใหม่เริ่มทดลองงาน: <b>%(emp)s</b> ตำแหน่ง %(job)s เริ่มงาน %(start)s</p>"
                "<p>ผู้ประเมิน: %(mgr)s · ครบทดลองงาน %(end)s · ถ้าไม่ผ่าน ต้องแจ้งพนักงานภายใน %(notice)s</p>"
                "<ul>%(rows)s</ul><p>ผู้จัดการ: กำหนดหัวข้อสอนงาน OJT (FM-HR-12) ตามตำแหน่ง ในรายการทดลองงานนี้</p>"
            ) % {"emp": rec.employee_id.name, "job": rec.job_id.name or "", "start": rec.date_start,
                 "mgr": rec.manager_user_id.name or _("(ยังไม่มีผู้ประเมินที่มี login — HR กำหนดเอง)"),
                 "end": rec.date_end, "notice": rec.date_fail_notice_by, "rows": rows}
            rec.sudo().message_post(body=body,
                                    message_type="comment", subtype_xmlid="mail.mt_comment",
                                    partner_ids=partners.ids,
                                    author_id=self.env.ref("base.partner_root").id)
            rec._az_todo(rec.manager_user_id, _("กำหนดหัวข้อ OJT: %s", rec.employee_id.name),
                         _("ทดลองงาน %s ถึง %s", rec.date_start, rec.date_end),
                         deadline=rec.date_start + timedelta(days=3))
        return True

    # ------------------------------------------------------------ ไม่ผ่าน / ผ่าน
    def action_fail_notice(self):
        """บันทึกว่าแจ้งพนักงานแล้วว่าไม่ผ่าน: มีผลอย่างน้อย 30 วันหลังแจ้ง"""
        today = fields.Date.context_today(self)
        for rec in self:
            effective = today + timedelta(days=NOTICE_DAYS)
            late = effective > rec.date_end
            rec.write({"fail_notice_date": today, "fail_effective_date": effective, "state": "failed"})
            rec._az_close("", _("แจ้งไม่ผ่านทดลองงาน"))
            rec._message_log(body=_(
                "แจ้งพนักงานว่าไม่ผ่านทดลองงานวันที่ %(d)s มีผล %(e)s (ล่วงหน้า %(n)s วัน)%(warn)s",
                d=today, e=effective, n=NOTICE_DAYS,
                warn=_(" · ⚠ เกินวันครบทดลองงาน %s: พนักงานพ้นทดลองงานแล้วตามกฎหมาย ปรึกษาฝ่ายกฎหมาย/ผู้บริหารก่อน",
                       rec.date_end) if late else ""))
        return True

    def action_request_pass(self):
        """ผ่านครบ 3 ครั้ง -> ใบผ่านทดลองงาน (สายงาน/COO/CBO อนุมัติปรับเงิน, HR บันทึก)"""
        self.ensure_one()
        if not self.personnel_change_id:
            reason = _("ผ่านการประเมินทดลองงาน 30-60-90 วัน (เริ่มงาน %(s)s ครบทดลองงาน %(e)s)",
                       s=self.date_start, e=self.date_end)
            vals = {"request_type": "probation", "employee_id": self.employee_id.id,
                    "date_effective": self.date_confirm}
            # ค่าจ้างผ่านทดลองงานที่ตกลงไว้ตอนอนุมัติจ้าง (ใบสมัคร แท็บเงินเดือน FM-HR-04)
            applicant = self.env["hr.applicant"].sudo().with_context(active_test=False).search(
                [("employee_id", "=", self.employee_id.id)], order="id desc", limit=1)
            if applicant and applicant.az_salary_after_probation:
                unit = dict(applicant._fields["az_salary_after_unit"].selection).get(applicant.az_salary_after_unit, "")
                vals["new_wage"] = applicant.az_salary_after_probation
                reason += _(" · ค่าจ้างผ่านทดลองงานตามที่อนุมัติตอนจ้าง %(w)s บาท (%(u)s)",
                            w="{:,.2f}".format(applicant.az_salary_after_probation), u=unit)
            vals["reason"] = reason
            self.personnel_change_id = self.env["hr.personnel.change"].sudo().create(vals)
        return {"type": "ir.actions.act_window", "res_model": "hr.personnel.change",
                "res_id": self.personnel_change_id.id, "view_mode": "form", "target": "current"}

    def action_cancel(self):
        self.write({"state": "cancel"})
        self._az_close("", _("ยกเลิก"))
        return True

    # ------------------------------------------------------------ cron รายวัน
    @api.model
    def _cron_probation(self):
        today = fields.Date.context_today(self)
        Round = self.env["hr.probation.round"].sudo()
        for rnd in Round.search([("state", "=", "pending"), ("date_remind", "<=", today),
                                 ("probation_id.state", "=", "running")]):
            p = rnd.probation_id
            p._az_todo(p.manager_user_id, _("ประเมินทดลองงาน %(r)s: %(e)s", r=rnd.name, e=p.employee_id.name),
                       _("ส่งผลให้ HR ภายใน %(d)s · แจ้งผลให้พนักงานเซ็นรับทราบ", d=rnd.date_due),
                       deadline=rnd.date_due)
            rnd.state = "reminded"
        for rnd in Round.search([("state", "!=", "done"), ("date_due", "<", today), ("escalated", "=", False),
                                 ("probation_id.state", "=", "running")]):
            p = rnd.probation_id
            p._az_todo(p.hr_user_id, _("เลยกำหนดประเมินทดลองงาน %(r)s: %(e)s", r=rnd.name, e=p.employee_id.name),
                       _("ครบกำหนด %(d)s ยังไม่มีผล · ผู้ประเมิน %(m)s", d=rnd.date_due,
                         m=p.manager_user_id.name or "-"))
            rnd.escalated = True
        for p in self.sudo().search([("state", "=", "running"), ("date_end", "<", today)]):
            p.state = "auto"
            p._az_todo(p.hr_user_id, _("พ้นทดลองงาน (ครบ %(n)s วัน): %(e)s", n=p.probation_days, e=p.employee_id.name),
                       _("ไม่มีผลประเมินไม่ผ่านภายใน %(d)s = บรรจุอัตโนมัติ %(c)s · บันทึกการบรรจุ/สวัสดิการ",
                         d=p.date_end, c=p.date_confirm))


class HrProbationRound(models.Model):
    _name = "hr.probation.round"
    _description = "รอบประเมินทดลองงาน"
    _order = "probation_id, sequence"

    probation_id = fields.Many2one("hr.probation", required=True, ondelete="cascade", index=True)
    employee_id = fields.Many2one(related="probation_id.employee_id")
    sequence = fields.Integer(default=1)
    name = fields.Char(string="ครั้งที่", required=True)
    date_remind = fields.Date(string="แจ้งเตือนวันที่")
    date_due = fields.Date(string="ครบกำหนด", required=True)
    state = fields.Selection([("pending", "รอถึงกำหนด"), ("reminded", "แจ้งผู้ประเมินแล้ว"), ("done", "HR บันทึกแล้ว")],
                             default="pending", string="สถานะ")
    escalated = fields.Boolean(copy=False)
    result = fields.Selection(RESULTS, string="ผลประเมิน")
    comment = fields.Text(string="ความเห็นผู้ประเมิน / พัฒนาการ")
    evaluator_id = fields.Many2one("res.users", string="ผู้ประเมิน", readonly=True)
    eval_date = fields.Date(string="ประเมินวันที่", readonly=True)
    employee_ack = fields.Boolean(string="พนักงานเซ็นรับทราบ")
    hr_user_id = fields.Many2one("res.users", string="HR บันทึก", readonly=True)
    hr_date = fields.Date(string="HR บันทึกวันที่", readonly=True)
    overdue = fields.Boolean(compute="_compute_overdue")
    score_ids = fields.One2many("hr.probation.score", "round_id", string="หัวข้อประเมิน")
    score_total = fields.Integer(string="คะแนนรวม", compute="_compute_score", store=True)
    score_max = fields.Integer(string="คะแนนเต็ม", compute="_compute_score", store=True)
    score_done = fields.Boolean(string="ให้คะแนนครบ", compute="_compute_score", store=True)
    score_display = fields.Char(string="คะแนน", compute="_compute_score", store=True)

    @api.depends("score_ids.score")
    def _compute_score(self):
        for rnd in self:
            lines = rnd.score_ids
            rnd.score_total = sum(int(l.score) for l in lines if l.score)
            rnd.score_max = 5 * len(lines)
            rnd.score_done = bool(lines) and all(l.score for l in lines)
            filled = len(lines.filtered("score"))
            rnd.score_display = (("%s/%s" % (rnd.score_total, rnd.score_max)) if filled
                                 else "") + ("" if rnd.score_done or not filled else " (ยังไม่ครบ)")

    def _compute_overdue(self):
        today = fields.Date.context_today(self)
        for rnd in self:
            rnd.overdue = rnd.state != "done" and rnd.date_due and rnd.date_due < today

    def write(self, vals):
        if "result" in vals and vals["result"]:
            vals = dict(vals, evaluator_id=self.env.uid, eval_date=fields.Date.context_today(self))
        res = super().write(vals)
        if vals.get("result"):
            for rnd in self:
                p = rnd.probation_id
                p._az_close(_("ประเมินทดลองงาน %s", rnd.name), _("ประเมินแล้ว: %s", dict(RESULTS)[rnd.result]))
                p._message_log(body=_("%(r)s: %(res)s โดย %(who)s", r=rnd.name, res=dict(RESULTS)[rnd.result],
                                      who=self.env.user.name))
                if rnd.result == "fail":
                    p._az_todo(p.hr_user_id, _("ไม่ผ่านทดลองงาน: %s", p.employee_id.name),
                               _("ต้องแจ้งพนักงานล่วงหน้า 30 วัน ภายใน %s (ให้มีผลไม่เกินวันครบทดลองงาน %s)",
                                 p.date_fail_notice_by, p.date_end), deadline=p.date_fail_notice_by)
        return res

    def action_hr_record(self):
        for rnd in self:
            if not rnd.result:
                raise UserError(_("%s ยังไม่มีผลประเมิน", rnd.name))
            if rnd.score_ids and not rnd.score_done:
                raise UserError(_("%s ให้คะแนนยังไม่ครบทุกหัวข้อ", rnd.name))
            if not rnd.employee_ack:
                raise UserError(_("%s พนักงานยังไม่ได้เซ็นรับทราบ", rnd.name))
            rnd.write({"state": "done", "hr_user_id": self.env.uid, "hr_date": fields.Date.context_today(self)})
        return True


class HrProbationScore(models.Model):
    _name = "hr.probation.score"
    _description = "คะแนนหัวข้อประเมินทดลองงาน"
    _order = "round_id, sequence"

    round_id = fields.Many2one("hr.probation.round", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(string="ลำดับ")
    name = fields.Char(string="หัวข้อพิจารณา", required=True)
    score = fields.Selection(SCORES, string="คะแนน (เต็ม 5)")


class OjtEvaluation(models.Model):
    _inherit = "hr.ojt.evaluation"

    probation_id = fields.Many2one("hr.probation", string="ทดลองงาน", index=True)


class HrPersonnelChange(models.Model):
    _inherit = "hr.personnel.change"

    def write(self, vals):
        res = super().write(vals)
        if vals.get("state") == "done":
            done = self.filtered(lambda c: c.request_type == "probation")
            if done:
                self.env["hr.probation"].sudo().search([("personnel_change_id", "in", done.ids)]).write(
                    {"state": "passed"})
        return res


class HrApplicant(models.Model):
    _inherit = "hr.applicant"

    def _az_launch_new_hire_plan(self, employee):
        """FM-HR-29 ส่วน HR: งานรับเข้าระบบในกล่อง To-do ของ HR ผู้ดูแล (ครบกำหนดนับจากวันเริ่มงาน)"""
        self.ensure_one()
        plan = self.env.ref("autozone_hr_forms.plan_new_hire", raise_if_not_found=False)
        if not plan or not plan.active:
            return
        hr = self._az_hr_user()
        notifiable = self.env["autozone.manpower.approver"].notifiable(employee.sudo())
        done = set(employee.sudo().activity_ids.mapped("summary"))
        for template in plan.template_ids:
            if template.summary in done:   # กดซ้ำไม่สร้างซ้ำ
                continue
            responsible = template._determine_responsible(hr, employee)["responsible"] or hr
            if not responsible:
                continue
            notifiable.activity_schedule(
                activity_type_id=template.activity_type_id.id, summary=template.summary, note=template.note,
                user_id=responsible.id, date_deadline=template._get_date_deadline(self.az_start_date))
        employee.sudo()._message_log(body=_("เริ่มงาน: สร้างรายการรับเข้าระบบ \"%(plan)s\" ให้ %(hr)s",
                                            plan=plan.name, hr=hr.name or "-"))

    def action_az_start_work(self):
        res = super().action_az_start_work()
        Probation = self.env["hr.probation"].sudo()
        for applicant in self:
            employee = applicant.employee_id
            if not employee or not applicant.az_start_date:
                continue
            if Probation.search_count([("employee_id", "=", employee.id), ("date_start", "=", applicant.az_start_date)]):
                continue
            applicant._az_launch_new_hire_plan(employee)
            contract = self.env["hr.contract"].sudo().search([("employee_id", "=", employee.id)], limit=1)
            # HR ผู้ดูแลทดลองงาน = คนที่ตั้งใน Settings (Kanyarat) — เดิมใช้ HR ของใบสมัคร ได้คนอื่น
            owner = self.env["autozone.manpower.approver"].hr_people("hr.group_hr_user")[:1]
            Probation.create({"employee_id": employee.id, "contract_id": contract.id,
                              "date_start": applicant.az_start_date,
                              "hr_user_id": (owner or applicant._az_hr_user()).id,
                              "probation_days": contract.probation_days if contract and "probation_days" in contract._fields
                              and contract.probation_days else 119}).action_send_kickoff()
            # คนนี้มาแทนหัวหน้าที่ลาออกและมีผู้รักษาการอยู่ -> เตรียมปิดรักษาการ
            resignation = applicant.manpower_request_id.sudo().resignation_id \
                if "resignation_id" in applicant.manpower_request_id._fields else False
            if resignation and resignation.acting_state == "active":
                resignation.acting_end_employee_id = employee
                hr = self.env["autozone.manpower.approver"].hr_people("hr.group_hr_user")[:1]
                resignation._todo(hr, _("ปิดรักษาการ %(r)s: %(n)s เริ่มงานแล้ว", r=resignation.name, n=employee.name))
        return res
