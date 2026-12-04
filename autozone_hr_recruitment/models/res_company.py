from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    az_hr_owner_user_id = fields.Many2one(
        "res.users", string="HR ผู้ดูแลงานบุคคล",
        domain=[("share", "=", False)],
        help="คนที่ระบบส่งงานให้ก่อน: HR ผู้ดูแลใบติดตามทดลองงาน, งานเตือนเลยกำหนด, "
             "ใบลาออก/ขอทดแทน/เปลี่ยนสถานะที่ถึงขั้น HR. ว่าง = ใช้คนในแผนกบุคคลที่มีสิทธิ์")


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    az_hr_owner_user_id = fields.Many2one(
        related="company_id.az_hr_owner_user_id", readonly=False)
