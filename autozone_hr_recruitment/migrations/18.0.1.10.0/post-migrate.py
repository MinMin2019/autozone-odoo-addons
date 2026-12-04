"""ตั้ง HR ผู้ดูแลงานบุคคล = Kanyarat (HR เลือก 16 พ.ย. 2569) ถ้ายังไม่ได้ตั้ง"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    user = env["res.users"].search([("login", "=ilike", "kanyarat.su@autozonegroup.in.th")], limit=1)
    if not user:
        return
    for company in env["res.company"].search([("az_hr_owner_user_id", "=", False)]):
        if company in user.company_ids:
            company.az_hr_owner_user_id = user
