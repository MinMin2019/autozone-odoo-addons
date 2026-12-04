import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Load อำเภอ/ตำบล and pick them for the addresses already typed in."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False, "tracking_disable": True})
    districts, subdistricts = env["autozone.th.district"]._az_load()
    stats = env["hr.employee"].search([])._az_match_th_address()
    _logger.info("autozone_hr_employee: %s districts, %s subdistricts; addresses %s",
                 districts, subdistricts, stats)
