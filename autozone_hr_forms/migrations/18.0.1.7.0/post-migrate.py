"""ครั้งที่ 4 (119 วัน) + หัวข้อคะแนน 10 ข้อ ให้ใบติดตามทดลองงานเดิม (ถ้า migration ไม่รันบน prod
ใช้ run_probation_rounds.bat ในชุด deploy แทน — ตรรกะเดียวกัน _az_ensure_rounds)"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    added, scored = env["hr.probation"].with_context(active_test=False).search([])._az_ensure_rounds()
    _logger.info("probation rounds: added %s rounds, criteria on %s rounds", added, scored)
