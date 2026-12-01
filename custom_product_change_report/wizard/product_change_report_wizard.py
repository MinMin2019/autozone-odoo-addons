"""ตัวเลือกช่วงวันที่/ประเภท -> ดูบนจอ หรือ Export Excel แบบฟอร์ม "รายงานการแก้ไข สินค้า Inventory" """
import base64
import io
from datetime import datetime, time, timedelta

import pytz

from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.product_change_log import CHANGE_TYPES, SOURCES

TH_MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
             "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def th_date(d, with_time=True):
    s = "%d %s %d" % (d.day, TH_MONTHS[d.month - 1], d.year + 543)
    if with_time:
        s += " %02d:%02d" % (d.hour, d.minute)
    return s


class AzProductChangeReportWizard(models.TransientModel):
    _name = "az.product.change.report.wizard"
    _description = "รายงานการแก้ไขสินค้า / ปรับราคา"

    date_from = fields.Date("ตั้งแต่วันที่", required=True,
                            default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date("ถึงวันที่", required=True, default=fields.Date.context_today)
    scope = fields.Selection([
        ("price", "เฉพาะการปรับราคา (ราคาขาย/ต้นทุน/Pricelist)"),
        ("all", "ทุกการแก้ไข (รวม รหัส/ชื่อ/บาร์โค้ด/หมวด)"),
    ], "แสดง", required=True, default="all")
    include_system = fields.Boolean(
        "รวมต้นทุนที่ระบบคำนวณเอง", default=False,
        help="ต้นทุนเฉลี่ยที่ Odoo ปรับเองตอนรับของ — ปกติไม่ใช่การ 'ปรับราคา' โดยคน จึงซ่อนไว้")
    categ_ids = fields.Many2many("product.category", string="หมวดสินค้า")
    user_ids = fields.Many2many("res.users", string="ผู้ดำเนินการ")

    def _utc_range(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError(_("วันที่เริ่มต้องไม่เกินวันที่สิ้นสุด"))
        tz = pytz.timezone(self.env.user.tz or "Asia/Bangkok")
        start = tz.localize(datetime.combine(self.date_from, time.min)).astimezone(pytz.utc)
        end = tz.localize(datetime.combine(self.date_to + timedelta(days=1), time.min)).astimezone(pytz.utc)
        return start.replace(tzinfo=None), end.replace(tzinfo=None)

    def _domain(self):
        start, end = self._utc_range()
        domain = [("date", ">=", fields.Datetime.to_string(start)),
                  ("date", "<", fields.Datetime.to_string(end))]
        if self.scope == "price":
            domain.append(("is_price", "=", True))
        if not self.include_system:
            domain.append(("source", "!=", "system"))
        if self.categ_ids:
            domain.append(("categ_id", "child_of", self.categ_ids.ids))
        if self.user_ids:
            domain.append(("user_id", "in", self.user_ids.ids))
        return domain

    def _period_label(self):
        return "%s - %s" % (th_date(self.date_from, False), th_date(self.date_to, False))

    def action_view(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "custom_product_change_report.action_az_product_change_log")
        action.update({
            "name": "รายงานการแก้ไขสินค้า %s" % self._period_label(),
            "domain": self._domain(),
            "context": {},
        })
        return action

    def action_export_xlsx(self):
        self.ensure_one()
        logs = self.env["az.product.change.log"].search(self._domain(), order="date asc, id asc")
        if not logs:
            raise UserError(_("ไม่มีรายการแก้ไขสินค้าในช่วง %s") % self._period_label())
        data = self._build_xlsx(logs)
        attachment = self.env["ir.attachment"].create({
            "name": "รายงานการแก้ไขสินค้า_%s_%s.xlsx" % (self.date_from, self.date_to),
            "type": "binary",
            "datas": base64.b64encode(data),
            "res_model": self._name,
            "res_id": self.id,
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        })
        return {"type": "ir.actions.act_url",
                "url": "/web/content/%d?download=true" % attachment.id, "target": "self"}

    def _build_xlsx(self, logs):
        import xlsxwriter

        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        ws = wb.add_worksheet("แก้ไขสินค้า")
        navy = "#1F3864"
        base = {"font_name": "Tahoma", "font_size": 10, "valign": "vcenter"}

        def fmt(**kw):
            d = dict(base)
            d.update(kw)
            return wb.add_format(d)

        f_title = fmt(bold=True, font_size=14, font_color=navy)
        f_sub = fmt(font_color="#595959")
        f_head = fmt(bold=True, bg_color=navy, font_color="white", border=1, border_color="#BFBFBF",
                     align="center", text_wrap=True)
        row_fmt = {}
        for band in (0, 1):
            bg = {"bg_color": "#F2F6FC"} if band else {}
            common = dict(border=1, border_color="#D9D9D9", **bg)
            row_fmt[band] = {
                "c": fmt(align="center", **common),
                "t": fmt(**common),
                "n": fmt(num_format="#,##0.00", **common),
                "d": fmt(num_format='+#,##0.00;-#,##0.00;"-"', align="center", **common),
                "p": fmt(num_format='+0.00"%";-0.00"%";"-"', align="center", **common),
            }

        type_label = dict(CHANGE_TYPES)
        src_label = dict(SOURCES)
        ws.write(0, 0, "รายงานการแก้ไข สินค้า Inventory", f_title)
        ws.write(1, 0, "ช่วงวันที่ %s   |   %d รายการ   |   พิมพ์โดย %s" % (
            self._period_label(), len(logs), self.env.user.name), f_sub)

        heads = [
            ("ลำดับ", 6), ("รหัสสินค้า (SKU)", 15), ("ชื่อสินค้า", 38), ("Product\n(รหัสอ้างอิง)", 16),
            ("หมวดสินค้า", 22), ("วันที่ / เวลา", 18), ("ผู้ดำเนินการ", 22), ("ประเภทการดำเนินการ", 20),
            ("รายละเอียดการเปลี่ยนแปลง", 52), ("ราคาเดิม", 12), ("ราคาใหม่", 12), ("ปรับราคา", 11),
            ("ปรับ %", 9), ("ที่มา", 18),
        ]
        hr = 3
        for c, (h, w) in enumerate(heads):
            ws.write(hr, c, h, f_head)
            ws.set_column(c, c, w)
        ws.set_row(hr, 32)
        ws.freeze_panes(hr + 1, 3)

        r = hr + 1
        for i, log in enumerate(logs, 1):
            f = row_fmt[i % 2 == 0]
            local = fields.Datetime.context_timestamp(self, log.date).replace(tzinfo=None)
            ws.write_number(r, 0, i, f["c"])
            ws.write(r, 1, log.sku or "", f["t"])
            ws.write(r, 2, log.product_name or "", f["t"])
            ws.write(r, 3, log.default_code or "", f["t"])
            ws.write(r, 4, log.categ_id.display_name or "", f["t"])
            ws.write(r, 5, th_date(local), f["c"])
            ws.write(r, 6, log.user_id.name or "", f["t"])
            ws.write(r, 7, type_label.get(log.change_type, ""), f["t"])
            ws.write(r, 8, log.detail or "", f["t"])
            if log.is_price and log.old_value not in (False, "-") and log.old_amount is not None:
                ws.write_number(r, 9, log.old_amount, f["n"])
            else:
                ws.write(r, 9, "", f["t"])
            if log.is_price and log.new_value not in (False, "-"):
                ws.write_number(r, 10, log.new_amount, f["n"])
            else:
                ws.write(r, 10, "", f["t"])
            if log.is_price:
                ws.write_number(r, 11, log.diff_amount, f["d"])
                ws.write_number(r, 12, log.diff_percent, f["p"])
            else:
                ws.write(r, 11, "-", f["c"])
                ws.write(r, 12, "-", f["c"])
            ws.write(r, 13, src_label.get(log.source, ""), f["t"])
            r += 1
        ws.autofilter(hr, 0, r - 1, len(heads) - 1)

        # สรุปท้ายรายงาน: จำนวนรายการต่อประเภท
        r += 1
        ws.write(r, 7, "สรุปตามประเภท", fmt(bold=True))
        for key, label in CHANGE_TYPES:
            n = len(logs.filtered(lambda l: l.change_type == key))
            if n:
                r += 1
                ws.write(r, 7, label, fmt(border=1))
                ws.write_number(r, 8, n, fmt(border=1, align="left"))
        wb.close()
        return buf.getvalue()
