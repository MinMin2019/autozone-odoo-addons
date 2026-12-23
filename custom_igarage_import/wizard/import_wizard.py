import calendar
from collections import OrderedDict, defaultdict
from datetime import date, datetime, time, timedelta

import pytz

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

BAD_QTY = 4e9          # บั๊ก iGarage: จำนวน 4,294,967,295
DO_SENT = (2, 3)        # delivery_order_statuses: 2 รอรับ, 3 รับแล้ว (ข้าม 1 รออนุมัติ, 4 ยกเลิก)
ITEM_CANCEL = 4


# DO ไปคลังตัดใช้ส่วนกลาง (OTH/RMA) ถึง 4 พ.ย. 2569 ลงเป็นใบเบิกตอนปรับสต็อกแล้ว (MC20261100277/278)
STOCKFIX_HO_CUTOFF = date(2026, 11, 5)


def _month_range(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


class IgarageImportWizard(models.TransientModel):
    _name = "az.igarage.import.wizard"
    _description = "ดึงข้อมูลจาก iGarage / AutoPart เป็นดราฟ"

    mode = fields.Selection([
        ("transfer", "ใบโอนสาขา จากใบส่งของ (DO) iGarage"),
        ("cons_igarage", "ใบเบิกรายเดือน จาก iGarage (สาขา)"),
        ("cons_autopart", "ใบเบิกรายเดือน จาก AutoPart (ATP)"),
    ], required=True, default="transfer")
    date_from = fields.Date("ตั้งแต่วันที่", default=lambda s: fields.Date.context_today(s).replace(day=1))
    date_to = fields.Date("ถึงวันที่", default=fields.Date.context_today)
    month = fields.Char("เดือน (YYYY-MM)", default=lambda s: fields.Date.context_today(s).strftime("%Y-%m"))
    cutoff_at = fields.Datetime(
        "ตัดยอดถึง (วันที่-เวลา)",
        help="ใบเบิก: ดึงยอดเบิกถึงเวลานี้ (ไม่รวมเวลานี้) — วันที่นับสต็อกให้พิมพ์เวลาเริ่มนับ "
             "แล้วยืนยันใบเบิกก่อนกดปรับปรุงสต็อก ; เว้นว่าง = ถึงสิ้นเดือน (หรือถึงตอนนี้ถ้ายังไม่สิ้นเดือน). "
             "กดดึงครั้งต่อไประบบดึงต่อจากช่วงที่ยืนยันแล้วเอง ไม่ซ้ำ. AutoPart เก็บแค่วันที่: "
             "พิมพ์เวลา = รวมทั้งวันนั้น, พิมพ์ 00:00 = ถึงสิ้นวันก่อนหน้า")
    warehouse_ids = fields.Many2many("stock.warehouse", string="เฉพาะสาขา", help="เว้นว่าง = ทุกสาขาที่จับคู่ไว้")
    min_date = fields.Date("ใบโอน: ห้ามดึงก่อนวันที่", default=date(2026, 11, 5), readonly=True,
                           help="ใบโอนถึง 4 พ.ย. 2569 และใบเบิกถึง ต.ค. 2569 ลงจากการนับสต็อกแล้ว")
    state = fields.Selection([("draft", "ตั้งค่า"), ("done", "ผลการดึง")], default="draft")
    result_html = fields.Html("ผลการดึง", readonly=True, sanitize=False)
    transfer_ids = fields.Many2many("az.branch.transfer", string="ใบโอนที่สร้าง")
    consumption_ids = fields.Many2many("az.branch.consumption", string="ใบเบิกที่สร้าง")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if self.env.context.get("default_mode"):
            res["mode"] = self.env.context["default_mode"]
        return res

    # ---------------------------------------------------------------- helpers
    def _maps(self):
        M = self.env["az.igarage.warehouse.map"].search([])
        central = M.filtered("is_central")
        if not central:
            raise UserError(_("ยังไม่ได้กำหนดคลังกลาง (AZG) ในตารางจับคู่คลัง iGarage"))
        return M, central

    def _product_finder(self):
        PP = self.env["product.product"].with_context(active_test=False)
        cache = {}

        def find(sku, name):
            key = (sku or "", name or "")
            if key not in cache:
                p = PP.browse()
                if sku:
                    p = PP.search([("product_tmpl_id.az_sku", "=", sku), ("active", "=", True)], limit=1) or \
                        PP.search([("product_tmpl_id.az_sku", "=", sku)], limit=1)
                if not p and name:
                    p = PP.search([("default_code", "=", name.strip())], limit=1) or PP.search([("name", "=", name.strip())], limit=1)
                cache[key] = p if (p and p.is_storable) else False
                if p and not p.is_storable:
                    cache[key] = "nonstock"
            return cache[key]
        return find

    def _check_dates(self, d0, minimum=None):
        minimum = minimum or self.min_date
        if d0 < minimum:
            raise UserError(_("ห้ามดึงข้อมูลก่อนวันที่ %s (ช่วงก่อนหน้านี้ลงจากการนับสต็อกแล้ว)") % minimum.strftime("%d/%m/%Y"))

    def _html(self, title, created, rows_skip, unmatched, nonstock, warn, updated=None, mismatch=None):
        head = Markup("สร้างดราฟ %s ใบ") % created
        if updated:
            head += Markup(" / อัปเดตร่างตาม DO ล่าสุด %s ใบ") % len(updated)
        h = [Markup("<h4>%s</h4>") % title, Markup("<p><b>%s</b></p>") % head]
        def block(head, items):
            if items:
                h.append(Markup("<p><b>%s</b> (%s)</p><ul>") % (head, len(items)))
                for it in items[:300]:
                    h.append(Markup("<li>%s</li>") % it)
                h.append(Markup("</ul>"))
        block("⚠️ ใบโอนไม่ตรงกับ DO ใน iGarage — ระบบไม่ได้แก้ให้ ต้องตรวจ/แก้เอง", mismatch or [])
        block("อัปเดตใบร่างตาม DO ล่าสุด", updated or [])
        block("ข้าม", rows_skip)
        block("สินค้าจับคู่กับ Odoo ไม่ได้ (ไม่ได้ใส่ในดราฟ)", unmatched)
        block("สินค้าไม่ได้คุมสต็อกใน Odoo (ไม่ได้ใส่)", nonstock)
        block("ควรตรวจ", warn)
        return Markup("").join(h)

    def _done(self, html):
        self.write({"state": "done", "result_html": html})
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id, "view_mode": "form", "target": "new"}

    # ---------------------------------------------------------------- actions
    def action_import(self):
        self.ensure_one()
        return getattr(self, "_import_" + self.mode)()

    def _import_transfer(self):
        if not (self.date_from and self.date_to) or self.date_from > self.date_to:
            raise UserError(_("กรุณาระบุช่วงวันที่ให้ถูกต้อง"))
        self._check_dates(self.date_from)
        M, central = self._maps()
        wmap = {m.igarage_wh_id: m for m in M}
        cids = central.mapped("igarage_wh_id")
        only = set(self.warehouse_ids.ids)
        conn = self.env["az.igarage.connector"].igarage_connect()
        try:
            cur = conn.cursor()
            ph = ",".join(["%s"] * len(cids))
            cur.execute(f"""
                select o.id, o.reference, o.date, o.from_warehouse_id, o.to_warehouse_id, o.delivery_order_status_id,
                       coalesce(cs.sku,''), cs.name, i.amount_sent, i.amount_recieved, i.amount_lost
                from delivery_orders o join delivery_items i on i.delivery_order_id=o.id
                join consumables cs on cs.id=i.consumable_id
                where o.date between %s and %s and o.is_active=1 and o.delivery_order_status_id in (2,3)
                  and coalesce(i.delivery_item_status_id,0)<>{ITEM_CANCEL}
                  and (o.from_warehouse_id in ({ph}) or o.to_warehouse_id in ({ph}))
                order by o.date, o.id""", [self.date_from, self.date_to] + cids + cids)
            rows = cur.fetchall()
        finally:
            conn.close()
        dos = OrderedDict()
        for oid, ref, d, fw, tw, st, sku, name, sent, rec, lost in rows:
            dos.setdefault(ref, dict(date=d, fw=fw, tw=tw, st=st, items=[]))["items"].append((sku, name, float(sent or 0), float(rec or 0), float(lost or 0)))
        T = self.env["az.branch.transfer"]
        find = self._product_finder()
        created, updated, skip, unmatched, nonstock, warn = T.browse(), T.browse(), [], set(), set(), []
        mismatch = []
        for ref, o in dos.items():
            out = o["fw"] in cids
            other = wmap.get(o["tw"] if out else o["fw"])
            hub = wmap.get(o["fw"] if out else o["tw"])
            if other and other.is_central_use:
                continue        # ส่งไป OTH/RMA = เบิกใช้ส่วนกลาง → ดึงผ่านใบเบิก H.O.
            if not other or other.is_central:
                skip.append(_("%s: คลังปลายทาง/ต้นทางใน iGarage (%s) ยังไม่ได้จับคู่กับ Odoo") % (ref, o["tw"] if out else o["fw"]))
                continue
            if only and other.warehouse_id.id not in only:
                continue
            # แปลงรายการ DO เป็นบรรทัด Odoo ก่อน (ใช้ทั้งสร้างใหม่และเทียบกับใบที่ดึงไว้แล้ว)
            lines, o_unmatched, o_nonstock, o_warn = defaultdict(float), set(), set(), []
            for sku, name, sent, rec, lost in o["items"]:
                if sent <= 0 or sent >= BAD_QTY:
                    if sent >= BAD_QTY:
                        o_warn.append(_("%s: %s จำนวนผิดปกติ (%s) ไม่ได้ใส่") % (ref, name, sent))
                    continue
                p = find(sku, name)
                if isinstance(p, str):  # "nonstock"
                    o_nonstock.add("%s %s" % (sku, name))
                    continue
                if not p:
                    o_unmatched.add("%s %s (%s)" % (sku or "-", name, ref))
                    continue
                lines[p.id] += sent
                if lost:
                    o_warn.append(_("%s: %s สาขาแจ้งของหาย %s") % (ref, name, lost))

            existing = T.search([("igarage_do_ref", "=", ref), ("state", "!=", "cancel")])
            if existing:
                res = self._sync_existing(existing, ref, o, other, lines)
                if res == "updated":
                    updated |= existing
                    unmatched |= o_unmatched
                    nonstock |= o_nonstock
                    warn.extend(o_warn)
                elif res:
                    mismatch.append(res)
                else:
                    skip.append(_("%s: ดึงมาแล้ว (%s) รายการตรงกับ DO") % (ref, ", ".join(existing.mapped("name"))))
                continue
            unmatched |= o_unmatched
            nonstock |= o_nonstock
            warn.extend(o_warn)
            if not lines:
                skip.append(_("%s: ไม่มีรายการที่จับคู่ได้") % ref)
                continue
            same = T.search_count([("igarage_do_ref", "=", False), ("state", "!=", "cancel"), ("date", "=", o["date"]),
                                   ("warehouse_id", "=", other.warehouse_id.id), ("direction", "=", "out" if out else "return")])
            if same:
                warn.append(_("%s: มีใบโอนที่คีย์เองใน Odoo วันเดียวกันไปคลังเดียวกันอยู่แล้ว %s ใบ — ตรวจว่าซ้ำหรือไม่") % (ref, same))
            st = {2: "รอรับ", 3: "รับแล้ว"}.get(o["st"], str(o["st"]))
            created |= T.create({
                "direction": "out" if out else "return",
                "source_warehouse_id": hub.warehouse_id.id,
                "warehouse_id": other.warehouse_id.id,
                "date": o["date"],
                "igarage_do_ref": ref,
                "note": _("ดึงจาก iGarage %s (สถานะใน iGarage: %s)") % (ref, st),
                "line_ids": [(0, 0, {"product_id": pid, "product_uom_qty": q}) for pid, q in lines.items()],
            })
        mismatch.extend(self._check_vanished_dos(dos, wmap, only))
        self.transfer_ids = created | updated
        return self._done(self._html(_("ใบโอนจาก iGarage %s – %s") % (self.date_from.strftime("%d/%m/%Y"), self.date_to.strftime("%d/%m/%Y")),
                                     len(created), skip, sorted(unmatched), sorted(nonstock), warn,
                                     updated=[_("%s (%s): แทนที่รายการด้วย DO ล่าสุด") % (t.igarage_do_ref, t.name) for t in updated],
                                     mismatch=mismatch))

    # ---------------------------------------------------------------- DO ที่ดึงมาแล้ว
    @staticmethod
    def _line_diff(transfer, lines):
        """เทียบบรรทัดใบโอนกับ DO ล่าสุด → list ข้อความส่วนต่าง (ว่าง = ตรงกัน)"""
        have = defaultdict(float)
        for l in transfer.line_ids:
            have[l.product_id.id] += l.product_uom_qty
        PP = transfer.env["product.product"].with_context(active_test=False)
        diffs = []
        for pid in sorted(set(have) | set(lines)):
            a, b = have.get(pid, 0.0), lines.get(pid, 0.0)
            if abs(a - b) > 1e-6:
                diffs.append(_("%s: ใบโอน %s / DO %s") % (PP.browse(pid).display_name, "%g" % a, "%g" % b))
        return diffs

    def _sync_existing(self, existing, ref, o, other, lines):
        """DO นี้ดึงมาแล้ว: ใบร่างที่รายการเปลี่ยน → แทนที่ด้วยของล่าสุด ; ใบที่ยืนยัน/ส่งแล้ว → คืนข้อความเตือน
        คืนค่า None = ตรงกัน, "updated" = อัปเดตร่างแล้ว, str = ข้อความเตือน"""
        if len(existing) > 1:
            return _("%s: มีใบโอนจาก DO นี้มากกว่า 1 ใบ (%s) — ตรวจและยกเลิกใบที่ซ้ำ") % (ref, ", ".join(existing.mapped("name")))
        t = existing
        diffs = self._line_diff(t, lines)
        moved = t.warehouse_id != other.warehouse_id
        if not diffs and not moved and t.date == o["date"]:
            return None
        if t.state != "draft":
            if not diffs and not moved:
                return None     # วันที่เปลี่ยนอย่างเดียวในใบที่ยืนยันแล้ว ไม่ต้องเตือน
            msg = _("%s: DO ใน iGarage ไม่ตรงกับใบโอน %s (สถานะ %s)") % (ref, t.name, dict(t._fields["state"].selection).get(t.state))
            if moved:
                msg += _(" — สาขาใน DO เปลี่ยนเป็น %s") % other.warehouse_id.code
            if diffs:
                msg += " — " + "; ".join(diffs)
            return msg
        if moved:
            return _("%s: สาขาใน DO เปลี่ยนจาก %s เป็น %s — ใบร่าง %s ไม่ได้แก้อัตโนมัติ ให้ยกเลิกแล้วดึงใหม่") % (
                ref, t.warehouse_id.code, other.warehouse_id.code, t.name)
        if not lines:
            return _("%s: DO ไม่มีรายการที่จับคู่ได้แล้ว — ใบร่าง %s ไม่ได้แก้ ตรวจแล้วยกเลิกเอง") % (ref, t.name)
        vals = {"date": o["date"]}
        if diffs:
            vals["line_ids"] = [(5, 0, 0)] + [(0, 0, {"product_id": pid, "product_uom_qty": q}) for pid, q in lines.items()]
        t.write(vals)
        body = Markup("<p>%s</p>") % (_("อัปเดตตาม DO %s ล่าสุดใน iGarage") % ref)
        if diffs:
            body += Markup("<ul>%s</ul>") % Markup("").join(Markup("<li>%s</li>") % d for d in diffs)
        t.message_post(body=body)
        return "updated"

    def _check_vanished_dos(self, dos, wmap, only):
        """ใบโอนในช่วงวันที่ที่ DO หายจากผลดึง (ยกเลิก/รออนุมัติใหม่/รายการถูกยกเลิกหมด) → แจ้งเตือน ไม่แก้เอง"""
        dom = [("igarage_do_ref", "!=", False), ("state", "!=", "cancel"),
               ("date", ">=", self.date_from), ("date", "<=", self.date_to)]
        if only:
            dom.append(("warehouse_id", "in", list(only)))
        gone = self.env["az.branch.transfer"].search(dom).filtered(lambda t: t.igarage_do_ref not in dos)
        if not gone:
            return []
        refs = list(set(gone.mapped("igarage_do_ref")))
        conn = self.env["az.igarage.connector"].igarage_connect()
        try:
            cur = conn.cursor()
            cur.execute(f"""
                select o.reference, o.delivery_order_status_id, o.is_active, o.date,
                       (select count(*) from delivery_items i where i.delivery_order_id=o.id
                          and coalesce(i.delivery_item_status_id,0)<>{ITEM_CANCEL})
                from delivery_orders o where o.reference in ({",".join(["%s"] * len(refs))})""", refs)
            status = {r[0]: r[1:] for r in cur.fetchall()}
        finally:
            conn.close()
        names = {1: "รออนุมัติ", 2: "รอรับ", 3: "รับแล้ว", 4: "ยกเลิก"}
        res = []
        for t in gone:
            st = status.get(t.igarage_do_ref)
            if not st:
                why = _("ไม่พบ DO นี้ใน iGarage แล้ว")
            elif not st[1]:
                why = _("DO ถูกปิดใช้งาน (is_active=0)")
            elif st[0] not in DO_SENT:
                why = _("สถานะ DO ตอนนี้: %s") % names.get(st[0], st[0])
            elif not st[3]:
                why = _("รายการใน DO ถูกยกเลิกหมดแล้ว")
            elif st[2] and not (self.date_from <= st[2] <= self.date_to):
                continue    # วันที่ DO ย้ายออกนอกช่วงที่ดึง — ไม่ใช่ DO หาย ดึงช่วงวันที่ใหม่จะเทียบให้เอง
            else:
                continue
            res.append(_("%s: %s — ใบโอน %s (สถานะ %s) ตรวจแล้วยกเลิก/รับคืนเอง") % (
                t.igarage_do_ref, why, t.name, dict(t._fields["state"].selection).get(t.state)))
        return res

    # ---------------------------------------------------------------- ใบเบิก: ดึงต่อจากช่วงที่ยืนยันแล้ว
    def _tz(self):
        return pytz.timezone(self.env.user.tz or "Asia/Bangkok")

    def _to_utc(self, local_naive):
        return self._tz().localize(local_naive).astimezone(pytz.utc).replace(tzinfo=None)

    def _to_local(self, utc_naive):
        return pytz.utc.localize(utc_naive).astimezone(self._tz()).replace(tzinfo=None)

    @staticmethod
    def _fmt_dt(dt):
        return dt.strftime("%d/%m/%Y %H:%M")

    def _cons_window(self):
        """→ (ต้นเดือน, ตัดยอดถึง) เป็นเวลาท้องถิ่น (naive) ; ตัดยอดถึง = ที่พิมพ์ หรือสิ้นเดือน/ตอนนี้"""
        if not self.month or len(self.month) != 7:
            raise UserError(_("กรุณาระบุเดือนแบบ YYYY-MM เช่น 2026-11"))
        d0, d1 = _month_range(self.month)
        self._check_dates(d0, date(2026, 11, 1))
        m0 = datetime.combine(d0, time.min)
        m1 = datetime.combine(d1 + timedelta(days=1), time.min)
        now = self._to_local(fields.Datetime.now()).replace(second=0, microsecond=0)
        if self.cutoff_at:
            end = self._to_local(self.cutoff_at).replace(second=0, microsecond=0)
            if not (m0 < end <= m1):
                raise UserError(_("'ตัดยอดถึง' ต้องอยู่ในเดือน %s (หลัง %s ถึง %s)") % (
                    self.month, self._fmt_dt(m0), self._fmt_dt(m1)))
            if end > now:
                raise UserError(_("'ตัดยอดถึง' เป็นเวลาในอนาคตไม่ได้"))
        else:
            end = min(m1, now)
            if end <= m0:
                raise UserError(_("เดือน %s ยังไม่เริ่ม") % self.month)
        return m0, end

    def _covered_periods(self, ref):
        """ช่วงที่ดึงครบแล้วของ ref: ใบเบิกที่ยืนยันแล้ว + ช่วงที่ไม่มียอด → (list[(ตั้งแต่, ถึง, ชื่อ)], ใบรุ่นเก่า, ดราฟ)"""
        C = self.env["az.branch.consumption"].sudo()
        docs = C.search([("import_ref", "=", ref), ("state", "!=", "cancel")])
        posted = docs.filtered(lambda c: c.state != "draft")
        legacy = posted.filtered(lambda c: not c.import_date_to)   # รุ่นก่อน 1.2.0 = ดึงทั้งเดือน
        periods = [(self._to_local(c.import_date_from), self._to_local(c.import_date_to), c.name) for c in posted - legacy]
        for p in self.env["az.igarage.import.period"].sudo().search([("import_ref", "=", ref)]):
            periods.append((self._to_local(p.date_from), self._to_local(p.date_to), _("ไม่มียอด")))
        return sorted(periods), legacy, docs - posted

    def _cons_start(self, ref, m0, end, skip):
        """ดึงครบถึงไหนแล้ว → (เริ่มดึงจาก, ดราฟเดิม) หรือ (None, None) ถ้าไม่ต้องดึง"""
        periods, legacy, drafts = self._covered_periods(ref)
        if legacy:
            skip.append(_("%s: ดึงเดือนนี้และยืนยันไปแล้ว (%s) — ไม่สร้างซ้ำ") % (ref, ", ".join(legacy.mapped("name"))))
            return None, None
        start = m0
        for f, t, name in periods:
            if f > start:
                skip.append(_("%s: ⚠️ ช่วง %s – %s ไม่มีใบเบิกที่ยืนยัน (อาจถูกยกเลิก) ระบบไม่ดึงช่วงนี้ให้ — ตรวจเอง") % (
                    ref, self._fmt_dt(start), self._fmt_dt(f)))
            start = max(start, t)
        if end <= start:
            skip.append(_("%s: ดึงครบถึง %s ไปแล้ว (%s) — ไม่มีช่วงใหม่ให้ดึง") % (
                ref, self._fmt_dt(start), ", ".join(p[2] for p in periods)))
            return None, None
        return start, drafts

    def _cons_create(self, wh, ref, start, end, drafts, items, purpose, skip, unmatched, nonstock, find):
        C = self.env["az.branch.consumption"]
        if drafts:
            skip.append(_("%s: แทนที่ดราฟเดิม %s ด้วยยอดล่าสุด") % (ref, ", ".join(drafts.mapped("name"))))
            drafts.unlink()
        period = "%s – %s" % (self._fmt_dt(start), self._fmt_dt(end))
        manual = C.search_count([("import_ref", "=", False), ("state", "!=", "cancel"), ("warehouse_id", "=", wh.id),
                                 ("date", ">=", start.date()), ("date", "<=", (end - timedelta(seconds=1)).date())])
        if manual:
            skip.append(_("%s: เตือน — มีใบเบิกที่คีย์เองใน Odoo ช่วงนี้แล้ว %s ใบ ตรวจว่าซ้ำหรือไม่ (ยังสร้างดราฟให้)") % (ref, manual))
        lines = defaultdict(float)
        for sku, name, q in items:
            p = find(sku, name)
            if isinstance(p, str):  # "nonstock"
                nonstock.add("%s %s" % (sku, name))
                continue
            if not p:
                unmatched.add("%s %s (%s)" % (sku or "-", name, wh.code))
                continue
            lines[p.id] += q
        lines = {k: v for k, v in lines.items() if v > 0}
        if not lines:
            skip.append(_("%s: ไม่มียอดเบิกช่วง %s (บันทึกว่าดึงช่วงนี้แล้ว)") % (ref, period))
            self.env["az.igarage.import.period"].create({
                "import_ref": ref, "warehouse_id": wh.id, "date_from": self._to_utc(start), "date_to": self._to_utc(end)})
            return C.browse()
        doc_date = min((end - timedelta(seconds=1)).date(), fields.Date.context_today(self))
        return C.create({"warehouse_id": wh.id, "date": doc_date, "purpose": purpose, "import_ref": ref,
                         "import_date_from": self._to_utc(start), "import_date_to": self._to_utc(end),
                         "note": _("ดึงจากระบบภายนอก %s ช่วง %s") % (ref, period),
                         "line_ids": [(0, 0, {"product_id": pid, "product_uom_qty": q}) for pid, q in lines.items()]})

    def _import_cons_igarage(self):
        m0, end = self._cons_window()
        M, central = self._maps()
        maps = M.filtered(lambda m: m.use_for_consumption and not m.is_central)
        cu = M.filtered("is_central_use")
        if self.warehouse_ids:
            maps = maps.filtered(lambda m: m.warehouse_id in self.warehouse_ids)
            cu = cu.filtered(lambda m: m.warehouse_id in self.warehouse_ids)
        if not maps and not cu:
            raise UserError(_("ไม่มีคลังที่ตั้งให้ดึงยอดเบิก"))
        # หลายคลัง iGarage อาจชี้คลัง Odoo เดียวกัน → รวมต่อคลัง Odoo
        groups = OrderedDict()
        for m in maps:
            groups.setdefault(m.warehouse_id, {"wh": [], "cu": []})["wh"].append(m.igarage_wh_id)
        for m in cu:
            groups.setdefault(m.warehouse_id, {"wh": [], "cu": []})["cu"].append(m.igarage_wh_id)
        cids = central.mapped("igarage_wh_id")
        cutoff_ho = datetime.combine(STOCKFIX_HO_CUTOFF, time.min)
        find = self._product_finder()
        created, skip, unmatched, nonstock, warn = self.env["az.branch.consumption"].browse(), [], set(), set(), []
        conn = self.env["az.igarage.connector"].igarage_connect()
        try:
            cur = conn.cursor()
            for wh, g in groups.items():
                ref = "IGARAGE:%s:%s" % (wh.code, self.month)
                start, drafts = self._cons_start(ref, m0, end, skip)
                if start is None:
                    continue
                items = []
                if g["wh"]:
                    ph = ",".join(["%s"] * len(g["wh"]))
                    # เบิกใช้ (type 2 ที่ไม่ใช่การส่ง DO) + ย้ายเข้าห้องสี (type 4) ; ไม่รวมใบปรับ (type 3)
                    cur.execute(f"""
                        select coalesce(cs.sku,''), cs.name, sum(sc.qty_withdraw)
                        from warehouse_consumable_stock_cards sc join consumables cs on cs.id=sc.consumable_id
                        where sc.warehouse_id in ({ph}) and sc.transaction_datetime >= %s and sc.transaction_datetime < %s
                          and sc.qty_withdraw > 0 and sc.qty_withdraw < {BAD_QTY}
                          and ((sc.stock_card_type_id = 2 and coalesce(sc.remark,'') not like 'ตัดออกเพื่อส่ง%%')
                               or sc.stock_card_type_id = 4)
                        group by 1,2""", g["wh"] + [start, end])
                    items += [(sku, name, float(q or 0)) for sku, name, q in cur.fetchall()]
                    # ของฟรี/ย้ายสีเข้าห้องสีที่บันทึกรับจากผู้ขายบริษัทเอง — แจ้งให้ตรวจ
                    cur.execute(f"""
                        select cs.name, sum(sc.qty_deposit)
                        from warehouse_consumable_stock_cards sc join consumables cs on cs.id=sc.consumable_id
                        left join consumable_purchase_order_items pi on pi.id=sc.consumable_purchase_order_item_id
                        left join warehouse_deposit_logs dl on dl.id=sc.warehouse_deposit_log_id
                        left join consumable_purchase_orders po on po.id=coalesce(pi.consumable_purchase_order_id, dl.consumable_purchase_order_id)
                        left join suppliers s on s.id=po.supplier_id
                        where sc.warehouse_id in ({ph}) and sc.transaction_datetime >= %s and sc.transaction_datetime < %s
                          and s.name like '%%ออโต้โซน%%' group by 1""", g["wh"] + [start, end])
                    warn += [_("%s: %s รับจากผู้ขาย บ.ออโต้โซน %s (อาจเป็นการย้ายสีเข้าห้องสี ไม่ใช่การเบิกจริง)") % (wh.code, n, q)
                             for n, q in cur.fetchall()]
                if g["cu"] and max(start, cutoff_ho) < end:
                    # DO คลังกลาง → OTH/RMA = เบิกใช้ส่วนกลาง (DO มีแต่วันที่ ใช้เวลาจาก created_at ประกอบ)
                    cur.execute(f"""
                        select coalesce(cs.sku,''), cs.name, sum(i.amount_sent)
                        from delivery_orders o join delivery_items i on i.delivery_order_id=o.id join consumables cs on cs.id=i.consumable_id
                        where timestamp(o.date, time(coalesce(o.created_at, o.date))) >= %s
                          and timestamp(o.date, time(coalesce(o.created_at, o.date))) < %s
                          and o.is_active=1 and o.delivery_order_status_id in (2,3)
                          and coalesce(i.delivery_item_status_id,0)<>{ITEM_CANCEL} and i.amount_sent < {BAD_QTY}
                          and o.from_warehouse_id in ({",".join(["%s"] * len(cids))}) and o.to_warehouse_id in ({",".join(["%s"] * len(g["cu"]))})
                        group by 1,2""", [max(start, cutoff_ho), end] + cids + g["cu"])
                    items += [(sku, name, float(q or 0)) for sku, name, q in cur.fetchall()]
                created |= self._cons_create(wh, ref, start, end, drafts, items,
                                             _("เบิกใช้ตาม iGarage เดือน %s") % self.month, skip, unmatched, nonstock, find)
        finally:
            conn.close()
        self.consumption_ids = created
        title = _("ใบเบิกจาก iGarage เดือน %s ตัดยอดถึง %s") % (self.month, self._fmt_dt(end))
        return self._done(self._html(title, len(created), skip, sorted(unmatched), sorted(nonstock), warn))

    def _import_cons_autopart(self):
        m0, end = self._cons_window()
        code = self.env["ir.config_parameter"].sudo().get_param("custom_igarage_import.autopart_warehouse", "ATP")
        wh = self.env["stock.warehouse"].search([("code", "=", code)], limit=1)
        if not wh:
            raise UserError(_("ไม่พบคลัง %s สำหรับยอดเบิก AutoPart") % code)
        # AutoPart เก็บแค่วันที่ (ไม่มีเวลา): พิมพ์เวลาตัดยอด = รวมทั้งวันนั้น ; ไม่พิมพ์ (เดือนปัจจุบัน) = ถึงเมื่อวาน
        warn = []
        if self.cutoff_at and end.time() != time.min:
            if end.date() == self._to_local(fields.Datetime.now()).date():
                warn.append(_("AutoPart ตัดเป็นรายวัน: ดึงรวมทั้งวันที่ %s แต่วันนี้ยังไม่จบ — รายการที่คีย์ใน AutoPart "
                              "หลังจากนี้ของวันนี้จะไม่ถูกดึง (ถ้ายังมีคีย์อีก ให้ดึงพรุ่งนี้แทน)") % end.strftime("%d/%m/%Y"))
            end = datetime.combine(end.date() + timedelta(days=1), time.min)
        else:
            end = datetime.combine(end.date(), time.min)
        ref = "AUTOPART:%s:%s" % (wh.code, self.month)
        skip, unmatched, nonstock = [], set(), set()
        created = self.env["az.branch.consumption"].browse()
        start, drafts = (None, None) if end <= m0 else self._cons_start(ref, m0, end, skip)
        if end <= m0:
            skip.append(_("%s: ยังไม่มีวันที่ครบทั้งวันในเดือนนี้ให้ดึง (AutoPart ตัดเป็นรายวัน)") % ref)
        if start is not None:
            conn = self.env["az.igarage.connector"].autopart_connect()
            try:
                cur = conn.cursor()
                cur.execute("""
                    SELECT ISNULL(i.SKU,''), s.ConsumableName, SUM(s.Issue) - SUM(s.Returned)
                    FROM ConsumableStockcard s JOIN ConsumableItem i ON i.ConsumableName = s.ConsumableName
                    WHERE s.StockType = 'N' AND s.StockCardDate >= ? AND s.StockCardDate < ?
                    GROUP BY i.SKU, s.ConsumableName
                    HAVING SUM(s.Issue) - SUM(s.Returned) > 0""", start.date().isoformat(), end.date().isoformat())  # ไดรเวอร์ SQL Server รุ่นเก่าไม่รับพารามิเตอร์ชนิดวันที่
                rows = cur.fetchall()
            finally:
                conn.close()
            items = [(str(r[0] or "").strip(), str(r[1] or "").strip(), float(r[2] or 0)) for r in rows]
            created = self._cons_create(wh, ref, start, end, drafts, items, _("เบิกใช้ตาม AutoPart เดือน %s") % self.month,
                                        skip, unmatched, nonstock, self._product_finder())
        self.consumption_ids = created
        title = _("ใบเบิก %s จาก AutoPart เดือน %s ตัดยอดถึงสิ้นวันที่ %s") % (
            wh.code, self.month, (end - timedelta(days=1)).strftime("%d/%m/%Y"))
        return self._done(self._html(title, len(created), skip, sorted(unmatched), sorted(nonstock), warn))

    def action_open_created(self):
        self.ensure_one()
        if self.transfer_ids:
            return {"type": "ir.actions.act_window", "name": _("ใบโอนที่สร้าง"), "res_model": "az.branch.transfer",
                    "view_mode": "list,form", "domain": [("id", "in", self.transfer_ids.ids)]}
        return {"type": "ir.actions.act_window", "name": _("ใบเบิกที่สร้าง"), "res_model": "az.branch.consumption",
                "view_mode": "list,form", "domain": [("id", "in", self.consumption_ids.ids)]}
