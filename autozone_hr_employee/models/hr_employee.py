import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from . import thai_address


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    name_en = fields.Char(
        string="ชื่อ-นามสกุล (อังกฤษ)", tracking=True,
        help="ชื่อตามหนังสือเดินทางหรือบัตรประชาชนด้านหลัง เช่น Somchai Jaidee",
    )

    # The temporary-employee contract asks for these three; Odoo stores the
    # ID number only.
    id_card_issue_place = fields.Char(string="บัตรออกให้ ณ", groups="hr.group_hr_user")
    id_card_issue_date = fields.Date(string="วันออกบัตร", groups="hr.group_hr_user")
    id_card_expiry_date = fields.Date(string="บัตรหมดอายุ", groups="hr.group_hr_user")

    # --- บัญชีธนาคารรับเงินเดือน (เฉพาะ HR) ---------------------------------
    # Odoo's own bank_account_id is a res.partner.bank on the employee's work
    # contact — the same records Accounting keeps for vendors and customers, so
    # anyone with accounting rights sees every employee's account. Autozone
    # pays salaries outside Odoo, so these plain fields are visible to HR
    # officers only and never reach Contacts or Accounting.
    hr_bank_name = fields.Selection(
        [("BBL", "กรุงเทพ"), ("KBANK", "กสิกรไทย"), ("KTB", "กรุงไทย"), ("SCB", "ไทยพาณิชย์"),
         ("BAY", "กรุงศรีอยุธยา"), ("TTB", "ทหารไทยธนชาต"), ("GSB", "ออมสิน"), ("BAAC", "ธ.ก.ส."),
         ("GHB", "อาคารสงเคราะห์"), ("UOB", "ยูโอบี"), ("CIMBT", "ซีไอเอ็มบี ไทย"),
         ("KKP", "เกียรตินาคินภัทร"), ("LHB", "แลนด์ แอนด์ เฮ้าส์"), ("TISCO", "ทิสโก้"),
         ("IBANK", "อิสลามแห่งประเทศไทย"), ("OTHER", "อื่น ๆ")],
        string="ธนาคาร", groups="hr.group_hr_user", tracking=True)
    hr_bank_account_no = fields.Char(string="เลขที่บัญชี", groups="hr.group_hr_user", tracking=True)
    hr_bank_account_name = fields.Char(
        string="ชื่อบัญชี", groups="hr.group_hr_user", tracking=True,
        help="ชื่อเจ้าของบัญชีตามสมุดบัญชี ถ้าไม่ตรงกับชื่อพนักงาน ธนาคารอาจโอนไม่ผ่าน")
    hr_bank_branch = fields.Char(string="สาขาธนาคาร", groups="hr.group_hr_user")

    @api.constrains("hr_bank_account_no")
    def _check_hr_bank_account_no(self):
        for employee in self:
            number = employee.hr_bank_account_no
            if number and not re.fullmatch(r"\d{10,15}", re.sub(r"[\s-]", "", number)):
                raise ValidationError(_(
                    "เลขที่บัญชีของ %s ต้องเป็นตัวเลข 10–15 หลัก (ใส่ขีดหรือเว้นวรรคได้)", employee.name))

    # --- ที่อยู่แบบเลือก: ประเทศ → จังหวัด → อำเภอ → ตำบล → รหัสไปรษณีย์ -------------
    # The picks fill the stock text fields (street2 = ต., city = อ., zip), so
    # the printed contract and every report that reads them keep working.
    az_private_district_id = fields.Many2one(
        "autozone.th.district", string="อำเภอ / เขต", groups="hr.group_hr_user")
    az_private_subdistrict_id = fields.Many2one(
        "autozone.th.subdistrict", string="ตำบล / แขวง", groups="hr.group_hr_user")
    az_private_country_code = fields.Char(related="private_country_id.code", groups="hr.group_hr_user")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if "private_country_id" in fields_list and not res.get("private_country_id"):
            res["private_country_id"] = self.env.ref("base.th").id
        return res

    @api.model
    def _az_geo_vals(self, subdistrict=None, district=None):
        district = subdistrict.district_id if subdistrict else district
        vals = {}
        if district:
            vals.update(az_private_district_id=district.id, private_state_id=district.state_id.id,
                        private_country_id=district.state_id.country_id.id, private_city=district._city_text())
        if subdistrict:
            vals.update(az_private_subdistrict_id=subdistrict.id, private_street2=subdistrict._street2_text(),
                        private_zip=subdistrict.zip)
        return vals

    @api.onchange("private_country_id")
    def _onchange_az_private_country(self):
        if self.private_country_id and self.private_country_id.code != "TH":
            self.az_private_district_id = False
            self.az_private_subdistrict_id = False

    @api.onchange("private_state_id")
    def _onchange_az_private_state(self):
        if self.az_private_district_id and self.az_private_district_id.state_id != self.private_state_id:
            self.az_private_district_id = False
            self.az_private_subdistrict_id = False

    @api.onchange("az_private_district_id")
    def _onchange_az_private_district(self):
        if self.az_private_district_id:
            self.update(self._az_geo_vals(district=self.az_private_district_id))
            if self.az_private_subdistrict_id.district_id != self.az_private_district_id:
                self.az_private_subdistrict_id = False

    @api.onchange("az_private_subdistrict_id")
    def _onchange_az_private_subdistrict(self):
        if self.az_private_subdistrict_id:
            self.update(self._az_geo_vals(subdistrict=self.az_private_subdistrict_id))

    def _az_fill_geo(self, vals):
        """A pick saved without the form (import, script) still fills the text."""
        if vals.get("az_private_subdistrict_id"):
            geo = self._az_geo_vals(subdistrict=self.env["autozone.th.subdistrict"].browse(vals["az_private_subdistrict_id"]))
        elif vals.get("az_private_district_id"):
            geo = self._az_geo_vals(district=self.env["autozone.th.district"].browse(vals["az_private_district_id"]))
        else:
            return vals
        return dict(geo, **vals)

    @api.model_create_multi
    def create(self, vals_list):
        employees = super().create([self._az_fill_geo(vals) for vals in vals_list])
        employees._az_normalize_private_address()
        return employees

    def write(self, vals):
        res = super().write(self._az_fill_geo(vals))
        if {"private_city", "private_state_id"} & vals.keys() and not self.env.context.get("az_address_normalizing"):
            self._az_normalize_private_address()
        return res

    def _az_normalize_private_address(self):
        """Thai province instead of the English one, and อ./เขต on the district."""
        changed = 0
        for employee in self.sudo():
            state = thai_address.thai_state_for(self.env, employee.private_state_id)
            city = thai_address.normalize_city(employee.private_city, state)
            vals = {}
            if state != employee.private_state_id:
                vals["private_state_id"] = state.id
            if city != employee.private_city:
                vals["private_city"] = city
            if vals:
                employee.with_context(az_address_normalizing=True).write(vals)
                changed += 1
        return changed

    def _az_match_th_address(self):
        """Pick อำเภอ/ตำบล for addresses typed before the pickers existed.

        Production keeps ตำบล inside the street ("4/2 หมู่ 6 ต.บ้านสวน") and a bare
        "อ.เมือง". Only an unambiguous match is taken: the ตำบล then moves from the
        street to street2, so no text is lost and the printed address reads the
        same. A postal code already keyed in is kept; disagreements are counted.
        """
        Sub = self.env["autozone.th.subdistrict"].sudo()
        states = self.env["res.country.state"].sudo().search([("country_id.code", "=", "TH")])
        stats = {"matched": 0, "district_only": 0, "unmatched": 0, "zip_differs": 0, "skipped": 0}
        for employee in self.sudo():
            if employee.az_private_subdistrict_id or (
                    employee.private_country_id and employee.private_country_id.code != "TH"):
                stats["skipped"] += 1
                continue
            street = employee.private_street or ""
            street2 = employee.private_street2 or ""
            text = thai_address.undouble(" ".join([street, street2]))
            tambon = thai_address.TAMBON.search(text)
            amphoe_raw = employee.private_city or (thai_address.AMPHOE.search(text) or [None, None])[1]
            state = employee.private_state_id
            if not state:
                found = thai_address.PROVINCE.search(text)
                if found:
                    state = states.filtered(lambda s, n=found[1]: s.name == n and not (s.code or "").startswith("TH-"))[:1]
            amphoe = thai_address.bare_district(amphoe_raw)
            if amphoe == "เมือง" and state:
                amphoe = "เมือง" + state.name
            if not tambon and not amphoe:
                stats["unmatched"] += 1
                continue
            domain = [("state_id", "=", state.id)] if state else []
            if tambon:
                candidates = Sub.search(domain + [("name", "=", tambon[1])])
                if amphoe and len(candidates) > 1:
                    candidates = candidates.filtered(lambda s: s.district_id.name == amphoe)
                if len(candidates) == 1:
                    sub = candidates
                    vals = self._az_geo_vals(subdistrict=sub)
                    # Lift ต./อ./จ./zip out of the street; they now live in their own fields.
                    clean = thai_address.strip_parts(thai_address.undouble(street))
                    extra = thai_address.strip_parts(thai_address.undouble(street2))
                    vals["private_street"] = " ".join(p for p in (clean, extra) if p) or False
                    if employee.private_zip:
                        if employee.private_zip != sub.zip:
                            stats["zip_differs"] += 1
                        vals["private_zip"] = employee.private_zip
                    employee.with_context(az_address_normalizing=True).write(vals)
                    stats["matched"] += 1
                    continue
            if amphoe and state:
                district = self.env["autozone.th.district"].sudo().search(
                    [("state_id", "=", state.id), ("name", "=", amphoe)])
                if len(district) == 1:
                    employee.with_context(az_address_normalizing=True).write(
                        {"az_private_district_id": district.id, "private_city": district._city_text(),
                         "private_state_id": state.id})
                    stats["district_only"] += 1
                    continue
            stats["unmatched"] += 1
        return stats


class HrEmployeePublic(models.Model):
    _inherit = "hr.employee.public"

    # hr.employee.public is a SQL view over hr_employee built from the stored
    # fields declared here, so declaring it is what lets non-HR users see it.
    name_en = fields.Char(readonly=True)
