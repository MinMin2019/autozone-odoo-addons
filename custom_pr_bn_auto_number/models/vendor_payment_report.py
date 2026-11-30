from odoo import api, fields, models


class VendorPaymentReport(models.Model):
    _name = "vendor.payment.report"
    _inherit = ["vendor.payment.report", "az.monthly.doc.number"]

    _az_seq_code = "vendor.payment.report"
    _az_letters = "PR"

    name = fields.Char(tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        return super().create(self._az_prepare_create_vals(vals_list))

    def write(self, vals):
        self._az_check_rename(vals)
        renumber = self._az_records_to_renumber(vals)
        res = super().write(vals)
        renumber._az_renumber()
        return res
