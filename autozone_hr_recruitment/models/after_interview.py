"""หลังสัมภาษณ์: ให้ Flow เดินเองแทนการลากการ์ด

1. ผู้สัมภาษณ์กรอกคะแนนครบ 10 ข้อ + ความคิดเห็น -> ขั้น "ประเมินผล" + งานให้ผู้จัดการฝ่ายอนุมัติผล
2. ผู้จัดการอนุมัติผล -> ขั้น "รออนุมัติจ้าง" (ตัว write เดิมส่งต่อให้สายงาน/กรรมการเอง)
3. ไม่อนุมัติผล / ไม่อนุมัติจ้าง -> เปิดหน้าต่าง Refuse ของ Odoo พร้อมเหตุผล "ไม่ผ่านการคัดเลือก"
   (อีเมลไทยแบบสุภาพ HR ติ๊กไม่ส่งได้)
4. อนุมัติจ้างแล้ว -> ปุ่ม "นัดเริ่มงาน" (wizard) ส่งอีเมลแจ้งผลผ่าน + วันเวลารายงานตัว
"""
from odoo import _, api, fields, models

from odoo.addons.autozone_hr_employee.models import thai_text

from .hr_applicant import CRITERIA
from .interview import _WEEKDAYS, ACTIVITY_PREFIX

EVAL_PREFIX = "อนุมัติผลสัมภาษณ์ "
ONBOARD_PREFIX = "นัดเริ่มงาน "
START_PREFIX = "เริ่มงาน "


class HrApplicant(models.Model):
    _inherit = "hr.applicant"

    az_report_time = fields.Char(string="เวลารายงานตัว", copy=False)
    az_report_location = fields.Char(string="สถานที่รายงานตัว", copy=False)
    az_report_contact = fields.Char(string="ติดต่อ", copy=False)
    az_report_bring = fields.Text(string="สิ่งที่ต้องนำมาวันเริ่มงาน", copy=False)
    az_onboard_notified = fields.Datetime(string="แจ้งนัดเริ่มงานเมื่อ", readonly=True, copy=False)

    # --- คนของ HR ที่รับงาน (Recruiter ของทุกตำแหน่งเป็น __system__ ซึ่งไม่มีใครเห็นงาน) ----
    @api.onchange("az_salary_unit")
    def _onchange_az_salary_unit_offer(self):
        if self.az_salary_unit and not self.az_salary_probation and not self.az_salary_after_probation:
            self.az_salary_offer_unit = self.az_salary_unit
            self.az_salary_after_unit = self.az_salary_unit

    def _az_hr_user(self):
        self.ensure_one()
        user = self.manpower_request_id.hr_user_id
        if not user and self.user_id and not self.user_id._is_superuser() and not self.user_id.share:
            user = self.user_id
        organizer = self.az_interview_event_id.user_id  # HR คนที่นัดสัมภาษณ์ = คนที่ดูแลใบสมัครนี้อยู่
        if not user and organizer and not organizer._is_superuser() and not organizer.share:
            user = organizer
        if not user:
            user = self.env["autozone.manpower.approver"].hr_people("hr_recruitment.group_hr_recruitment_user")[:1]
        return user

    def _az_close_activities(self, prefix, feedback):
        acts = self.sudo().activity_ids.filtered(lambda a: (a.summary or "").startswith(prefix))
        if acts:
            acts.action_feedback(feedback=feedback)

    def _az_todo(self, user, summary, note="", deadline=False):
        if not user:
            return
        self.env["autozone.manpower.approver"].notifiable(self).sudo().activity_schedule(
            "mail.mail_activity_data_todo", user_id=user.id, summary=summary, note=note,
            date_deadline=deadline or fields.Date.context_today(self))

    # --- 1. คะแนนครบ -> ประเมินผล ---------------------------------------------
    def write(self, vals):
        res = super().write(vals)
        if "az_interviewer_opinion" in vals or any(f in vals for f, _label in CRITERIA):
            self._az_after_scoring()
        return res

    def _az_after_scoring(self):
        stage = self.env["hr.recruitment.stage"].search([("az_step", "=", "evaluate")], limit=1)
        if not stage:
            return
        for applicant in self.sudo():
            if applicant.az_step not in ("new", "screen", "interview"):
                continue
            if not (applicant.az_score_grade and applicant.az_interviewer_opinion):
                continue
            applicant._az_close_activities(ACTIVITY_PREFIX, _("สัมภาษณ์และกรอกผลแล้ว"))
            vals = {"stage_id": stage.id}
            if applicant.az_interview_state == "scheduled":
                vals["az_interview_state"] = "done"
            applicant.write(vals)
            manager = applicant._eval_manager()
            opinion = dict(applicant._fields["az_interviewer_opinion"]._description_selection(self.env)).get(
                applicant.az_interviewer_opinion, "")
            grade = dict(applicant._fields["az_score_grade"]._description_selection(self.env)).get(
                applicant.az_score_grade, "")
            applicant._az_todo(manager, EVAL_PREFIX + (applicant.partner_name or ""),
                               _("%(job)s · คะแนนเฉลี่ย %(avg)s (%(grade)s) · ผู้สัมภาษณ์: %(op)s",
                                 job=applicant.job_id.name or "", avg="%.2f" % applicant.az_score_avg,
                                 grade=grade, op=opinion))
            applicant._message_log(body=_("กรอกผลสัมภาษณ์ครบ ย้ายไปขั้นประเมินผล · รอ %s อนุมัติผล",
                                          manager.name or _("ผู้จัดการฝ่าย")))

    # --- 2./3. ผลของผู้จัดการ ---------------------------------------------------
    def action_az_eval_approve(self):
        res = super().action_az_eval_approve()
        stage = self.env["hr.recruitment.stage"].search([("az_step", "=", "hire_approval")], limit=1)
        for applicant in self:
            applicant._az_close_activities(EVAL_PREFIX, _("อนุมัติผลสัมภาษณ์"))
            if stage and applicant.az_step == "evaluate":
                # sudo: ผู้จัดการไม่มีสิทธิ์ย้ายขั้นเอง; write เดิมขออนุมัติจ้างจากสายงานต่อให้
                applicant.sudo().stage_id = stage
        return res

    def _az_refuse_wizard(self):
        reason = self.env.ref("autozone_hr_recruitment.refuse_reason_not_selected", raise_if_not_found=False)
        action = self.archive_applicant()
        action["name"] = _("ไม่ผ่านการคัดเลือก — ปิดใบสมัคร")
        if reason:
            action["context"] = dict(action["context"], default_refuse_reason_id=reason.id)
        return action

    def action_az_eval_reject(self):
        super().action_az_eval_reject()
        for applicant in self:
            applicant._az_close_activities(EVAL_PREFIX, _("ไม่อนุมัติผลสัมภาษณ์"))
        return self._az_refuse_wizard()

    def action_az_reject_hire(self):
        super().action_az_reject_hire()
        return self._az_refuse_wizard()

    # --- 4. นัดเริ่มงาน ---------------------------------------------------------
    def action_az_onboard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("นัดเริ่มงาน"),
            "res_model": "hr.applicant.onboarding",
            "view_mode": "form",
            "target": "new",
            "context": {"az_applicant_id": self.id},
        }

    def action_az_start_work(self):
        res = super().action_az_start_work()
        for applicant in self:
            applicant._az_close_activities(START_PREFIX, _("เริ่มงานแล้ว"))
            applicant._az_close_activities(ONBOARD_PREFIX, _("เริ่มงานแล้ว"))
        return res

    # --- ตัวช่วยพิมพ์ FM-HR-05 (report/interview_appraisal.xml) ------------------
    def az_r5_thai_date(self, value):
        return thai_text.thai_date(value) if value else ""

    def az_r5_col_total(self, score):
        """คะแนนรวมของคอลัมน์ score (เช่น คอลัมน์ 4 = จำนวนข้อที่ได้ 4 x 4)"""
        self.ensure_one()
        return sum(int(score) for f, _label in CRITERIA if self[f] == score) or ""

    def az_r5_education(self):
        """ปวส. · ช่างยนต์ · วิทยาลัยเทคนิค..."""
        self.ensure_one()
        cand = self.candidate_id
        level = dict(cand._fields["az_education"]._description_selection(self.env)).get(cand.az_education, "")
        return " · ".join(p for p in (level, cand.az_study_field, cand.az_school) if p)

    def az_r5_label(self, fname):
        self.ensure_one()
        return dict(self._fields[fname]._description_selection(self.env)).get(self[fname], "") if self[fname] else ""

    def az_start_date_text(self):
        self.ensure_one()
        if not self.az_start_date:
            return ""
        d = self.az_start_date
        return "วัน%sที่ %s" % (_WEEKDAYS[d.weekday()], thai_text.thai_date(d))
