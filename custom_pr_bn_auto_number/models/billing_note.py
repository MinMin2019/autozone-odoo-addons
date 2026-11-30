from odoo import api, fields, models


class CustomerBillingNote(models.Model):
    _name = "customer.billing.note"
    _inherit = ["customer.billing.note", "az.monthly.doc.number"]

    _az_seq_code = "customer.billing.note"
    _az_letters = "BN"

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
