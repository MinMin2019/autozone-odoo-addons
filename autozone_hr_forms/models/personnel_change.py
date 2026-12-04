from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

TYPES = [("transfer", "ย้ายแผนก / สาขา"), ("position", "ปรับตำแหน่ง"), ("salary", "ปรับค่าจ้าง"),
         ("probation", "ผ่านทดลองงาน")]
STEPS = [("division", "ผู้จัดการฝ่าย (ต้นสังกัด)"), ("dest", "ผู้จัดการฝ่าย (ปลายทาง)"),
         ("line", "สายงาน / กรรมการ"), ("hr", "ฝ่ายบุคคล")]


class HrPersonnelChange(models.Model):
    """ใบขอย้าย / ปรับตำแหน่ง / ปรับค่าจ้าง.

    The employee or their supervisor files it, the ฝ่าย and สายงาน sign as on
    the manpower request (plus the receiving ฝ่าย for a move between ฝ่าย),
    and HR's last click writes the change onto the employee and contract.
    """

    _name = "hr.personnel.change"
    _description = "ใบขอย้าย / ปรับตำแหน่ง / ปรับค่าจ้าง"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="เลขที่", readonly=True, copy=False, default="ใหม่")
    state = fields.Selection(
        [("draft", "ร่าง"), ("division", "รอผู้จัดการฝ่าย"), ("dest", "รอผู้จัดการฝ่ายปลายทาง"),
         ("line", "รอสายงาน/กรรมการ"), ("hr", "รอฝ่ายบุคคลบันทึก"), ("done", "บันทึกแล้ว"),
         ("rejected", "ไม่อนุมัติ"), ("cancel", "ยกเลิก")],
        default="draft", tracking=True, required=True, copy=False)
    request_type = fields.Selection(TYPES, string="เรื่องที่ขอ", required=True, default="transfer", tracking=True)
    requester_id = fields.Many2one("res.users", string="ผู้ขอ", default=lambda self: self.env.user, readonly=True)
    employee_id = fields.Many2one("hr.employee", string="พนักงาน", required=True, tracking=True,
                                  default=lambda self: self.env.user.employee_id)
    registration_number = fields.Char(related="employee_id.registration_number", string="รหัสพนักงาน")
    department_id = fields.Many2one("hr.department", string="แผนกปัจจุบัน", compute="_compute_current",
                                    store=True, readonly=False)
    job_id = fields.Many2one("hr.job", string="ตำแหน่งปัจจุบัน", compute="_compute_current", store=True, readonly=False)
    current_wage = fields.Monetary(string="ค่าจ้างปัจจุบัน", compute="_compute_current", store=True, readonly=False)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_first_contract = fields.Date(related="employee_id.first_contract_date", string="เริ่มงาน")

    new_department_id = fields.Many2one("hr.department", string="ย้ายไปแผนก", tracking=True)
    new_job_id = fields.Many2one("hr.job", string="ตำแหน่งใหม่", tracking=True)
    new_wage = fields.Monetary(string="ค่าจ้างใหม่", tracking=True)
    wage_diff = fields.Monetary(string="ปรับขึ้น", compute="_compute_wage_diff")
    wage_diff_pct = fields.Float(string="ปรับขึ้น (%)", compute="_compute_wage_diff", digits=(16, 2))
    date_effective = fields.Date(string="มีผลตั้งแต่วันที่", required=True, tracking=True)
    reason = fields.Text(string="เหตุผล", required=True)

    division_user_id = fields.Many2one("res.users", string="ผู้จัดการฝ่าย (ต้นสังกัด)", readonly=True, copy=False)
    division_date = fields.Date(string="ลงวันที่", readonly=True, copy=False)
    dest_user_id = fields.Many2one("res.users", string="ผู้จัดการฝ่าย (ปลายทาง)", readonly=True, copy=False)
    dest_date = fields.Date(string="ลงวันที่ ", readonly=True, copy=False)
    line_user_id = fields.Many2one("res.users", string="สายงาน / กรรมการ", readonly=True, copy=False)
    line_date = fields.Date(string="ลงวันที่  ", readonly=True, copy=False)
    hr_user_id = fields.Many2one("res.users", string="ฝ่ายบุคคลผู้บันทึก", readonly=True, copy=False)
    hr_date = fields.Date(string="บันทึกวันที่", readonly=True, copy=False)
    is_my_turn = fields.Boolean(compute="_compute_is_my_turn", search="_search_is_my_turn")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)

    # Snapshot at filing time, so the form still says what was asked for after
    # HR has applied it and the employee record moved on.
    @api.depends("employee_id")
    def _compute_current(self):
        for rec in self:
            employee = rec.employee_id.sudo()
            rec.department_id = employee.department_id
            rec.job_id = employee.job_id
            rec.current_wage = employee.contract_id.wage

    @api.depends("current_wage", "new_wage")
    def _compute_wage_diff(self):
        for rec in self:
            rec.wage_diff = rec.new_wage - rec.current_wage if rec.new_wage else 0.0
            rec.wage_diff_pct = rec.wage_diff / rec.current_wage * 100 if rec.new_wage and rec.current_wage else 0.0

    @api.onchange("new_department_id")
    def _onchange_new_department(self):
        if self.new_job_id and self.new_job_id.department_id != self.new_department_id:
            self.new_job_id = False

    @api.constrains("request_type", "new_department_id", "new_job_id", "new_wage")
    def _check_change(self):
        for rec in self:
            if rec.request_type == "transfer" and not rec.new_department_id:
                raise ValidationError(_("ขอย้าย ต้องระบุแผนกที่จะย้ายไป"))
            if rec.request_type == "position" and not rec.new_job_id:
                raise ValidationError(_("ขอปรับตำแหน่ง ต้องระบุตำแหน่งใหม่"))
            if rec.request_type == "salary" and not rec.new_wage:
                raise ValidationError(_("ขอปรับค่าจ้าง ต้องระบุค่าจ้างใหม่"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "ใหม่") == "ใหม่":
                number = self.env["ir.sequence"].next_by_code("hr.personnel.change") or "0"
                vals["name"] = "PA-%s-%s" % (fields.Date.context_today(self).year + 543, number)
        return super().create(vals_list)

    # ------------------------------------------------------------------ turn
    def _approver(self):
        return {"division": self.division_user_id, "dest": self.dest_user_id,
                "line": self.line_user_id}.get(self.state, self.env["res.users"])

    def _compute_is_my_turn(self):
        is_hr = self.env.user.has_group("hr.group_hr_user")
        for rec in self:
            rec.is_my_turn = rec._approver() == self.env.user if rec.state != "hr" else is_hr

    def _search_is_my_turn(self, operator, value):
        uid = self.env.uid
        mine = ["|", "|", "&", ("state", "=", "division"), ("division_user_id", "=", uid),
                "&", ("state", "=", "dest"), ("dest_user_id", "=", uid),
                "&", ("state", "=", "line"), ("line_user_id", "=", uid)]
        if self.env.user.has_group("hr.group_hr_user"):
            mine = ["|", ("state", "=", "hr")] + mine
        return mine if (operator == "=") == bool(value) else ["!"] + mine

    def _todo(self, user, summary):
        if user:
            self.env["autozone.manpower.approver"].notifiable(self).activity_schedule(
                "mail.mail_activity_data_todo", user_id=user.id, summary=summary,
                date_deadline=fields.Date.context_today(self))

    def _check_turn(self):
        self.ensure_one()
        A = self.env["autozone.manpower.approver"]
        if self.state == "hr":
            if not self.env.user.has_group("hr.group_hr_user") and not self.env.su:
                raise UserError(_("ขั้นนี้ให้ฝ่ายบุคคลบันทึก"))
            return
        approver = self._approver()
        if self.env.user == approver or self.env.su:
            return
        if A.can_act_for_others(extra_group="hr.group_hr_manager"):
            self._message_log(body=_("%(me)s อนุมัติแทน %(who)s", me=self.env.user.name, who=approver.name))
            return
        raise UserError(_("ใบขอนี้รอ %s อนุมัติ", approver.name))

    # ------------------------------------------------------------------ flow
    def action_submit(self):
        A = self.env["autozone.manpower.approver"]
        for rec in self.filtered(lambda r: r.state in ("draft", "rejected")):
            rec._check_change()
            here = A.resolve(rec.department_id)
            division = A.require(here["division_user"] or here["line_user"], here["division_employee"],
                                 "ผู้จัดการฝ่าย")
            dest = self.env["res.users"]
            if rec.new_department_id:
                there = A.resolve(rec.new_department_id)
                dest = there["division_user"] or there["line_user"]
            line = here["line_user"] or A._user_of(A._root_department(rec.department_id).manager_id)
            rec.write({"division_user_id": division.id, "dest_user_id": dest.id, "line_user_id": line.id,
                       "division_date": False, "dest_date": False, "line_date": False,
                       "hr_user_id": False, "hr_date": False})
            # A manager filing for their own people has already said yes to it;
            # filing for themselves, they still need someone above to sign.
            filer = self.env.user if rec.employee_id.user_id != self.env.user else self.env["res.users"]
            rec._goto("division", signed=filer)
        return True

    def _goto(self, step, signed=None):
        """Move to `step`, skipping steps nobody holds or whose holder already signed."""
        order = [s for s, _label in STEPS]
        signed = signed if signed is not None else self.env.user
        signed |= self.filtered("division_date").division_user_id | self.filtered("dest_date").dest_user_id
        for current in order[order.index(step):]:
            if current == "hr":
                self.state = "hr"
                for hr in self.env["autozone.manpower.approver"].hr_people("hr.group_hr_user")[:1]:
                    self._todo(hr, _("บันทึก %(no)s: %(who)s", no=self.name, who=self.employee_id.name))
                return
            user = self[current + "_user_id"]
            if not user:
                continue
            if user in signed:
                self[current + "_date"] = fields.Date.context_today(self)
                continue
            self.state = current
            self._todo(user, _("อนุมัติ %(no)s %(what)s: %(who)s", no=self.name,
                               what=dict(TYPES)[self.request_type], who=self.employee_id.name))
            return

    def action_approve(self):
        order = [s for s, _label in STEPS]
        for rec in self.filtered(lambda r: r.state in ("division", "dest", "line")):
            rec._check_turn()
            rec.activity_ids.action_feedback(feedback=_("อนุมัติ"))
            step = rec.state
            rec[step + "_date"] = fields.Date.context_today(self)
            rec._goto(order[order.index(step) + 1])
        return True

    def action_apply(self):
        """HR's sign-off: write the change onto the employee and the running contract."""
        for rec in self.filtered(lambda r: r.state == "hr"):
            rec._check_turn()
            employee = rec.employee_id.sudo()
            contract = employee.contract_id
            before = _("แผนก %(d)s · ตำแหน่ง %(j)s · ค่าจ้าง %(w)s", d=employee.department_id.name or "-",
                       j=employee.job_id.name or "-", w="{:,.2f}".format(contract.wage or 0))
            emp_vals = {}
            if rec.new_department_id and rec.new_department_id != employee.department_id:
                emp_vals["department_id"] = rec.new_department_id.id
                manager = rec.new_department_id.manager_id
                if manager and manager != employee:
                    emp_vals["parent_id"] = manager.id
            if rec.new_job_id and rec.new_job_id != employee.job_id:
                emp_vals.update(job_id=rec.new_job_id.id, job_title=rec.new_job_id.name)
            if emp_vals:
                employee.write(emp_vals)
            if contract:
                con_vals = {k: v for k, v in emp_vals.items() if k in ("department_id", "job_id")}
                if rec.new_wage:
                    con_vals["wage"] = rec.new_wage
                if con_vals:
                    contract.write(con_vals)
            elif rec.new_wage:
                raise UserError(_("%s ไม่มีสัญญาจ้างที่ใช้งานอยู่ — สร้างสัญญาก่อนจึงจะปรับค่าจ้างได้", employee.name))
            after = _("แผนก %(d)s · ตำแหน่ง %(j)s · ค่าจ้าง %(w)s", d=employee.department_id.name or "-",
                      j=employee.job_id.name or "-", w="{:,.2f}".format(contract.wage or 0))
            employee._message_log(body=_("%(no)s %(what)s มีผล %(day)s\nเดิม: %(before)s\nใหม่: %(after)s",
                                         no=rec.name, what=dict(TYPES)[rec.request_type], day=rec.date_effective,
                                         before=before, after=after))
            rec.activity_ids.action_feedback(feedback=_("บันทึกแล้ว"))
            rec.write({"state": "done", "hr_user_id": self.env.uid, "hr_date": fields.Date.context_today(self)})
            if rec.requester_id and rec.requester_id != self.env.user:
                rec._todo(rec.requester_id, _("%s บันทึกเข้าระบบแล้ว", rec.name))
        return True

    def action_reject(self):
        for rec in self.filtered(lambda r: r.state in ("division", "dest", "line", "hr")):
            rec._check_turn()
            rec.activity_ids.action_feedback(feedback=_("ไม่อนุมัติ"))
            rec.state = "rejected"
            rec._message_log(body=_("ไม่อนุมัติโดย %s", self.env.user.name))
        return True

    def action_cancel(self):
        self.filtered(lambda r: r.state != "done").write({"state": "cancel"})
        self.activity_ids.action_feedback(feedback=_("ยกเลิก"))
        return True

    def action_reset_draft(self):
        self.filtered(lambda r: r.state in ("rejected", "cancel")).write({"state": "draft"})
        return True
