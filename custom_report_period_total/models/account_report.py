import datetime

from odoo import fields, models


class AccountReport(models.AbstractModel):
    _inherit = "account.report"

    def _init_options_column_headers(self, options, previous_options):
        """ เปิด Comparison หลายงวดในรายงานแบบช่วงวันที่ (P&L) -> แทรกคอลัมน์ "รวม" หน้าสุด

        คอลัมน์รวมเป็นงวดหนึ่งที่ช่วงวันที่ = วันแรกของงวดเก่าสุด ถึงวันสุดท้ายของงวดล่าสุด ให้ Odoo
        คำนวณเองเหมือนงวดปกติ ทุกบรรทัด/ทุกสูตร (กำไรขั้นต้น, EBITDA ...) จึงถูกต้องตามจริง
        และถ้าเปิด Analytic ด้วย คอลัมน์รวมจะแตกสาขาให้เหมือนงวดอื่น

        เงื่อนไข (ไม่เข้า = ไม่เติม ทำงานแบบเดิม):
        - รายงานแบบช่วงวันที่ (mode range) — งบดุลเป็นยอด ณ วันที่ รวมงวดไม่มีความหมาย
        - ตั้งแต่ 2 งวดเปรียบเทียบขึ้นไป — งวดเดียว Enterprise มีคอลัมน์ % เทียบงวดให้
          (ต้องมี 2 คอลัมน์พอดี) ถ้าเติมรวมเข้าไปคอลัมน์ % นั้นจะหาย
        - งวดต่อกันพอดีไม่มีช่องว่าง (Previous Period รายเดือน/ไตรมาส) — "Previous Year" ที่เทียบ
          ส.ค. 69 กับ ส.ค. 68 มีเดือนอื่นคั่นกลาง ถ้าใช้ช่วงวันที่จะรวมเดือนคั่นเข้าไปด้วย จึงไม่เติม
        - ไม่ได้ใช้ Horizontal group / Budget
        """
        super()._init_options_column_headers(options, previous_options)

        periods = [options.get("date") or {}] + (options.get("comparison") or {}).get("periods", [])
        if (
            len(periods) < 3
            or options.get("selected_horizontal_group_id")
            or any(budget.get("selected") for budget in options.get("budgets", []))
            or any(p.get("mode") != "range" or not p.get("date_from") or not p.get("date_to") for p in periods)
        ):
            return

        ordered = sorted(periods, key=lambda p: p["date_from"])
        for prev, nxt in zip(ordered, ordered[1:]):
            prev_to = fields.Date.from_string(prev["date_to"])
            if fields.Date.from_string(nxt["date_from"]) != prev_to + datetime.timedelta(days=1):
                return

        date_from = fields.Date.from_string(ordered[0]["date_from"])
        date_to = fields.Date.from_string(ordered[-1]["date_to"])
        total_date = self._get_dates_period(date_from, date_to, "range")
        label = "รวม" if (self.env.lang or "").startswith("th") else "Total"
        options["column_headers"][0].insert(0, {
            "name": "%s %s - %s" % (label, ordered[0].get("string") or "", ordered[-1].get("string") or ""),
            "forced_options": {"date": total_date},
        })
