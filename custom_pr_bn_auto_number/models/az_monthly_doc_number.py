# -*- coding: utf-8 -*-
"""เลขที่เอกสาร PR / BN ออกอัตโนมัติรายเดือน (ใช้ร่วมกันทั้ง 2 แบบ)

* ตัวนับแยกรายเดือน (ir.sequence.date_range 1 ช่วง = 1 เดือน) prefix ``PR%(range_y)s%(range_month)s``
  เดือนของเลข = เดือนของ "วันที่" บนเอกสาร (ไม่ใช่วันที่กดบันทึก) คีย์ย้อนหลังจึงได้เลขของเดือนนั้น
* เดือนที่เพิ่งเริ่มใช้ตัวนับ: เริ่มต่อจากเลขสูงสุดที่มีใช้แล้วในเดือนนั้น (รวมเลขที่เคยพิมพ์เอง)
  หลังจากนั้นตัวนับเดินเอง ถ้าเจอเลขที่ถูกใช้แล้วจะข้ามไปเลขถัดไป
* ตัวนับแบบ no_gap: บันทึกไม่สำเร็จ (เช่นติด validation) เลขไม่หาย ไม่เกิดเลขโดด
* แก้เลขเองไม่ได้ (หน้าจอ readonly + ฝั่ง server บล็อก) ยกเว้นสคริปต์ที่ส่ง context ``az_allow_doc_rename``
* แก้ "วันที่" ของใบร่างเป็นเดือนอื่น -> ออกเลขใหม่ของเดือนนั้นให้ (เลขเดิมจะว่างไว้ 1 เลข)
  ทุกการเปลี่ยนเลขบันทึกลง chatter

หมายเหตุ: create/write ต้องอยู่ใน class ของโมเดลจริง (ไม่ใช่ใน mixin นี้) เพราะ mixin อยู่ท้าย MRO
ถ้าวางไว้ที่นี่ create เดิมของโมดูลต้นทางจะออกเลขแบบไม่สนวันที่ไปก่อน
"""
import calendar
import logging
import re
from datetime import date, datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

NEW_NAMES = ("New", "new", "NEW", "/", "", False, None)


class AzMonthlyDocNumber(models.AbstractModel):
    _name = "az.monthly.doc.number"
    _description = "Monthly auto document number (PR / BN)"

    _az_seq_code = None   # code ของ ir.sequence
    _az_letters = None    # ตัวอักษรหน้าเลข เช่น PR / BN

    # ------------------------------------------------------------------ helpers
    @api.model
    def _az_to_date(self, value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if value:
            return fields.Date.to_date(value)
        return fields.Date.context_today(self)

    def _az_name_month(self):
        """(ปี 2 หลัก, เดือน) จากเลขที่ปัจจุบัน หรือ None ถ้าไม่ตรงรูปแบบ"""
        self.ensure_one()
        m = re.match(r"^%s(\d{2})(\d{2})\d+$" % re.escape(self._az_letters), (self.name or "").strip())
        return m and (int(m.group(1)), int(m.group(2)))

    @api.model
    def _az_sequence(self):
        return self.env["ir.sequence"].sudo().search(
            [("code", "=", self._az_seq_code), ("company_id", "in", [self.env.company.id, False])],
            order="company_id", limit=1)

    def _az_name_used(self, name):
        self.flush_model(["name"])
        self.env.cr.execute(
            'SELECT 1 FROM "%s" WHERE lower(trim(name)) = lower(%%s) LIMIT 1' % self._table, (name,))
        return bool(self.env.cr.fetchone())

    @api.model
    def _az_prepare_month_range(self, seq, dt):
        """ถ้ายังไม่มีช่วงตัวนับของเดือนนั้น ให้สร้าง (1 เดือน) เริ่มต่อจากเลขสูงสุดที่ใช้แล้วในเดือนนั้น
        (ไม่ดึงตัวนับไปตามเลขสูงสุดทุกครั้ง กันพิมพ์เลขผิดล่วงหน้าแล้วตัวนับกระโดดตาม)"""
        DateRange = self.env["ir.sequence.date_range"].sudo()
        if DateRange.search_count([("sequence_id", "=", seq.id), ("date_from", "<=", dt), ("date_to", ">=", dt)], limit=1):
            return
        first = dt.replace(day=1)
        last = dt.replace(day=calendar.monthrange(dt.year, dt.month)[1])
        before = DateRange.search([("sequence_id", "=", seq.id), ("date_to", ">=", first), ("date_to", "<", dt)],
                                  order="date_to desc", limit=1)
        after = DateRange.search([("sequence_id", "=", seq.id), ("date_from", "<=", last), ("date_from", ">", dt)],
                                 order="date_from asc", limit=1)
        if before:
            first = fields.Date.add(before.date_to, days=1)
        if after:
            last = fields.Date.subtract(after.date_from, days=1)
        prefix, suffix = seq._get_prefix_suffix(date=first, date_range=first)
        self.flush_model(["name"])
        self.env.cr.execute(
            'SELECT max(substring(trim(name) FROM %%s)::int) FROM "%s" WHERE trim(name) ~ %%s' % self._table,
            (r"^%s(\d+)%s$" % (re.escape(prefix), re.escape(suffix)),
             r"^%s\d{%d,}%s$" % (re.escape(prefix), seq.padding, re.escape(suffix))))
        max_used = self.env.cr.fetchone()[0] or 0
        _logger.info("%s sequence: new range %s..%s starts at %s (highest used %s%0*d)",
                     self._az_letters, first, last, max_used + 1, prefix, seq.padding, max_used)
        DateRange.create({"sequence_id": seq.id, "date_from": first, "date_to": last,
                          "number_next": max_used + 1, "number_next_actual": max_used + 1})

    @api.model
    def _az_next_name(self, doc_date):
        dt = self._az_to_date(doc_date)
        seq = self._az_sequence()
        if not seq:
            raise UserError(_("ไม่พบตัวนับเลขเอกสาร (%s) กรุณาแจ้งฝ่ายไอที") % self._az_seq_code)
        self._az_prepare_month_range(seq, dt)
        name = False
        for _i in range(500):
            name = seq._next(sequence_date=dt)
            if not self._az_name_used(name):
                return name
            _logger.warning("%s sequence gave already-used number %s -> skip", self._az_letters, name)
        raise UserError(_("ออกเลขเอกสารไม่ได้: เลขของเดือนนี้ถูกใช้ไปแล้วต่อเนื่องเกิน 500 เลข (%s) "
                          "กรุณาแจ้งฝ่ายไอที") % name)

    @api.model
    def _az_setup_sequence(self):
        """เรียกตอนติดตั้ง/อัปเกรด: ตัวนับรายเดือน + prefix ตามเดือนของช่วงตัวนับ + no_gap
        ลบช่วงตัวนับรายปีที่ Odoo สร้างเองไว้ (ช่วงที่ยาวเกิน 31 วัน) เพื่อให้สร้างรายเดือนแทน"""
        prefix = "%s%%(range_y)s%%(range_month)s" % self._az_letters
        for seq in self.env["ir.sequence"].sudo().search([("code", "=", self._az_seq_code)]):
            vals = {}
            if seq.prefix != prefix:
                vals["prefix"] = prefix
            if not seq.use_date_range:
                vals["use_date_range"] = True
            if seq.implementation != "no_gap":
                vals["implementation"] = "no_gap"
            if vals:
                _logger.info("Setup %s sequence %s: %s", self._az_letters, seq.id, vals)
                seq.write(vals)
            yearly = seq.date_range_ids.filtered(lambda r: (r.date_to - r.date_from).days > 31)
            if yearly:
                _logger.info("Remove non-monthly ranges of %s sequence: %s", self._az_letters,
                             ["%s..%s" % (r.date_from, r.date_to) for r in yearly])
                yearly.unlink()

    # ------------------------------------------------------------------ used by create / write of the models
    @api.model
    def _az_prepare_create_vals(self, vals_list):
        keep = self.env.context.get("az_allow_doc_rename")
        for vals in vals_list:
            if keep and vals.get("name") not in NEW_NAMES:
                vals["name"] = vals["name"].strip()
                continue
            vals["name"] = self._az_next_name(vals.get("date"))
        return vals_list

    def _az_check_rename(self, vals):
        if "name" in vals and not self.env.context.get("az_allow_doc_rename"):
            changed = self.filtered(lambda r: r.name != vals["name"])
            if changed:
                raise UserError(_("เลขที่เอกสารระบบออกให้อัตโนมัติ แก้เองไม่ได้ (%s)")
                                % ", ".join(changed.mapped("name")))

    def _az_records_to_renumber(self, vals):
        """ใบร่างที่ถูกเปลี่ยนวันที่เป็นเดือนอื่น (เทียบกับเดือนในเลขที่ปัจจุบัน)"""
        if not vals.get("date") or self.env.context.get("az_keep_doc_number"):
            return self.browse()
        new_dt = self._az_to_date(vals["date"])
        target = (new_dt.year % 100, new_dt.month)
        return self.filtered(lambda r: r.state == "draft" and r._az_name_month() != target)

    def _az_renumber(self):
        for rec in self:
            old = rec.name
            new = rec._az_next_name(rec.date)
            rec.with_context(az_allow_doc_rename=True).write({"name": new})
            _logger.info("%s renumbered after date change: %s -> %s (id %s)", self._az_letters, old, new, rec.id)
