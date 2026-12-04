from odoo import api, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _visible_menu_ids(self, debug=False):
        """Supervisors ticked "เห็นเฉพาะแอปงานบุคคล" get a home screen with one app.

        Menus can only be granted to groups, never withheld from one, so Discuss,
        Time Off, Approvals and the rest — open to every internal user — are cut
        here instead. Admins are never cut down, so nobody locks out Settings.
        """
        visible = super()._visible_menu_ids(debug)
        user = self.env.user
        if user.has_group("autozone_hr_recruitment.group_hr_app_only") and not user.has_group("base.group_system"):
            root = self.env.ref("autozone_hr_recruitment.menu_hr_approval_root", raise_if_not_found=False)
            if root:
                tree = self.sudo().with_context(**{"ir.ui.menu.full_list": True}).search([("id", "child_of", root.id)])
                visible = visible & frozenset(tree.ids)
        return visible
