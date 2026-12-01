# -*- coding: utf-8 -*-
"""ปุ่ม Export Excel บนใบเบิกใช้วัสดุ (MC)

เลือกหลายใบจากหน้า list แล้วสั่งจากเมนู Action ได้ด้วย — 1 ใบ = 1 ชีท
หัวใบ (เลขที่ สาขา วันที่ ผู้เบิก เบิกไปใช้กับ ใบ CONS หมายเหตุ) + ตารางสินค้า + แถวรวม
"""
import base64
import io
import re

from odoo import fields, models


class BranchConsumption(models.Model):
    _inherit = "az.branch.consumption"

    def action_export_xlsx(self):
        if not self:
            return False
        data = self._build_consumption_xlsx()
        base = self.name if len(self) == 1 else "BranchConsumption_%s" % fields.Date.context_today(self).strftime("%Y%m%d")
        attachment = self.env["ir.attachment"].create({
            "name": "%s.xlsx" % re.sub(r"[^\w\-.]+", "_", base or "consumption"),
            "type": "binary",
            "datas": base64.b64encode(data),
            "res_model": self._name if len(self) == 1 else False,
            "res_id": self.id if len(self) == 1 else False,
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%d?download=true" % attachment.id,
            "target": "self",
        }

    def _build_consumption_xlsx(self):
        import xlsxwriter

        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        fmt = {
            "title": wb.add_format({"bold": True, "font_size": 14}),
            "label": wb.add_format({"bold": True}),
            "head": wb.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1,
                                   "align": "center", "valign": "vcenter", "text_wrap": True}),
            "text": wb.add_format({"border": 1}),
            "num": wb.add_format({"border": 1, "num_format": "#,##0.00"}),
            "int": wb.add_format({"border": 1, "align": "center"}),
            "date": wb.add_format({"border": 1, "num_format": "dd/mm/yyyy", "align": "center"}),
            "tot_l": wb.add_format({"bold": True, "border": 1, "bg_color": "#F2F2F2"}),
            "tot_n": wb.add_format({"bold": True, "border": 1, "bg_color": "#F2F2F2",
                                    "num_format": "#,##0.00"}),
        }
        used = set()
        if len(self) > 1:
            used.add("รายการรวม")
            self._write_consumption_summary(wb.add_worksheet("รายการรวม"), fmt)
        for rec in self:
            sheet = re.sub(r"[\[\]:*?/\\]", "_", rec.name or "MC")[:31]
            while sheet in used:
                sheet = sheet[:28] + "_%d" % len(used)
            used.add(sheet)
            rec._write_consumption_sheet(wb.add_worksheet(sheet), fmt)
        wb.close()
        return buf.getvalue()

    def _write_consumption_summary(self, ws, fmt):
        """ชีทแรกเมื่อเลือกหลายใบ: 1 แถว = 1 บรรทัดสินค้า ไว้กรอง/pivot เทียบ stock card iGarage/AutoPart"""
        has_ref = "import_ref" in self._fields
        has_sku = "az_sku" in self.env["product.product"]._fields
        states = dict(self._fields["state"]._description_selection(self.env))
        cols = [("เลขที่", 16), ("วันที่เบิก", 11), ("สาขา", 10), ("สถานะ", 12)]
        if has_ref:
            cols.append(("อ้างอิงการดึงข้อมูล", 24))
        cols.append(("เบิกไปใช้กับ", 26))
        if has_sku:
            cols.append(("SKU", 14))
        cols += [("รหัสสินค้า", 22), ("ชื่อสินค้า", 45), ("หน่วย", 8), ("จำนวนเบิก", 12), ("เบิกแล้ว (สุทธิ)", 13)]
        ws.write(0, 0, "ใบเบิกใช้วัสดุ รายการรวม %d ใบ" % len(self), fmt["title"])
        hr = 2
        for c, (name, width) in enumerate(cols):
            ws.write(hr, c, name, fmt["head"])
            ws.set_column(c, c, width)
        row = hr + 1
        nq = len(cols) - 2
        tot = [0.0, 0.0]
        for rec in self.sorted(lambda r: (r.warehouse_id.code or "", r.date or fields.Date.today(), r.name or "")):
            base = [
                (rec.name or "", fmt["text"]),
                (rec.date or "", fmt["date"] if rec.date else fmt["text"]),
                (rec.warehouse_id.code or "", fmt["text"]),
                (states.get(rec.state, rec.state), fmt["text"]),
            ]
            if has_ref:
                base.append((rec.import_ref or "", fmt["text"]))
            base.append((rec.purpose or "", fmt["text"]))
            for line in rec.line_ids:
                vals = list(base)
                if has_sku:
                    vals.append((line.product_id.az_sku or "", fmt["text"]))
                q = (line.product_uom_qty, line.qty_done)
                vals += [(line.product_id.default_code or "", fmt["text"]), (line.product_id.name or "", fmt["text"]),
                         (line.product_uom_id.name or "", fmt["text"])] + [(v, fmt["num"]) for v in q]
                for c, (v, f) in enumerate(vals):
                    ws.write(row, c, v, f)
                tot = [a + b for a, b in zip(tot, q)]
                row += 1
        ws.merge_range(row, 0, row, nq - 1, "รวม %d บรรทัด" % (row - hr - 1), fmt["tot_l"])
        for i, v in enumerate(tot):
            ws.write(row, nq + i, v, fmt["tot_n"])
        ws.autofilter(hr, 0, max(row - 1, hr), len(cols) - 1)
        ws.freeze_panes(hr + 1, 1)

    def _write_consumption_sheet(self, ws, fmt):
        self.ensure_one()
        state_label = dict(self._fields["state"]._description_selection(self.env)).get(self.state, self.state)
        header = [
            ("เลขที่", self.name or ""),
            ("สาขา / คลังที่เบิก", self.warehouse_id.name or ""),
            ("วันที่เบิก", self.date.strftime("%d/%m/%Y") if self.date else ""),
            ("ผู้เบิก", self.requester or ""),
            ("เบิกไปใช้กับ", self.purpose or ""),
            ("สถานะ", state_label),
            ("ผู้บันทึก", self.user_id.name or ""),
            ("ใบเบิก (CONS)", self.picking_id.name or ""),
            ("หมายเหตุ", self.note or ""),
        ]
        ws.write(0, 0, "%s - ใบเบิกใช้วัสดุ" % self.company_id.name, fmt["title"])
        row = 2
        for label, value in header:
            # ป้ายกินคอลัมน์ A-B (ลำดับ+รหัส) ค่าอยู่คอลัมน์ C ที่กว้างพอ
            ws.merge_range(row, 0, row, 1, label, fmt["label"])
            ws.write(row, 2, value)
            row += 1
        row += 1

        show_avail = self.state in ("draft", "confirmed")
        show_done = self.state == "done"
        has_sku = "az_sku" in self.env["product.product"]._fields
        cols = [("ลำดับ", 6)] + ([("SKU", 14)] if has_sku else []) + [("รหัสสินค้า", 22), ("ชื่อสินค้า", 45), ("หน่วย", 10)]
        nb = len(cols)  # คอลัมน์ข้อความก่อนตัวเลข
        if show_avail:
            cols.append(("คงเหลือที่สาขา", 13))
        cols.append(("จำนวนเบิก", 12))
        if show_done:
            cols.append(("เบิกแล้ว (สุทธิ)", 13))
        for c, (name, width) in enumerate(cols):
            ws.write(row, c, name, fmt["head"])
            ws.set_column(c, c, width)
        ws.set_row(row, 24)
        first = row + 1
        row = first

        totals = {}
        for i, line in enumerate(self.line_ids, 1):
            values = [(i, fmt["int"])] + ([(line.product_id.az_sku or "", fmt["text"])] if has_sku else []) + [
                (line.product_id.default_code or "", fmt["text"]),
                (line.product_id.name or "", fmt["text"]),
                (line.product_uom_id.name or "", fmt["text"]),
            ]
            if show_avail:
                values.append((line.qty_available, fmt["num"]))
            values.append((line.product_uom_qty, fmt["num"]))
            if show_done:
                values.append((line.qty_done, fmt["num"]))
            for c, (value, f) in enumerate(values):
                ws.write(row, c, value, f)
                if c >= nb and cols[c][0] != "คงเหลือที่สาขา":
                    totals[c] = totals.get(c, 0.0) + value
            row += 1

        ws.merge_range(row, 0, row, nb - 1, "รวม %d รายการ" % len(self.line_ids), fmt["tot_l"])
        for c in range(nb, len(cols)):
            if c in totals:
                ws.write(row, c, totals[c], fmt["tot_n"])
            else:
                ws.write(row, c, "", fmt["tot_l"])
        ws.freeze_panes(first, 0)
