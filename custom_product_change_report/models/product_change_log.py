import logging
import re

from odoo import api, fields, models
from odoo.tools import float_compare, float_is_zero

_logger = logging.getLogger(__name__)

CHANGE_TYPES = [
    ("sale_price", "แก้ไขราคาขาย"),
    ("cost", "แก้ไขราคาต้นทุน"),
    ("pricelist", "แก้ไขราคา Pricelist"),
    ("default_code", "แก้ไข Product (รหัสอ้างอิง)"),
    ("name", "แก้ไขชื่อสินค้า"),
    ("barcode", "แก้ไขบาร์โค้ด"),
    ("category", "เปลี่ยนหมวดสินค้า"),
]
PRICE_TYPES = ("sale_price", "cost", "pricelist")

SOURCES = [
    ("manual", "ผู้ใช้แก้เอง"),
    ("import", "นำเข้าไฟล์"),
    ("system", "ระบบคำนวณ (ต้นทุนเฉลี่ย/รับของ)"),
    ("history", "ประวัติย้อนหลัง"),
]

TYPE_LABEL = {
    "sale_price": "ราคาขาย",
    "cost": "ต้นทุน",
    "default_code": "รหัสอ้างอิง",
    "name": "ชื่อสินค้า",
    "barcode": "บาร์โค้ด",
    "category": "หมวด",
}

# "แก้ไขมูลค่าผลิตภัณฑ์ด้วยตนเอง (จาก 5.0 เป็น 5.6)" / "Product value manually modified (from 5.0 to 5.6)"
SVL_COST_RE = re.compile(r"\((?:from|จาก)\s+([-\d.,]+)\s+(?:to|เป็น)\s+([-\d.,]+)\)\s*$")


def _fmt_amount(value):
    return "{:,.2f}".format(value or 0.0)


class AzProductChangeLog(models.Model):
    _name = "az.product.change.log"
    _description = "ประวัติการแก้ไขสินค้า / ปรับราคา"
    _order = "date desc, id desc"
    _rec_name = "detail"

    date = fields.Datetime("วันที่ / เวลา", required=True, index=True, readonly=True,
                           default=fields.Datetime.now)
    user_id = fields.Many2one("res.users", "ผู้ดำเนินการ", index=True, readonly=True)
    company_id = fields.Many2one("res.company", "บริษัท", index=True, readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    product_tmpl_id = fields.Many2one("product.template", "สินค้า", index=True, readonly=True,
                                      ondelete="set null")
    product_id = fields.Many2one("product.product", "สินค้า (ตัวแปร)", index=True, readonly=True,
                                 ondelete="set null")
    categ_id = fields.Many2one("product.category", "หมวดสินค้า", index=True, readonly=True,
                               ondelete="set null")
    # เก็บค่า ณ ตอนแก้ไว้เป็นตัวหนังสือ — สินค้าถูกลบ/เปลี่ยนชื่อภายหลังก็ยังอ่านรายงานเก่าได้
    sku = fields.Char("รหัสสินค้า (SKU)", index=True, readonly=True)
    product_name = fields.Char("ชื่อสินค้า", readonly=True)
    default_code = fields.Char("Product (รหัสอ้างอิง)", index=True, readonly=True)
    change_type = fields.Selection(CHANGE_TYPES, "ประเภทการดำเนินการ", required=True, index=True,
                                   readonly=True)
    source = fields.Selection(SOURCES, "ที่มา", required=True, default="manual", index=True,
                              readonly=True)
    pricelist_id = fields.Many2one("product.pricelist", "Pricelist", readonly=True, ondelete="set null")
    old_value = fields.Char("ค่าเดิม", readonly=True)
    new_value = fields.Char("ค่าใหม่", readonly=True)
    old_amount = fields.Float("ราคาเดิม", digits="Product Price", readonly=True)
    new_amount = fields.Float("ราคาใหม่", digits="Product Price", readonly=True)
    diff_amount = fields.Float("ปรับราคา", digits="Product Price", readonly=True,
                               help="ราคาใหม่ - ราคาเดิม (เฉพาะรายการที่เป็นราคา)")
    diff_percent = fields.Float("ปรับ %", digits=(16, 2), readonly=True,
                                help="(ราคาใหม่ - ราคาเดิม) / ราคาเดิม x 100")
    is_price = fields.Boolean("เป็นการปรับราคา", readonly=True, index=True)
    detail = fields.Char("รายละเอียดการเปลี่ยนแปลง", readonly=True)

    # ------------------------------------------------------------------
    @api.model
    def _product_snapshot(self, template=None, product=None):
        template = template or (product and product.product_tmpl_id)
        if not product and template and len(template.product_variant_ids) == 1:
            product = template.product_variant_ids
        sku = ""
        if template and "az_sku" in template._fields:
            sku = template.az_sku or ""
        code = (product.default_code if product else template.default_code) if template else ""
        return {
            "product_tmpl_id": template.id if template else False,
            "product_id": product.id if product else False,
            "categ_id": template.categ_id.id if template else False,
            "sku": sku,
            "product_name": template.name if template else "",
            "default_code": code or "",
        }

    @api.model
    def _source_from_context(self):
        ctx = self.env.context
        if ctx.get("disable_auto_svl"):
            return "system"
        if ctx.get("import_file"):
            return "import"
        return "manual"

    @api.model
    def _prepare_price(self, change_type, old, new, label=None, extra=None):
        """vals สำหรับรายการราคา: old/new เป็น float หรือ None (ไม่มีค่า เช่น สร้าง/ลบ)"""
        label = label or TYPE_LABEL.get(change_type, "")
        diff = (new or 0.0) - (old or 0.0) if old is not None and new is not None else 0.0
        pct = (diff / old * 100.0) if old and not float_is_zero(old, 6) else 0.0
        old_txt = _fmt_amount(old) if old is not None else "-"
        new_txt = _fmt_amount(new) if new is not None else "-"
        detail = "%s: %s -> %s บาท" % (label, old_txt, new_txt)
        if old is not None and new is not None:
            detail += " (%s%s บาท)" % ("+" if diff >= 0 else "", _fmt_amount(diff))
        if extra:
            detail += " " + extra
        return {
            "change_type": change_type,
            "is_price": True,
            "old_value": old_txt,
            "new_value": new_txt,
            "old_amount": old or 0.0,
            "new_amount": new or 0.0,
            "diff_amount": diff,
            "diff_percent": pct,
            "detail": detail,
        }

    @api.model
    def _prepare_text(self, change_type, old, new):
        old = old or "-"
        new = new or "-"
        return {
            "change_type": change_type,
            "is_price": False,
            "old_value": old,
            "new_value": new,
            "detail": "แก้ไข %s %s -> %s" % (TYPE_LABEL.get(change_type, ""), old, new),
        }

    @api.model
    def _write_logs(self, vals_list):
        """สร้าง log แบบไม่ให้พังลากงานหลัก — savepoint กัน SQL error ทำ transaction abort"""
        if not vals_list or self.env.context.get("az_no_change_log"):
            return
        try:
            with self.env.cr.savepoint():
                for vals in vals_list:
                    vals.setdefault("user_id", self.env.uid)
                    vals.setdefault("company_id", self.env.company.id)
                    vals.setdefault("source", self._source_from_context())
                self.sudo().create(vals_list)
        except Exception:
            _logger.exception("custom_product_change_report: cannot write change log")

    # ------------------------------------------------------------------
    # ประวัติย้อนหลัง (เรียกตอนติดตั้ง หรือเรียกเองจาก odoo shell)
    @api.model
    def _backfill_history(self):
        Log = self.sudo()
        if Log.search_count([("source", "=", "history")]):
            _logger.info("custom_product_change_report: history already imported, skip")
            return 0
        cr = self.env.cr
        prec = self.env["decimal.precision"].precision_get("Product Price")
        vals_list = []

        # 1) ราคาขาย: list_price มี tracking=True อยู่แล้ว -> mail.tracking.value
        cr.execute("""
            SELECT m.date, m.create_uid, m.res_id, v.old_value_float, v.new_value_float,
                   u.id AS author_user
              FROM mail_tracking_value v
              JOIN mail_message m ON m.id = v.mail_message_id
              JOIN ir_model_fields f ON f.id = v.field_id
              LEFT JOIN LATERAL (SELECT id FROM res_users WHERE partner_id = m.author_id
                                 ORDER BY id LIMIT 1) u ON TRUE
             WHERE m.model = 'product.template' AND f.model = 'product.template'
               AND f.name = 'list_price'
        """)
        rows = cr.fetchall()
        templates = self.env["product.template"].with_context(active_test=False).browse(
            list({r[2] for r in rows})).exists()
        tmpl_ok = set(templates.ids)
        for date, create_uid, res_id, old, new, author_user in rows:
            if float_compare(old or 0.0, new or 0.0, precision_digits=prec) == 0:
                continue
            tmpl = self.env["product.template"].browse(res_id) if res_id in tmpl_ok else None
            vals = self._product_snapshot(template=tmpl) if tmpl else {"product_name": "(ลบแล้ว id %s)" % res_id}
            vals.update(self._prepare_price("sale_price", old or 0.0, new or 0.0))
            vals.update({"date": date, "user_id": author_user or create_uid, "source": "history",
                         "company_id": self.env.company.id})
            vals_list.append(vals)

        # 2) ต้นทุน: เฉพาะที่แก้ตอนมีของในสต็อก (Odoo สร้าง valuation layer ปรับมูลค่า)
        layers = self.env["stock.valuation.layer"].sudo().search(
            [("stock_move_id", "=", False), ("quantity", "=", 0)])
        for layer in layers:
            m = SVL_COST_RE.search(layer.description or "")
            if not m:
                continue
            try:
                old = float(m.group(1).replace(",", ""))
                new = float(m.group(2).replace(",", ""))
            except ValueError:
                continue
            vals = self._product_snapshot(product=layer.product_id)
            vals.update(self._prepare_price("cost", old, new))
            vals.update({"date": layer.create_date, "user_id": layer.create_uid.id, "source": "history",
                         "company_id": layer.company_id.id})
            vals_list.append(vals)

        if vals_list:
            Log.create(vals_list)
        _logger.info("custom_product_change_report: imported %s history rows", len(vals_list))
        return len(vals_list)
