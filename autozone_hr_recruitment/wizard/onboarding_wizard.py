from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.after_interview import ONBOARD_PREFIX, START_PREFIX

# HR ตั้งรายการมาตรฐานเองได้: Settings › Technical › System Parameters › BRING_PARAM (ขึ้นบรรทัดใหม่ = 1 รายการ)
BRING_PARAM = "autozone_hr_recruitment.onboard_bring"
DEFAULT_BRING = "บัตรประชาชนตัวจริง\nรูปถ่ายหน้าตรง ขนาด 1–1.5 นิ้ว"


class ApplicantOnboarding(models.TransientModel):
    """แจ้งผลผ่านการคัดเลือก + นัดวันเริ่มงาน (หลังอนุมัติจ้าง)"""

    _name = "hr.applicant.onboarding"
    _description = "นัดเริ่มงาน"

    applicant_id = fields.Many2one("hr.applicant", required=True, readonly=True)
    partner_name = fields.Char(related="applicant_id.partner_name")
    email_from = fields.Char(related="applicant_id.email_from")
    start_date = fields.Date(string="วันเริ่มงาน", required=True)
    report_time = fields.Char(string="เวลารายงานตัว", required=True, default="08:00")
    location = fields.Char(string="สถานที่รายงานตัว", required=True)
    contact = fields.Char(string="ติดต่อ (ชื่อ / เบอร์)")
    bring = fields.Text(string="สิ่งที่ต้องนำมา")
    send_email = fields.Boolean(string="ส่งอีเมลแจ้งผลผ่านและนัดเริ่มงานถึงผู้สมัคร", default=True)

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        applicant = self.env["hr.applicant"].browse(self.env.context.get("az_applicant_id")).exists()
        if not applicant:
            return vals
        company = (applicant.company_id or self.env.company).partner_id
        address = " ".join(p for p in (company.street, company.street2, company.city,
                                       company.state_id.name, company.zip) if p)
        me = self.env.user
        phone = me.phone or me.mobile or company.phone
        bring = self.env["ir.config_parameter"].sudo().get_param(BRING_PARAM) or DEFAULT_BRING
        vals.update({
            "applicant_id": applicant.id,
            "start_date": applicant.az_start_date,
            "report_time": applicant.az_report_time or "08:00",
            "location": applicant.az_report_location or ("%s %s" % (company.name, address) if address else company.name),
            "contact": applicant.az_report_contact or " ".join(p for p in (me.name, phone and "โทร %s" % phone) if p),
            "bring": applicant.az_report_bring or bring,
        })
        return vals

    def action_confirm(self):
        self.ensure_one()
        applicant = self.applicant_id
        if applicant.az_hire_state != "approved":
            raise UserError(_("ต้องได้รับอนุมัติจ้างก่อน"))
        if self.start_date < fields.Date.context_today(self):
            raise UserError(_("วันเริ่มงานต้องไม่ใช่วันที่ผ่านมาแล้ว"))
        again = bool(applicant.az_onboard_notified)
        applicant.sudo().write({
            "az_start_date": self.start_date,
            "az_report_time": self.report_time,
            "az_report_location": self.location,
            "az_report_contact": self.contact,
            "az_report_bring": self.bring,
            "az_onboard_notified": fields.Datetime.now(),
        })
        applicant._az_close_activities(ONBOARD_PREFIX, _("นัดเริ่มงาน %s", applicant.az_start_date_text()))
        applicant._az_close_activities(START_PREFIX, _("เปลี่ยนวันเริ่มงาน"))
        # วันเริ่มงาน: เตือน HR ให้กด "เริ่มงาน" (สร้างพนักงาน + สัญญา)
        applicant._az_todo(applicant._az_hr_user(), START_PREFIX + (applicant.partner_name or ""),
                           _("วันนี้ผู้สมัครเริ่มงาน กดปุ่ม \"เริ่มงาน\" ในใบสมัครเพื่อสร้างพนักงานและสัญญาจ้าง"),
                           deadline=self.start_date)
        sent = False
        if self.send_email and applicant.email_from:
            template = self.env.ref("autozone_hr_recruitment.mail_template_onboard", raise_if_not_found=False)
            if template:
                template.sudo().with_context(az_again=again).send_mail(applicant.id, force_send=False)
                sent = True
        applicant._message_log(body=_(
            "%(what)s %(when)s เวลา %(time)s · %(where)s%(mail)s",
            what=_("เปลี่ยนนัดเริ่มงานเป็น") if again else _("นัดเริ่มงาน"),
            when=applicant.az_start_date_text(), time=self.report_time, where=self.location,
            mail=_(" · ส่งอีเมลแจ้งผู้สมัครแล้ว") if sent else (
                _(" · ไม่ได้ส่งอีเมล (ผู้สมัครไม่มีอีเมล)") if self.send_email else "")))
        return {"type": "ir.actions.act_window_close"}
