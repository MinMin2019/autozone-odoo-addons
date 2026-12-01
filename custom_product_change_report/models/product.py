import logging

from odoo import fields, models
from odoo.tools import float_compare

_logger = logging.getLogger(__name__)

# field -> change_type
TEMPLATE_FIELDS = {"list_price": "sale_price", "name": "name", "categ_id": "category"}
PRODUCT_FIELDS = {"standard_price": "cost", "default_code": "default_code", "barcode": "barcode"}


def _snapshot(records, vals, field_map):
    tracked = [f for f in field_map if f in vals and f in records._fields]
    if not tracked or records.env.context.get("az_no_change_log"):
        return None
    try:
        return tracked, {rec.id: {f: rec[f] for f in tracked} for rec in records}
    except Exception:
        _logger.exception("custom_product_change_report: snapshot failed")
        return None


def _collect(records, snap, field_map, snapshot_fn):
    Log = records.env["az.product.change.log"]
    prec = records.env["decimal.precision"].precision_get("Product Price")
    tracked, old_values = snap
    vals_list = []
    for rec in records:
        old_rec = old_values.get(rec.id)
        if old_rec is None:
            continue
        for fname in tracked:
            ctype = field_map[fname]
            old, new = old_rec[fname], rec[fname]
            field = rec._fields[fname]
            if field.type == "float":
                if float_compare(old or 0.0, new or 0.0, precision_digits=prec) == 0:
                    continue
                vals = Log._prepare_price(ctype, old or 0.0, new or 0.0)
            elif field.type == "many2one":
                if old == new:
                    continue
                vals = Log._prepare_text(ctype, old.display_name, new.display_name)
            else:
                if (old or "") == (new or ""):
                    continue
                vals = Log._prepare_text(ctype, old, new)
            vals.update(snapshot_fn(rec))
            vals_list.append(vals)
    return vals_list


class ProductTemplate(models.Model):
    _inherit = "product.template"

    az_change_log_count = fields.Integer("ประวัติแก้ไข", compute="_compute_az_change_log_count")

    def _compute_az_change_log_count(self):
        data = self.env["az.product.change.log"].sudo()._read_group(
            [("product_tmpl_id", "in", self.ids)], ["product_tmpl_id"], ["__count"])
        counts = {tmpl.id: n for tmpl, n in data}
        for rec in self:
            rec.az_change_log_count = counts.get(rec.id, 0)

    def action_view_az_change_log(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "custom_product_change_report.action_az_product_change_log")
        action["domain"] = [("product_tmpl_id", "=", self.id)]
        action["context"] = {"search_default_not_system": 0}
        action["name"] = "ประวัติแก้ไข: %s" % self.display_name
        return action

    def write(self, vals):
        snap = _snapshot(self, vals, TEMPLATE_FIELDS)
        res = super().write(vals)
        if snap:
            Log = self.env["az.product.change.log"]
            try:
                logs = _collect(self, snap, TEMPLATE_FIELDS,
                                lambda rec: Log._product_snapshot(template=rec))
            except Exception:
                _logger.exception("custom_product_change_report: template compare failed")
                logs = []
            Log._write_logs(logs)
        return res


class ProductProduct(models.Model):
    _inherit = "product.product"

    def write(self, vals):
        snap = _snapshot(self, vals, PRODUCT_FIELDS)
        res = super().write(vals)
        if snap:
            Log = self.env["az.product.change.log"]
            try:
                logs = _collect(self, snap, PRODUCT_FIELDS,
                                lambda rec: Log._product_snapshot(product=rec))
            except Exception:
                _logger.exception("custom_product_change_report: product compare failed")
                logs = []
            Log._write_logs(logs)
        return res
