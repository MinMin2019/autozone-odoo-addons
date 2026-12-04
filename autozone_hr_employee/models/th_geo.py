"""อำเภอ / ตำบล / รหัสไปรษณีย์ for picking a Thai address instead of typing it.

Odoo stops at the province. The two tables below come from
data/th_geo.json (kongvut/thai-province-data, MIT): 930 อำเภอ/เขต and 7,436
ตำบล/แขวง, each with its postal code. A district's code starts with its
province's two-digit code, which is what the Thai-named res.country.state rows
on production use as their own code ("20" = ชลบุรี).
"""
import json

from odoo import api, fields, models
from odoo.tools import file_open

BANGKOK_CODE = "10"


class ThDistrict(models.Model):
    _name = "autozone.th.district"
    _description = "อำเภอ / เขต"
    _order = "name"

    name = fields.Char(string="อำเภอ / เขต", required=True)
    code = fields.Char(required=True, index=True)
    state_id = fields.Many2one("res.country.state", string="จังหวัด", required=True, index=True, ondelete="cascade")

    _sql_constraints = [("code_uniq", "unique(code)", "รหัสอำเภอซ้ำ")]

    @property
    def _is_khet(self):
        return (self.code or "").startswith(BANGKOK_CODE)

    def _city_text(self):
        """What goes in private_city: อ.เมืองชลบุรี / เขตบางรัก."""
        self.ensure_one()
        return ("เขต" if self._is_khet else "อ.") + self.name

    @api.model
    def _az_load(self):
        """Create or refresh both tables from the bundled JSON. Safe to rerun."""
        with file_open("autozone_hr_employee/data/th_geo.json", "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
        th = self.env.ref("base.th")
        states = {}
        for state in self.env["res.country.state"].search([("country_id", "=", th.id)]):
            code = state.code or ""
            # The Thai-named set ("20") wins over Odoo's English one ("TH-20").
            key = code[3:] if code.startswith("TH-") else code
            if key not in states or not code.startswith("TH-"):
                states[key] = state
        districts = {d.code: d for d in self.search([])}
        create = []
        for code, name in data["districts"]:
            state = states.get(code[:2])
            if not state:
                continue
            if code in districts:
                rec = districts[code]
                if rec.name != name or rec.state_id != state:
                    rec.write({"name": name, "state_id": state.id})
            else:
                create.append({"code": code, "name": name, "state_id": state.id})
        if create:
            for rec in self.create(create):
                districts[rec.code] = rec
        Sub = self.env["autozone.th.subdistrict"]
        subs = {s.code: s for s in Sub.search([])}
        create = []
        for code, dcode, name, zip_code in data["subdistricts"]:
            district = districts.get(dcode)
            if not district:
                continue
            vals = {"name": name, "district_id": district.id, "zip": zip_code}
            if code in subs:
                rec = subs[code]
                if (rec.name, rec.district_id, rec.zip) != (name, district, zip_code):
                    rec.write(vals)
            else:
                create.append(dict(vals, code=code))
        if create:
            Sub.create(create)
        return len(districts), Sub.search_count([])


class ThSubdistrict(models.Model):
    _name = "autozone.th.subdistrict"
    _description = "ตำบล / แขวง"
    _order = "name"
    _rec_names_search = ["name", "zip"]

    name = fields.Char(string="ตำบล / แขวง", required=True)
    code = fields.Char(required=True, index=True)
    district_id = fields.Many2one("autozone.th.district", string="อำเภอ / เขต", required=True, index=True,
                                  ondelete="cascade")
    state_id = fields.Many2one(related="district_id.state_id", store=True, index=True)
    zip = fields.Char(string="รหัสไปรษณีย์")

    _sql_constraints = [("code_uniq", "unique(code)", "รหัสตำบลซ้ำ")]

    def _street2_text(self):
        """What goes in private_street2: ต.บ้านสวน / แขวงสีลม."""
        self.ensure_one()
        return ("แขวง" if self.district_id._is_khet else "ต.") + self.name


# Thai names for the countries Autozone staff come from; anything else keeps
# Odoo's English name. Production has Thai installed but no translated
# country names.
COUNTRY_TH = {
    "TH": "ไทย", "MM": "เมียนมา", "LA": "ลาว", "KH": "กัมพูชา", "VN": "เวียดนาม", "MY": "มาเลเซีย",
    "SG": "สิงคโปร์", "ID": "อินโดนีเซีย", "PH": "ฟิลิปปินส์", "BN": "บรูไน", "TL": "ติมอร์-เลสเต",
    "CN": "จีน", "TW": "ไต้หวัน", "HK": "ฮ่องกง", "JP": "ญี่ปุ่น", "KR": "เกาหลีใต้", "IN": "อินเดีย",
    "BD": "บังกลาเทศ", "NP": "เนปาล", "PK": "ปากีสถาน", "LK": "ศรีลังกา", "US": "สหรัฐอเมริกา",
    "GB": "สหราชอาณาจักร", "DE": "เยอรมนี", "FR": "ฝรั่งเศส", "AU": "ออสเตรเลีย",
}


class ResCountry(models.Model):
    _inherit = "res.country"

    @api.depends_context("az_country_th")
    def _compute_display_name(self):
        super()._compute_display_name()
        if self.env.context.get("az_country_th"):
            for country in self:
                country.display_name = COUNTRY_TH.get(country.code, country.display_name)

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        if self.env.context.get("az_country_th") and value and operator in ("ilike", "=ilike", "=", "like"):
            codes = [code for code, name in COUNTRY_TH.items() if str(value).strip() in name]
            if codes:
                domain = ["|", ("code", "in", codes)] + list(domain)
        return domain
