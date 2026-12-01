import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

WATCH_FIELDS = {
    "compute_price", "fixed_price", "percent_price", "price_discount", "price_surcharge",
    "base", "min_quantity", "product_tmpl_id", "product_id", "applied_on", "pricelist_id",
}


class ProductPricelistItem(models.Model):
    _inherit = "product.pricelist.item"

    def _az_is_product_rule(self):
        return self.applied_on in ("1_product", "0_product_variant") and (
            self.product_tmpl_id or self.product_id)

    def _az_price_state(self):
        """คืน (จำนวนเงินถ้าเป็นราคาตายตัว หรือ None, คำอธิบาย)"""
        self.ensure_one()
        if self.compute_price == "fixed":
            amount, text = self.fixed_price, None
        elif self.compute_price == "percentage":
            amount, text = None, "ลด %s%%" % ("%g" % self.percent_price)
        else:
            text = "สูตร (ฐาน %s ลด %g%% + %s)" % (self.base, self.price_discount, self.price_surcharge)
            amount = None
        if self.min_quantity and self.min_quantity > 1:
            text = ((text + " ") if text else "") + "ขั้นต่ำ %g" % self.min_quantity
        return amount, text

    def _az_log_vals(self, old_state, new_state, action_text=None):
        Log = self.env["az.product.change.log"]
        self.ensure_one()
        label = "Pricelist %s" % (self.pricelist_id.name or "")
        old_amt, old_txt = old_state if old_state else (None, None)
        new_amt, new_txt = new_state if new_state else (None, None)
        if (old_state is None or old_amt is not None) and (new_state is None or new_amt is not None):
            # ราคาตายตัวทั้งคู่ (หรือสร้าง/ลบ) -> แสดงเป็นจำนวนเงิน
            extra = action_text or ""
            if new_txt:
                extra = (extra + " " + new_txt).strip()
            vals = Log._prepare_price("pricelist", old_amt, new_amt, label=label, extra=extra or None)
        else:
            def show(amt, txt):
                if amt is None and txt is None:
                    return "-"
                base = "%s บาท" % "{:,.2f}".format(amt) if amt is not None else ""
                return (base + " " + (txt or "")).strip()
            vals = {
                "change_type": "pricelist",
                "is_price": True,
                "old_value": show(old_amt, old_txt),
                "new_value": show(new_amt, new_txt),
                "old_amount": old_amt or 0.0,
                "new_amount": new_amt or 0.0,
                "detail": ("%s: %s -> %s %s" % (label, show(old_amt, old_txt), show(new_amt, new_txt),
                                                action_text or "")).strip(),
            }
            if old_amt is not None and new_amt is not None:
                vals["diff_amount"] = new_amt - old_amt
        vals["pricelist_id"] = self.pricelist_id.id
        vals.update(Log._product_snapshot(template=self.product_tmpl_id or self.product_id.product_tmpl_id,
                                          product=self.product_id or None))
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        logs = []
        try:
            for rec in records:
                if rec._az_is_product_rule():
                    logs.append(rec._az_log_vals(None, rec._az_price_state(), "(เพิ่มราคาใหม่)"))
        except Exception:
            _logger.exception("custom_product_change_report: pricelist create log failed")
            logs = []
        self.env["az.product.change.log"]._write_logs(logs)
        return records

    def write(self, vals):
        if not (WATCH_FIELDS & vals.keys()) or self.env.context.get("az_no_change_log"):
            return super().write(vals)
        before = {}
        try:
            before = {rec.id: (rec._az_is_product_rule(), rec._az_price_state()) for rec in self}
        except Exception:
            _logger.exception("custom_product_change_report: pricelist snapshot failed")
        res = super().write(vals)
        logs = []
        try:
            for rec in self:
                if rec.id not in before:
                    continue
                was_rule, old_state = before[rec.id]
                if not rec._az_is_product_rule():
                    continue
                new_state = rec._az_price_state()
                if was_rule and old_state == new_state:
                    continue
                logs.append(rec._az_log_vals(old_state if was_rule else None, new_state))
        except Exception:
            _logger.exception("custom_product_change_report: pricelist write log failed")
            logs = []
        self.env["az.product.change.log"]._write_logs(logs)
        return res

    def unlink(self):
        logs = []
        if not self.env.context.get("az_no_change_log"):
            try:
                for rec in self:
                    if rec._az_is_product_rule():
                        logs.append(rec._az_log_vals(rec._az_price_state(), None, "(ลบราคา)"))
            except Exception:
                _logger.exception("custom_product_change_report: pricelist unlink log failed")
                logs = []
        res = super().unlink()
        self.env["az.product.change.log"]._write_logs(logs)
        return res
