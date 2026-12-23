from datetime import date, datetime, time, timedelta

from odoo import _, fields, models
from odoo.exceptions import UserError

CHECK_FROM = date(2026, 12, 1)      # พ.ย. 2569 ดึงด้วยรุ่นเก่า (ทั้งเดือน) — เริ่มตรวจตั้งแต่ ธ.ค.


class StockCount(models.Model):
    _inherit = "az.stock.count"

    skip_igarage_check = fields.Boolean(
        "ข้ามการตรวจใบเบิก iGarage/AutoPart", copy=False, tracking=True,
        help="ปกติก่อนปรับปรุงสต็อก/ปิดใบ ระบบตรวจว่ายืนยันใบเบิกที่ดึงจาก iGarage/AutoPart ถึงวันนับแล้ว "
             "(ไม่งั้นยอดเบิกช่วงก่อนนับจะกลายเป็นของขาด แล้วถูกตัดซ้ำตอนดึงใบเบิกสิ้นเดือน). "
             "ติ๊กเฉพาะเมื่อแน่ใจว่าคลังนี้ไม่มีเบิกช่วงนั้น")

    def _igarage_sources(self):
        """prefix import_ref ของใบเบิกที่ดึงเข้าคลังของใบนับนี้"""
        self.ensure_one()
        wh = self.warehouse_id
        res = []
        maps = self.env["az.igarage.warehouse.map"].sudo().search([("warehouse_id", "=", wh.id)])
        if maps.filtered(lambda m: (m.use_for_consumption and not m.is_central) or m.is_central_use):
            res.append("IGARAGE:%s:" % wh.code)
        ap = self.env["ir.config_parameter"].sudo().get_param("custom_igarage_import.autopart_warehouse", "ATP")
        if wh.code == ap:
            res.append("AUTOPART:%s:" % wh.code)
        return res

    def _check_igarage_consumption(self):
        C = self.env["az.branch.consumption"].sudo()
        W = self.env["az.igarage.import.wizard"]
        for rec in self:
            if rec.skip_igarage_check or not rec.warehouse_id:
                continue
            count_start = datetime.combine(rec.date_count, time.min)
            cur_month = rec.date_count.replace(day=1)
            prev_month = (cur_month - timedelta(days=1)).replace(day=1)
            # เดือนก่อน: ต้องยืนยันครบทั้งเดือน ; เดือนที่นับ: ต้องยืนยันเลยเที่ยงคืนของวันนับ (= ถึงเวลาเริ่มนับ)
            checks = [(m, is_cur) for m, is_cur in ((prev_month, False), (cur_month, True)) if m >= CHECK_FROM]
            problems = []
            for prefix in rec._igarage_sources():
                for m, is_cur in checks:
                    ref = prefix + m.strftime("%Y-%m")
                    docs = C.search([("import_ref", "=", ref), ("state", "not in", ("draft", "cancel"))])
                    month_end = datetime.combine((m.replace(day=28) + timedelta(days=4)).replace(day=1), time.min)
                    periods, legacy, _drafts = W._covered_periods(ref)
                    covered = month_end if legacy else (max(p[1] for p in periods) if periods else None)
                    if covered is None or (covered <= count_start if is_cur else covered < month_end):
                        need = (_("เวลาเริ่มนับวันที่ %s") % rec.date_count.strftime("%d/%m/%Y")) if is_cur \
                            else _("สิ้นเดือน %s") % m.strftime("%m/%Y")
                        problems.append(_("%(ref)s ยืนยันถึง %(cov)s — ต้องยืนยันถึง%(need)s",
                                          ref=ref, cov=W._fmt_dt(covered) if covered else _("ยังไม่มีใบที่ยืนยัน"),
                                          need=need))
                        continue
                    made = docs.sudo().picking_ids.mapped("create_date")
                    if made and rec.snapshot_date and max(made) > rec.snapshot_date:
                        problems.append(_("%(ref)s ยืนยันหลังคำนวณยอดระบบในใบนับล่าสุด — กด 'รีเฟรชยอดระบบ' ก่อน "
                                          "(ระวัง: รีเฟรชจะดึงรับ/จ่ายทับค่าที่แก้เอง)", ref=ref))
            if problems:
                raise UserError(_(
                    "%(name)s (%(wh)s): ยังไม่พร้อมปรับยอด — ยอดเบิกจาก iGarage/AutoPart ก่อนนับยังไม่เข้า Odoo\n\n%(p)s\n\n"
                    "วิธีแก้: Inventory › ดึงข้อมูลจาก iGarage / AutoPart › ใบเบิก ใส่ 'ตัดยอดถึง' = เวลาเริ่มนับ "
                    "→ ยืนยันใบเบิก → กลับมากด 'รีเฟรชยอดระบบ' ในใบนับ แล้วค่อยปรับปรุง/ปิดใบ\n"
                    "ถ้าแน่ใจว่าคลังนี้ไม่มีการเบิกช่วงนั้น ให้ติ๊ก 'ข้ามการตรวจใบเบิก iGarage/AutoPart'",
                    name=rec.name, wh=rec.warehouse_id.code, p="\n".join("• " + x for x in problems)))

    def action_apply(self):
        self._check_igarage_consumption()
        return super().action_apply()

    def action_close(self):
        self._check_igarage_consumption()
        return super().action_close()
