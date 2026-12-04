from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import clean_context

from ..models.interview import ACTIVITY_PREFIX, MODES, ROUNDS

DEFAULT_BRING = "บัตรประชาชนตัวจริง\nปากกา"


class ApplicantInterview(models.TransientModel):
    """นัด / เลื่อนนัดสัมภาษณ์ — ทีละใบสมัคร"""

    _name = "hr.applicant.interview"
    _description = "นัดสัมภาษณ์"

    applicant_id = fields.Many2one("hr.applicant", required=True, readonly=True)
    partner_name = fields.Char(related="applicant_id.partner_name")
    email_from = fields.Char(related="applicant_id.email_from")
    is_reschedule = fields.Boolean(readonly=True)
    round = fields.Selection(ROUNDS, string="รอบ", required=True, default="main", readonly=True)
    partner_phone = fields.Char(related="applicant_id.partner_phone", string="เบอร์ผู้สมัคร")
    start = fields.Datetime(string="วันเวลานัด", required=True)
    duration = fields.Float(string="ระยะเวลา (ชม.)", default=1.0, required=True)
    mode = fields.Selection(MODES, string="รูปแบบ", default="onsite", required=True)
    location = fields.Char(string="สถานที่")
    url = fields.Char(string="ลิงก์ประชุมออนไลน์")
    interviewer_ids = fields.Many2many("res.users", string="ผู้สัมภาษณ์", domain=[("share", "=", False)])
    bring = fields.Text(string="สิ่งที่ผู้สมัครต้องเตรียมมา")
    send_email = fields.Boolean(string="ส่งอีเมลนัดถึงผู้สมัคร", default=True)

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        applicant = self.env["hr.applicant"].browse(self.env.context.get("az_applicant_id")).exists()
        if not applicant:
            return vals
        vals["applicant_id"] = applicant.id
        round_ = self.env.context.get("az_round") or "main"
        vals["round"] = round_
        if applicant.az_interview_state == "scheduled":
            vals.update({
                "is_reschedule": True,
                "round": applicant.az_interview_round or round_,
                "start": applicant.az_interview_start,
                "duration": applicant.az_interview_duration or 1.0,
                "mode": applicant.az_interview_mode or "onsite",
                "location": applicant.az_interview_location,
                "url": applicant.az_interview_url,
                "bring": applicant.az_interview_bring,
                "interviewer_ids": [(6, 0, applicant.az_interview_event_id.partner_ids.user_ids.ids
                                     or applicant.az_interviewer_id.ids)],
            })
            return vals
        # นัดใหม่: ผู้จัดการฝ่ายของตำแหน่ง, ที่อยู่บริษัท, พรุ่งนี้ 10:00
        department = applicant.department_id or applicant.job_id.department_id
        manager = self.env["autozone.manpower.approver"].resolve(department)["division_user"] if department else False
        company = (applicant.company_id or self.env.company).partner_id
        address = " ".join(p for p in (company.street, company.street2, company.city,
                                       company.state_id.name, company.zip) if p)
        tz = pytz.timezone(self.env.user.tz or "Asia/Bangkok")
        tomorrow = pytz.utc.localize(fields.Datetime.now()).astimezone(tz).date() + timedelta(days=1)
        start_local = tz.localize(datetime.combine(tomorrow, time(10, 0)))
        vals.update({
            "start": start_local.astimezone(pytz.utc).replace(tzinfo=None),
            "location": "%s %s" % (company.name, address) if address else company.name,
            "bring": DEFAULT_BRING,
            "interviewer_ids": [(6, 0, manager.ids if manager else [])],
        })
        if round_ == "first":
            # รอบแรก: HR คนที่กดโทรคุยเอง ครึ่งชั่วโมง ไม่ต้องเตรียมเอกสาร
            vals.update({"mode": "phone", "duration": 0.5, "bring": False,
                         "interviewer_ids": [(6, 0, self.env.user.ids)]})
        return vals

    def action_confirm(self):
        self.ensure_one()
        applicant = self.applicant_id
        if self.start <= fields.Datetime.now():
            raise UserError(_("วันเวลานัดต้องเป็นเวลาในอนาคต"))
        if not self.interviewer_ids:
            raise UserError(_("เลือกผู้สัมภาษณ์อย่างน้อย 1 คน"))
        if self.mode == "online" and not self.url:
            raise UserError(_("ใส่ลิงก์ประชุมออนไลน์"))
        if self.mode == "onsite" and not self.location:
            raise UserError(_("ใส่สถานที่สัมภาษณ์"))
        if self.mode == "phone" and not applicant.partner_phone:
            raise UserError(_("ผู้สมัครไม่มีเบอร์โทร ใส่เบอร์ในใบสมัครก่อน หรือเลือกรูปแบบอื่น"))
        reschedule = applicant.az_interview_state == "scheduled"
        first = self.round == "first"
        label = dict(ROUNDS)[self.round]

        app_vals = {
            "az_interview_round": self.round,
            "az_interview_start": self.start,
            "az_interview_duration": self.duration,
            "az_interview_mode": self.mode,
            "az_interview_location": self.location if self.mode == "onsite" else False,
            "az_interview_url": self.url if self.mode == "online" else False,
            "az_interview_bring": self.bring,
            "az_interview_state": "scheduled",
            # ผู้สัมภาษณ์ต้องอยู่ใน interviewer_ids ถึงจะเปิดใบสมัครนี้ได้
            "interviewer_ids": [(4, uid) for uid in self.interviewer_ids.ids],
        }
        if not first:  # แท็บ FM-HR-05 เป็นของรอบสัมภาษณ์งานเท่านั้น
            app_vals.update({"az_interview_date": applicant._az_local_date(self.start),
                             "az_interviewer_id": self.interviewer_ids[:1].id})
        applicant.sudo().write(app_vals)
        # clean_context: ไม่ส่ง default_* ต่อ (hr_recruitment จะคัดลอกเอกสารแนบของผู้สมัครไปที่นัดถ้าเห็น default_applicant_id)
        Event = self.env["calendar.event"].sudo().with_context(clean_context(self.env.context), no_mail_to_attendees=True)
        vals = applicant._az_interview_event_vals(self.interviewer_ids)
        if reschedule and applicant.az_interview_event_id:
            applicant.az_interview_event_id.sudo().with_context(no_mail_to_attendees=True).write(vals)
        else:  # นัดใหม่ (รวมนัดรอบถัดไป / นัดใหม่หลังไม่มา) = นัดใหม่ในปฏิทิน นัดเก่าเก็บไว้เป็นประวัติ
            applicant.sudo().az_interview_event_id = Event.create(vals)

        # First Interview อยู่ขั้น "คัดกรอง" ; สัมภาษณ์งานอยู่ขั้น "สัมภาษณ์"
        target = "screen" if first else "interview"
        stage = self.env["hr.recruitment.stage"].search([("az_step", "=", target)], limit=1)
        if stage and applicant.az_step in (("new",) if first else ("new", "screen")):
            applicant.sudo().stage_id = stage

        # งานในกล่อง To-do ของผู้สัมภาษณ์ ครบกำหนดวันสัมภาษณ์ (นัดเดิมปิดทิ้งก่อน)
        applicant._az_close_interview_activities(_("เลื่อนนัด") if reschedule else _("นัดใหม่"))
        when = applicant.az_interview_when_text()
        where = {"online": applicant.az_interview_url,
                 "phone": _("ทางโทรศัพท์ %s", applicant.partner_phone or "")}.get(self.mode, applicant.az_interview_location)
        notifiable = self.env["autozone.manpower.approver"].notifiable(applicant)
        for user in self.interviewer_ids:
            notifiable.activity_schedule(
                "mail.mail_activity_data_todo", user_id=user.id,
                date_deadline=applicant._az_local_date(self.start),
                summary=ACTIVITY_PREFIX + ("(First Interview) " if first else "") + applicant.partner_name,
                note=_("%(when)s · %(where)s · %(next)s", when=when, where=where or "",
                       next=_("บันทึกผลด้วยปุ่ม ผ่าน / ไม่ผ่าน First Interview") if first
                       else _("กรอกผลในแท็บ \"ประเมินสัมภาษณ์ FM-HR-05\"")))

        template = self.env.ref("autozone_hr_recruitment.mail_template_interview_invite", raise_if_not_found=False)
        sent = self.send_email and applicant._az_send_interview_mail(template, reschedule=reschedule)
        applicant._message_log(body=_(
            "%(what)s %(when)s · %(where)s · ผู้สัมภาษณ์ %(who)s%(mail)s",
            what=_("เลื่อนนัด %s เป็น", label) if reschedule else _("นัด %s", label),
            when=when, where=where or "", who=", ".join(self.interviewer_ids.mapped("name")),
            mail=_(" · ส่งอีเมลนัดถึงผู้สมัครแล้ว") if sent else (
                _(" · ไม่ได้ส่งอีเมล (ผู้สมัครไม่มีอีเมล)") if self.send_email and not applicant.email_from else "")))
        return {"type": "ir.actions.act_window_close"}
