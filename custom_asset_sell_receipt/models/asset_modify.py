# -*- coding: utf-8 -*-
from odoo import fields, models


class AssetModify(models.TransientModel):
    _inherit = 'asset.modify'

    # Standard Odoo only lists Customer Invoices (out_invoice). Autozone sells
    # disposed assets with Sales Receipts (CT numbers, journal RCV = out_receipt),
    # so allow both. The sale logic itself only uses the selected lines' balance
    # and account, which work the same for receipts.
    invoice_ids = fields.Many2many(
        domain="[('move_type', 'in', ('out_invoice', 'out_receipt')), ('state', '=', 'posted')]",
    )
