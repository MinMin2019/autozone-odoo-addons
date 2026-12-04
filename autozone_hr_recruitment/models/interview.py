"""นัดสัมภาษณ์: ลงปฏิทินผู้สัมภาษณ์ + งานให้ผู้สัมภาษณ์ + อีเมลนัดถึงผู้สมัคร

The appointment lives on the applicant (one interview at a time) and mirrors
into a calendar.event so it shows in the interviewers' Odoo calendar. The
event is created with ``applicant_id`` set directly, never through the
``default_applicant_id`` context: with that context hr_recruitment copies every
applicant attachment (ID card, house registration...) onto the event.
"""
from datetime import timedelta
from urllib.parse import quote

import pytz

from odoo import _, fields, models
from odoo.exceptions import UserError

from odoo.addons.autozone_hr_employee.models import thai_text

INTERVIEW_STATES = [("scheduled", "นัดแล้ว"), ("done", "สัมภาษณ์แล้ว"), ("no_show", "ไม่มาสัมภาษณ์"),
                    ("cancelled", "ยกเลิกนัด")]
_WEEKDAYS = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
ACTIVITY_PREFIX = "สัมภาษณ์ "
MODES = [("onsite", "มาที่บริษัท/สาขา"), ("online", "ออนไลน์"), ("phone", "ทางโทรศัพท์")]
# First Interview = รอบคัดกรองเบื้องต้น (ส่วนใหญ่ HR โทรคุย) มีหรือไม่มีก็ได้ ; main = สัมภาษณ์งานจริง (FM-HR-05)
ROUNDS = [("first", "First Interview (รอบแรก)"), ("main", "สัมภาษณ์งาน")]


class HrApplicant(models.Model):
    _inherit = "hr.applicant"

    az_interview_start = fields.Datetime(string="นัดสัมภาษณ์", tracking=True, copy=False)
    az_interview_duration = fields.Float(string="ระยะเวลา (ชม.)", default=1.0, copy=False)
    az_interview_round = fields.Selection(ROUNDS, string="รอบ", copy=False)
    az_interview_mode = fields.Selection(MODES, string="รูปแบบ", default="onsite", copy=False)
    az_interview_location = fields.Char(string="สถานที่สัมภาษณ์", copy=False)
    az_interview_url = fields.Char(string="ลิงก์สัมภาษณ์ออนไลน์", copy=False)
    az_interview_bring = fields.Text(string="สิ่งที่ผู้สมัครต้องเตรียมมา", copy=False)
    az_interview_state = fields.Selection(INTERVIEW_STATES, string="สถานะนัด", tracking=True, copy=False)
    az_interview_event_id = fields.Many2one("calendar.event", string="นัดในปฏิทิน", copy=False, readonly=True)
    # ผล First Interview (ไม่ใช้แท็บคะแนน FM-HR-05 ซึ่งเป็นของรอบสัมภาษณ์งาน)
    az_first_result = fields.Selection([("pass", "ผ่าน"), ("fail", "ไม่ผ่าน")], string="ผล First Interview",
                                       tracking=True, copy=False)
    az_first_note = fields.Text(string="บันทึก First Interview", copy=False)
    az_first_by = fields.Many2one("res.users", string="ผู้บันทึกผล First Interview", readonly=True, copy=False)
    az_first_date = fields.Date(string="วันที่ First Interview", readonly=True, copy=False)

    # --- ข้อความสำหรับอีเมล -------------------------------------------------
    def _az_tz(self):
        return pytz.timezone(self.env.user.tz or "Asia/Bangkok")

    def _az_local_date(self, value):
        """UTC datetime -> วันที่ตามเวลาไทย (วันสัมภาษณ์ 08:00 ไม่กลายเป็นเมื่อวาน)"""
        return pytz.utc.localize(value).astimezone(self._az_tz()).date() if value else False

    def az_interview_when_text(self):
        """วันจันทร์ที่ 1 ธันวาคม 2569 เวลา 10:00 น."""
        self.ensure_one()
        if not self.az_interview_start:
            return ""
        local = pytz.utc.localize(self.az_interview_start).astimezone(self._az_tz())
        return "วัน%sที่ %s เวลา %s น." % (_WEEKDAYS[local.weekday()], thai_text.thai_date(local.date()),
                                         local.strftime("%H:%M"))

    def az_interview_map_url(self):
        self.ensure_one()
        if self.az_interview_mode != "onsite" or not self.az_interview_location:
            return ""
        return "https://www.google.com/maps/search/?api=1&query=" + quote(self.az_interview_location)

    def az_interview_duration_text(self):
        self.ensure_one()
        minutes = int(round((self.az_interview_duration or 0) * 60))
        if not minutes:
            return ""
        hours, rest = divmod(minutes, 60)
        parts = (["%s ชั่วโมง" % hours] if hours else []) + (["%s นาที" % rest] if rest else [])
        return "ประมาณ " + " ".join(parts)

    # --- ปุ่มในใบสมัคร --------------------------------------------------------
    def action_az_interview_schedule(self):
        """นัดสัมภาษณ์งาน (หรือเลื่อนนัดที่มีอยู่ ไม่ว่ารอบไหน)"""
        return self._az_open_interview_wizard("main")

    def action_az_first_interview_schedule(self):
        return self._az_open_interview_wizard("first")

    def _az_open_interview_wizard(self, round_):
        self.ensure_one()
        if self.az_step not in ("new", "screen", "interview"):
            raise UserError(_("นัดสัมภาษณ์ได้เฉพาะใบสมัครขั้น ใหม่ / คัดกรอง / สัมภาษณ์"))
        reschedule = self.az_interview_state == "scheduled"
        if reschedule:
            round_ = self.az_interview_round or "main"
        label = dict(ROUNDS)[round_]
        return {
            "type": "ir.actions.act_window",
            "name": (_("เลื่อนนัด %s", label) if reschedule else _("นัด %s", label)),
            "res_model": "hr.applicant.interview",
            "view_mode": "form",
            "target": "new",
            "context": {"az_applicant_id": self.id, "az_round": round_},
        }

    # --- ผล First Interview -----------------------------------------------------
    def action_az_first_pass(self):
        for applicant in self:
            applicant._az_first_result("pass")
            applicant._message_log(body=_("ผ่าน First Interview (บันทึกโดย %s) · นัดสัมภาษณ์งานต่อได้ด้วยปุ่ม \"นัดสัมภาษณ์งาน\"",
                                          self.env.user.name))
        return True

    def action_az_first_fail(self):
        for applicant in self:
            applicant._az_first_result("fail")
            applicant._message_log(body=_("ไม่ผ่าน First Interview (บันทึกโดย %s)", self.env.user.name))
        return self._az_refuse_wizard()

    def _az_first_result(self, result):
        self.ensure_one()
        if self.az_interview_round != "first":
            raise UserError(_("ใบสมัครนี้ไม่ได้อยู่ระหว่าง First Interview"))
        self._az_close_interview_activities(_("First Interview: %s", dict(self._fields["az_first_result"].selection)[result]))
        vals = {"az_first_result": result, "az_first_by": self.env.uid,
                "az_first_date": self._az_local_date(self.az_interview_start) or fields.Date.context_today(self)}
        if self.az_interview_state == "scheduled":
            vals["az_interview_state"] = "done"
        self.sudo().write(vals)

    def action_az_interview_no_show(self):
        for applicant in self:
            applicant._az_close_interview_activities(_("ไม่มาสัมภาษณ์"))
            applicant.sudo().az_interview_state = "no_show"
            applicant._message_log(body=_("ผู้สมัครไม่มาสัมภาษณ์ตามนัด %s (บันทึกโดย %s) · นัดใหม่ได้ด้วยปุ่ม \"นัดสัมภาษณ์\"",
                                          applicant.az_interview_when_text(), self.env.user.name))
        return True

    def action_az_interview_cancel(self):
        template = self.env.ref("autozone_hr_recruitment.mail_template_interview_cancel", raise_if_not_found=False)
        for applicant in self:
            when = applicant.az_interview_when_text()
            applicant._az_close_interview_activities(_("ยกเลิกนัด"))
            if applicant.az_interview_event_id:
                applicant.az_interview_event_id.sudo().with_context(no_mail_to_attendees=True).unlink()
            sent = applicant._az_send_interview_mail(template)
            applicant.sudo().write({"az_interview_state": "cancelled"})
            applicant._message_log(body=_("ยกเลิกนัดสัมภาษณ์ %(when)s โดย %(who)s%(mail)s", when=when,
                                          who=self.env.user.name,
                                          mail=_(" · ส่งอีเมลแจ้งผู้สมัครแล้ว") if sent else ""))
        return True

    # --- ใช้ร่วมกับ wizard ------------------------------------------------------
    def _az_close_interview_activities(self, feedback):
        acts = self.sudo().activity_ids.filtered(lambda a: (a.summary or "").startswith(ACTIVITY_PREFIX))
        if acts:
            acts.action_feedback(feedback=feedback)

    def _az_send_interview_mail(self, template, reschedule=False):
        """อีเมลถึงผู้สมัคร (เข้าคิวส่ง); False ถ้าไม่มีอีเมลหรือไม่มี template"""
        self.ensure_one()
        if not template or not self.email_from:
            return False
        # ไม่ใส่ layout ของ Odoo (หัว "Your Applicant" ภาษาอังกฤษ + "Powered by Odoo") — ตัวอีเมลมีลายเซ็นในตัวแล้ว
        template.sudo().with_context(az_reschedule=reschedule).send_mail(self.id, force_send=False)
        return True

    def _az_interview_event_vals(self, interviewers):
        self.ensure_one()
        start = self.az_interview_start
        alarm = self.env.ref("calendar.alarm_notif_3", raise_if_not_found=False)  # เตือนก่อน 1 ชั่วโมง
        return {
            "name": _("%(what)s %(name)s · %(job)s",
                      what=_("First Interview") if self.az_interview_round == "first" else _("สัมภาษณ์"),
                      name=self.partner_name, job=self.job_id.name or ""),
            "start": start,
            "stop": start + timedelta(hours=self.az_interview_duration or 1.0),
            "duration": self.az_interview_duration or 1.0,
            "user_id": self.env.user.id,
            "partner_ids": [(6, 0, interviewers.partner_id.ids)],
            "location": (self.az_interview_location if self.az_interview_mode == "onsite"
                         else _("โทรศัพท์ %s", self.partner_phone or "") if self.az_interview_mode == "phone" else False),
            "videocall_location": self.az_interview_url if self.az_interview_mode == "online" else False,
            "applicant_id": self.id,
            "res_model_id": self.env["ir.model"]._get_id("hr.applicant"),
            "res_id": self.id,
            "alarm_ids": [(6, 0, alarm.ids)],
            "description": self.az_interview_bring or False,
        }
