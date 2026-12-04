"""นำเข้าผู้ใช้จาก Excel (แอปงานบุคคล) — HR Manager อัปโหลดรายชื่อ ดูตัวอย่าง แล้วยืนยันสร้าง

แถวละคน: รหัสพนักงาน | ชื่อ (ไว้ดู) | อีเมล/login (ว่าง = อีเมลงานของพนักงาน) | บทบาท | ส่งลิงก์ตั้งรหัสผ่าน
- จับคู่พนักงานด้วยรหัสพนักงาน (registration_number) แล้วผูกบัญชีให้
- กันซ้ำแบบเดียวกับ org-migration/deploy_manager_logins: มี login แล้ว = ข้าม,
  user ภายในที่ยังไม่ผูกพนักงานและอีเมล/ชื่อหน้า @ ตรงกัน = "สงสัยซ้ำ" ไม่สร้างจนกว่า HR เปลี่ยนเป็น ผูก/สร้าง
- ทุกบัญชีใหม่ = license เพิ่ม 1 — หน้าตัวอย่างบอกจำนวนก่อนกดยืนยัน
"""
import base64
import io
import re
import secrets

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

HEADERS = ["รหัสพนักงาน", "ชื่อ (ไว้ดู ไม่ใช้)", "อีเมล/login (ว่าง = อีเมลงานในระบบ)", "บทบาท", "ส่งลิงก์ตั้งรหัสผ่าน"]
ROLES = [("supervisor", "หัวหน้างาน"), ("hr", "เจ้าหน้าที่ HR")]
ROLE_HELP = {
    "supervisor": "เห็นเฉพาะแอปงานบุคคล: อนุมัติ / ประเมิน / สัมภาษณ์ / ใบลาออก / ทดลองงานของคนในสังกัด",
    "hr": "Recruitment + Employees ระดับเจ้าหน้าที่ (ไม่ใช่ผู้จัดการ HR)",
}
ROLE_GROUPS = {
    "supervisor": ["base.group_user", "hr_recruitment.group_hr_recruitment_interviewer",
                   "autozone_hr_recruitment.group_hr_app_only"],
    "hr": ["base.group_user", "hr_recruitment.group_hr_recruitment_user", "hr.group_hr_user"],
}
ACTIONS = [("create", "สร้างใหม่"), ("link", "ผูกบัญชีเดิม"), ("skip", "ข้าม")]


def _local(addr):
    return (addr or "").strip().lower().split("@")[0]


class HrUserImport(models.TransientModel):
    _name = "hr.user.import"
    _description = "นำเข้าผู้ใช้จาก Excel"

    state = fields.Selection([("upload", "อัปโหลด"), ("preview", "ตรวจก่อนสร้าง"), ("done", "เสร็จ")], default="upload")
    file = fields.Binary(string="ไฟล์ Excel")
    filename = fields.Char()
    line_ids = fields.One2many("hr.user.import.line", "wizard_id", string="รายชื่อ")
    count_create = fields.Integer(compute="_compute_counts", string="สร้างใหม่ (license เพิ่ม)")
    count_link = fields.Integer(compute="_compute_counts", string="ผูกบัญชีเดิม")
    count_skip = fields.Integer(compute="_compute_counts", string="ข้าม")
    result_file = fields.Binary(readonly=True)
    result_filename = fields.Char()

    @api.depends("line_ids.action")
    def _compute_counts(self):
        for wiz in self:
            wiz.count_create = len(wiz.line_ids.filtered(lambda l: l.action == "create"))
            wiz.count_link = len(wiz.line_ids.filtered(lambda l: l.action == "link"))
            wiz.count_skip = len(wiz.line_ids.filtered(lambda l: l.action == "skip"))

    def _check_rights(self):
        user = self.env.user
        # สร้างบัญชีภายใน = license + ให้สิทธิ์ HR (เห็นเงินเดือน) — เฉพาะผู้ดูแลระบบ (Access Rights)
        if not user.has_group("base.group_erp_manager"):
            raise AccessError(_("นำเข้าผู้ใช้ได้เฉพาะผู้ดูแลระบบ (Administration: Access Rights)"))

    def _reopen(self):
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id,
                "view_mode": "form", "target": "new", "name": _("นำเข้าผู้ใช้จาก Excel")}

    # ------------------------------------------------------------------ template
    def action_download_template(self):
        self._check_rights()
        import xlsxwriter
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        head = wb.add_format({"bold": True, "bg_color": "#DCE6F1", "border": 1, "text_wrap": True, "valign": "top"})
        ws = wb.add_worksheet("ผู้ใช้")
        for col, (title, width) in enumerate(zip(HEADERS, (14, 28, 36, 16, 20))):
            ws.write(0, col, title, head)
            ws.set_column(col, col, width)
        ws.write_row(1, 0, ["650123", "ตัวอย่าง ลบแถวนี้ได้", "", ROLES[0][1], "ใช่"])
        ws.data_validation(1, 3, 2000, 3, {"validate": "list", "source": [label for _k, label in ROLES]})
        ws.data_validation(1, 4, 2000, 4, {"validate": "list", "source": ["ใช่", "ไม่"]})
        ws.freeze_panes(1, 0)
        info = wb.add_worksheet("คำอธิบาย")
        info.set_column(0, 0, 22)
        info.set_column(1, 1, 90)
        rows = [("คอลัมน์", "วิธีกรอก"),
                ("รหัสพนักงาน", "ต้องตรงกับ \"รหัสพนักงาน\" ในข้อมูลพนักงาน ระบบผูกบัญชีกับพนักงานคนนั้น"),
                ("อีเมล/login", "ใช้ล็อกอิน เว้นว่าง = ใช้อีเมลงานในข้อมูลพนักงาน"),
                ("ส่งลิงก์ตั้งรหัสผ่าน", "ใช่ = ส่งอีเมลให้ตั้งรหัสผ่านเอง · ไม่ = IT ตั้งให้ที่ Users › Change Password")]
        rows += [("บทบาท: " + label, ROLE_HELP[key]) for key, label in ROLES]
        rows += [("หมายเหตุ", "บัญชีใหม่ 1 คน = license Odoo เพิ่ม 1 · คนที่มีบัญชีแล้วระบบข้ามให้")]
        for r, (a, b) in enumerate(rows):
            info.write(r, 0, a, head if r == 0 else None)
            info.write(r, 1, b, head if r == 0 else None)
        wb.close()
        att = self.env["ir.attachment"].create({
            "name": "template_นำเข้าผู้ใช้.xlsx", "datas": base64.b64encode(buf.getvalue()),
            "res_model": self._name, "res_id": self.id,
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
        return {"type": "ir.actions.act_url", "url": "/web/content/%s?download=true" % att.id, "target": "self"}

    # ------------------------------------------------------------------ preview
    def _read_rows(self):
        if not self.file:
            raise UserError(_("เลือกไฟล์ Excel ก่อน"))
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(base64.b64decode(self.file)), read_only=True, data_only=True)
        except Exception as error:
            raise UserError(_("อ่านไฟล์ไม่ได้ ต้องเป็น .xlsx จาก template (%s)", error)) from error
        ws = wb["ผู้ใช้"] if "ผู้ใช้" in wb.sheetnames else wb.worksheets[0]
        out = []
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            vals = [("" if v is None else str(v).strip()) for v in (list(row) + [None] * 5)[:5]]
            if vals[0].endswith(".0"):   # รหัสที่ Excel เก็บเป็นตัวเลข
                vals[0] = vals[0][:-2]
            if not any(vals) or vals[1].startswith("ตัวอย่าง"):
                continue
            out.append((idx, vals))
        return out

    def action_preview(self):
        self._check_rights()
        self.line_ids.unlink()
        Users = self.env["res.users"].sudo().with_context(active_test=False)
        Emp = self.env["hr.employee"].sudo()
        unlinked = Users.search([("share", "=", False), ("active", "=", True)]).filtered(
            lambda u: not u.employee_ids and not u._is_superuser() and u.login != "admin")
        role_by_label = {label: key for key, label in ROLES}
        seen_logins, seen_emps, lines = {}, {}, []
        for row, (code, name, login, role_label, reset) in self._read_rows():
            vals = {"wizard_id": self.id, "row": row, "code": code, "name_in_file": name,
                    "role": role_by_label.get(role_label), "send_reset": reset != "ไม่"}
            emp = Emp.search([("registration_number", "=", code)], limit=2) if code else Emp
            if len(emp) != 1:
                vals.update(action="skip", reason=_("ไม่พบรหัสพนักงานนี้") if not emp else _("รหัสพนักงานนี้มีมากกว่า 1 คน"))
                lines.append(vals)
                continue
            vals["employee_id"] = emp.id
            if emp.id in seen_emps:
                vals.update(action="skip", reason=_("พนักงานคนนี้อยู่แถว %s แล้ว", seen_emps[emp.id]))
                lines.append(vals)
                continue
            seen_emps[emp.id] = row
            login = (login or emp.work_email or "").strip().lower()
            vals["login"] = login
            if not vals["role"]:
                vals.update(action="skip", reason=_("บทบาทไม่ถูกต้อง (เลือกจาก dropdown)"))
            elif emp.user_id:
                vals.update(action="skip", user_id=emp.user_id.id, reason=_("มีบัญชีแล้ว: %s", emp.user_id.login))
            elif not login:
                vals.update(action="skip", reason=_("ไม่มีอีเมล — กรอกช่องอีเมล/login ในไฟล์"))
            elif login in seen_logins:
                vals.update(action="skip", reason=_("login ซ้ำกับแถว %s ในไฟล์", seen_logins[login]))
            else:
                taken = Users.search([("login", "=ilike", login)], limit=1)
                suspects = unlinked.filtered(lambda u: login in ((u.login or "").lower(), (u.email or "").lower())
                                             or (len(_local(login)) >= 4 and _local(login) in (_local(u.login), _local(u.email))))
                if taken and not taken.employee_ids:
                    vals.update(action="link", user_id=taken.id,
                                reason=_("มีบัญชี login นี้อยู่แล้วแต่ยังไม่ผูกพนักงาน → ผูกให้ (ไม่เพิ่ม license)"))
                elif taken:
                    vals.update(action="skip", reason=_("login %s เป็นของ %s อยู่แล้ว", login, taken.employee_ids[:1].name))
                elif suspects:
                    vals.update(action="skip", user_id=suspects[:1].id,
                                reason=_("สงสัยว่าเป็นคนเดียวกับบัญชีเดิม %s (%s) — ถ้าใช่ เปลี่ยนเป็น \"ผูกบัญชีเดิม\" ถ้าไม่ใช่ เปลี่ยนเป็น \"สร้างใหม่\"",
                                         suspects[:1].name, suspects[:1].login))
                else:
                    vals.update(action="create", reason=_("สร้างบัญชีใหม่"))
            seen_logins.setdefault(login, row)
            lines.append(vals)
        if not lines:
            raise UserError(_("ไม่พบรายชื่อในไฟล์ (เริ่มกรอกแถวที่ 2 ใต้หัวตาราง)"))
        self.env["hr.user.import.line"].create(lines)
        self.state = "preview"
        return self._reopen()

    # ------------------------------------------------------------------ confirm
    def action_confirm(self):
        self._check_rights()
        Users = self.env["res.users"].sudo().with_context(no_reset_password=True, tracking_disable=True)
        group_ids = {role: [self.env.ref(x).id for x in xmlids if self.env.ref(x, raise_if_not_found=False)]
                     for role, xmlids in ROLE_GROUPS.items()}
        for line in self.line_ids.filtered(lambda l: l.action in ("create", "link")):
            emp = line.employee_id.sudo()
            if emp.user_id:
                line.write({"action": "skip", "result": _("ข้าม: มีบัญชีแล้ว %s", emp.user_id.login)})
                continue
            groups = [(4, g) for g in group_ids[line.role]]
            if line.action == "link":
                # บัญชีเดิมมีงานอื่นอยู่แล้ว: เพิ่มเฉพาะสิทธิ์งานบุคคล ห้ามใส่ "เห็นเฉพาะแอปงานบุคคล"
                # (กลุ่มนั้นซ่อนแอปอื่นทั้งหมด — prod 17 พ.ย. 5 คนเห็นแต่แอปงานบุคคล)
                app_only = self.env.ref("autozone_hr_recruitment.group_hr_app_only", raise_if_not_found=False)
                groups = [cmd for cmd in groups if not app_only or cmd[1] != app_only.id]
                user = line.user_id.sudo()
                if not user or user.employee_ids:
                    line.result = _("ข้าม: ไม่มีบัญชีให้ผูก หรือบัญชีผูกกับคนอื่นแล้ว")
                    continue
                user.groups_id = groups
            else:
                if not line.login or Users.with_context(active_test=False).search_count([("login", "=ilike", line.login)]):
                    line.result = _("ข้าม: login ว่างหรือมีคนใช้แล้ว")
                    continue
                user = Users.create({"name": emp.name, "login": line.login, "email": emp.work_email or line.login,
                                     "groups_id": groups})
            emp.user_id = user
            msg = _("ผูกบัญชีเดิมแล้ว") if line.action == "link" else _("สร้างแล้ว")
            password = False
            if line.send_reset:
                try:
                    with self.env.cr.savepoint():
                        user.with_context(create_user=True).action_reset_password()
                    msg += _(" · ส่งลิงก์ตั้งรหัสผ่านแล้ว")
                except Exception as error:   # ไม่มีเมลเซิร์ฟเวอร์ / อีเมลผิด -> บัญชีใหม่ได้รหัสชั่วคราวแทน
                    msg += _(" · ส่งลิงก์ไม่ได้ (%s)", error)
                    password = line.action == "create"
            elif line.action == "create":
                password = True
            # บัญชีเดิมที่ผูกให้ (link) ไม่แตะรหัสผ่าน — เจ้าของอาจใช้อยู่แล้ว
            if password:
                # บัญชีใหม่ที่ไม่ได้ส่งลิงก์ = ไม่มีรหัสผ่าน เข้าระบบไม่ได้ -> ออกรหัสชั่วคราว (แสดงในไฟล์ผลครั้งเดียว)
                password = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _i in range(10))
                # เขียน hash ตรงแบบที่ inverse ของ Odoo ทำ — user.password = ... จะส่งอีเมล
                # "Security Update: Password Changed" ทุกคน (HR สั่ง 17 พ.ย.: ห้ามส่งอีเมล)
                user._set_encrypted_password(user.id, user._crypt_context().hash(password))
                msg += _(" · รหัสผ่านชั่วคราวอยู่ในไฟล์ผล")
            line.write({"user_id": user.id, "result": msg, "password": password or False})
        self._build_result()
        self.state = "done"
        return self._reopen()

    def _build_result(self):
        import xlsxwriter
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {"in_memory": True})
        head = wb.add_format({"bold": True, "bg_color": "#DCE6F1", "border": 1})
        ws = wb.add_worksheet("ผลนำเข้า")
        cols = ["แถว", "รหัสพนักงาน", "พนักงาน", "login", "บทบาท", "ทำอะไร", "ผล / เหตุผล", "รหัสผ่านชั่วคราว"]
        for c, t in enumerate(cols):
            ws.write(0, c, t, head)
        for r, l in enumerate(self.line_ids.sorted("row"), start=1):
            ws.write_row(r, 0, [l.row, l.code or "", l.employee_id.name or l.name_in_file or "", l.login or "",
                                dict(ROLES).get(l.role, ""), dict(ACTIONS).get(l.action, ""), l.result or l.reason or "",
                                l.password or ""])
        ws.set_column(0, 0, 6); ws.set_column(1, 1, 12); ws.set_column(2, 3, 30); ws.set_column(4, 5, 14); ws.set_column(6, 6, 70)
        ws.set_column(7, 7, 18)
        wb.close()
        self.write({"result_file": base64.b64encode(buf.getvalue()), "result_filename": "ผลนำเข้าผู้ใช้.xlsx"})


class HrUserImportLine(models.TransientModel):
    _name = "hr.user.import.line"
    _description = "รายชื่อนำเข้าผู้ใช้"
    _order = "row"

    wizard_id = fields.Many2one("hr.user.import", required=True, ondelete="cascade")
    row = fields.Integer(string="แถว")
    code = fields.Char(string="รหัสพนักงาน")
    name_in_file = fields.Char(string="ชื่อในไฟล์")
    employee_id = fields.Many2one("hr.employee", string="พนักงาน")
    login = fields.Char(string="login")
    role = fields.Selection(ROLES, string="บทบาท")
    send_reset = fields.Boolean(string="ส่งลิงก์ตั้งรหัส")
    action = fields.Selection(ACTIONS, string="ทำอะไร", required=True, default="skip")
    user_id = fields.Many2one("res.users", string="บัญชี")
    reason = fields.Char(string="เหตุผล")
    result = fields.Char(string="ผล")
    password = fields.Char(string="รหัสผ่านชั่วคราว")
