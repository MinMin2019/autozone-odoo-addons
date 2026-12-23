from odoo import fields, models


class BranchTransfer(models.Model):
    _inherit = "az.branch.transfer"

    igarage_do_ref = fields.Char("เลข DO iGarage", index=True, copy=False, readonly=True)


class BranchConsumption(models.Model):
    _inherit = "az.branch.consumption"

    import_ref = fields.Char("อ้างอิงการดึงข้อมูล", index=True, copy=False, readonly=True,
                             help="เช่น IGARAGE:ICR:2026-11 หรือ AUTOPART:ATP:2026-11 — ใช้ร่วมกันทุกใบของสาขา/เดือนนั้น")
    import_date_from = fields.Datetime("ดึงยอดตั้งแต่", copy=False, readonly=True)
    import_date_to = fields.Datetime("ดึงยอดถึง (ไม่รวม)", copy=False, readonly=True,
                                     help="ดึงครั้งต่อไประบบเริ่มต่อจากเวลานี้ของใบที่ยืนยันแล้ว — กันดึงซ้ำ")


class IgarageImportPeriod(models.Model):
    """ช่วงที่ดึงแล้วแต่ไม่มียอดเบิก (ไม่มีใบเบิกให้ยืนยัน) — นับเป็นช่วงที่ดึงครบแล้ว กันใบนับถูกบล็อก"""
    _name = "az.igarage.import.period"
    _description = "ช่วงดึงใบเบิกที่ไม่มียอด"
    _order = "date_from"

    import_ref = fields.Char("อ้างอิงการดึงข้อมูล", required=True, index=True, readonly=True)
    warehouse_id = fields.Many2one("stock.warehouse", "สาขา / คลัง", readonly=True)
    date_from = fields.Datetime("ตั้งแต่", required=True, readonly=True)
    date_to = fields.Datetime("ถึง (ไม่รวม)", required=True, readonly=True)
