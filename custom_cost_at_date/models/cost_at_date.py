"""ราคาทุนมาตรฐาน ณ วันที่ (ใช้ร่วมกันในรายงานสต็อก)

ราคา ณ เวลา t = ราคา "ก่อน" เหตุการณ์แรกที่เกิดหลัง t ; ไม่มีเหตุการณ์หลัง t = ราคาทุนปัจจุบัน

เหตุการณ์ (เวลาจริง ไม่ใช่วันที่ย้อนหลัง):
  1. layer ปรับมูลค่าตอนแก้ Cost: "แก้ไขมูลค่าผลิตภัณฑ์ด้วยตนเอง (จาก X เป็น Y)" -> X
     (Odoo สร้างเฉพาะตอนมีของ; create_date = เวลาที่แก้จริง)
  2. az.product.change.log (custom_product_change_report ถ้าติดตั้ง) -> old_amount
     (จับได้ทุกครั้งแม้ไม่มีของ แต่มีเฉพาะหลังติดตั้งโมดูล)
  3. layer ของ move ที่ "ไม่ได้ลงวันที่ย้อนหลัง" -> unit_cost (= ราคาทุน ณ ตอนนั้น)
     ตัด layer ที่ create_date < create_date ของ move ออก = ถูกย้อนวันที่ด้วย custom_stock_backdate
     (ราคาของมันคือราคาวันที่คีย์ ไม่ใช่ราคาวันที่ในเอกสาร)

มองไปข้างหน้า (ราคาก่อนเหตุการณ์ถัดไป) เพราะยึดราคาปัจจุบันเป็นจุดจบที่ถูกแน่นอน
"""
import bisect
import re
from datetime import date, datetime, time

from odoo import models

# "แก้ไขมูลค่าผลิตภัณฑ์ด้วยตนเอง (จาก 1768.0 เป็น 1861.5)" / "... (from 1768.0 to 1861.5)"
_REVAL_RE = re.compile(r"\((?:จาก|from)\s*(-?[\d,]*\.?\d+)\s*(?:เป็น|to)\s*(-?[\d,]*\.?\d+)\)")


class CostResolver:
    __slots__ = ("current", "events")

    def __init__(self, current, events):
        self.current = current  # {pid: float}
        self.events = events  # {pid: ([dates เรียงจากเก่า], [ราคาก่อนเหตุการณ์])}

    def cost(self, product_id, dt=None):
        """ราคาทุนของสินค้า ณ เวลา dt (datetime UTC naive); None = ราคาปัจจุบัน"""
        if dt is not None:
            ev = self.events.get(product_id)
            if ev:
                if isinstance(dt, date) and not isinstance(dt, datetime):
                    dt = datetime.combine(dt, time.max)
                i = bisect.bisect_right(ev[0], dt)
                if i < len(ev[0]):
                    return ev[1][i]
        return self.current.get(product_id, 0.0)


class AzCostAtDate(models.AbstractModel):
    _name = "az.cost.at.date"
    _description = "ราคาทุน ณ วันที่ (ตัวช่วยรายงาน)"

    def resolver(self, company, product_ids, date_from=None):
        """สร้างตัวหาราคาทุน ณ วันที่ สำหรับสินค้าชุดนี้

        date_from: ถ้าใส่ จะโหลดเฉพาะเหตุการณ์หลังจากนั้น (เร็วขึ้น) — ห้ามถามราคาก่อน date_from
        """
        product_ids = [p for p in set(product_ids or []) if p]
        Product = self.env["product.product"].sudo().with_context(active_test=False).with_company(company)
        current = {p.id: (p.standard_price or 0.0) for p in Product.browse(product_ids)}
        if not product_ids:
            return CostResolver(current, {})

        cr = self.env.cr
        self.env.flush_all()
        params = {"company": company.id, "products": product_ids, "from": date_from}
        raw = []  # (pid, date, ราคาก่อนเหตุการณ์)

        # 1. layer ปรับมูลค่าตอนแก้ Cost
        cr.execute(
            """SELECT product_id, create_date, description
                 FROM stock_valuation_layer
                WHERE company_id = %(company)s
                  AND product_id = ANY(%(products)s)
                  AND stock_move_id IS NULL
                  AND quantity = 0
                  AND description IS NOT NULL""" + (" AND create_date > %(from)s" if date_from else ""),
            params,
        )
        for pid, dt, desc in cr.fetchall():
            m = _REVAL_RE.search(desc)
            if m:
                raw.append((pid, dt, float(m.group(1).replace(",", ""))))

        # 2. ประวัติแก้ต้นทุน (ถ้ามีโมดูล)
        if "az.product.change.log" in self.env:
            cr.execute(
                """SELECT product_id, date, old_amount
                     FROM az_product_change_log
                    WHERE change_type = 'cost'
                      AND product_id = ANY(%(products)s)
                      AND (company_id = %(company)s OR company_id IS NULL)"""
                + (" AND date > %(from)s" if date_from else ""),
                params,
            )
            raw.extend(cr.fetchall())

        # 3. layer ของ move ที่ไม่ได้ลงวันที่ย้อนหลัง
        cr.execute(
            """SELECT s.product_id, s.create_date, ABS(s.unit_cost)
                 FROM stock_valuation_layer s
                 JOIN stock_move m ON m.id = s.stock_move_id
                WHERE s.company_id = %(company)s
                  AND s.product_id = ANY(%(products)s)
                  AND s.quantity <> 0
                  AND s.unit_cost IS NOT NULL
                  AND s.create_date >= m.create_date""" + (" AND s.create_date > %(from)s" if date_from else ""),
            params,
        )
        raw.extend(cr.fetchall())

        raw.sort(key=lambda r: (r[0], r[1]))
        events = {}
        for pid, dt, val in raw:
            ev = events.get(pid)
            if ev is None:
                ev = events[pid] = ([], [])
            ev[0].append(dt)
            ev[1].append(float(val or 0.0))
        return CostResolver(current, events)
