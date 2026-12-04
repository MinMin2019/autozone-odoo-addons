import base64
import io
import os
import re
import zipfile

from markupsafe import Markup

from odoo import _, fields, models
from odoo.exceptions import UserError
from odoo.tools.image import base64_to_image

_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
# A phone photo is a few MB; anything far past that inside a zip is not a
# portrait and would only eat the worker's memory.
_MAX_BYTES = 20 * 1024 * 1024
# "12730.jpg", "12730 สมชาย.jpg", "12730_somchai.png" → 12730
_CODE = re.compile(r"^\s*([A-Za-z0-9]+)")


class EmployeePhotoImport(models.TransientModel):
    _name = "autozone.employee.photo.import"
    _description = "นำเข้ารูปพนักงานทีละหลายคน"

    attachment_ids = fields.Many2many(
        "ir.attachment", string="ไฟล์รูป หรือ zip",
        help="เลือกรูปได้หลายไฟล์พร้อมกัน หรือรวมเป็นไฟล์ .zip ไฟล์เดียว "
             "ตั้งชื่อไฟล์ขึ้นต้นด้วยรหัสพนักงาน เช่น 12730.jpg หรือ 12730 สมชาย.jpg")
    overwrite = fields.Boolean(string="แทนรูปเดิมที่มีอยู่แล้ว", default=True)
    state = fields.Selection([("draft", "draft"), ("done", "done")], default="draft")
    result_html = fields.Html(string="ผลการนำเข้า", readonly=True, sanitize=False)

    def _files(self):
        """(filename, bytes) for every image, unpacking zips."""
        for attachment in self.attachment_ids:
            raw = base64.b64decode(attachment.datas or b"")
            name = attachment.name or ""
            if name.lower().endswith(".zip"):
                try:
                    archive = zipfile.ZipFile(io.BytesIO(raw))
                except zipfile.BadZipFile:
                    yield name, None
                    continue
                for info in archive.infolist():
                    base = os.path.basename(info.filename)
                    # macOS zips carry "__MACOSX/._12730.jpg" shadows of every file
                    if info.is_dir() or not base or base.startswith(".") or "__MACOSX" in info.filename:
                        continue
                    if info.file_size > _MAX_BYTES:
                        yield base, None
                        continue
                    yield base, archive.read(info)
            else:
                yield name, raw

    def action_import(self):
        self.ensure_one()
        if not self.attachment_ids:
            raise UserError(_("ยังไม่ได้เลือกไฟล์รูป"))
        Employee = self.env["hr.employee"]
        done, kept, missing, bad = [], [], [], []
        for filename, data in self._files():
            stem, ext = os.path.splitext(filename)
            if data is None or ext.lower() not in _IMAGE_EXT:
                bad.append((filename, _("ไม่ใช่ไฟล์รูป (ใช้ .jpg / .png) หรือไฟล์ใหญ่เกิน 20 MB")))
                continue
            match = _CODE.match(stem)
            code = match.group(1) if match else ""
            employee = Employee.search([("registration_number", "=", code)], limit=2) if code else Employee
            if len(employee) != 1:
                missing.append((filename, code))
                continue
            if employee.image_1920 and not self.overwrite:
                kept.append((filename, employee))
                continue
            datas = base64.b64encode(data)
            try:
                base64_to_image(datas)   # iPhone .heic renamed to .jpg ends up here
            except UserError:
                bad.append((filename, _("เปิดไฟล์รูปไม่ได้ (ไฟล์เสีย หรือเป็น HEIC ของ iPhone)")))
                continue
            employee.image_1920 = datas
            done.append((filename, employee))

        self.attachment_ids.unlink()
        self.write({"state": "done", "result_html": self._render(done, kept, missing, bad)})
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def _render(self, done, kept, missing, bad):
        def rows(items, fmt):
            return Markup("").join(Markup("<li>%s</li>") % fmt(item) for item in items)
        def who(item):
            return Markup("%s → %s %s") % (item[0], item[1].registration_number, item[1].name)
        parts = [Markup("<p><b>ใส่รูปแล้ว %s คน</b></p>") % len(done)]
        if missing:
            parts.append(Markup("<p class='text-danger'><b>ไม่พบรหัสพนักงาน %s ไฟล์</b> — "
                                "ชื่อไฟล์ต้องขึ้นต้นด้วยรหัสพนักงาน</p><ul>%s</ul>")
                         % (len(missing), rows(missing, lambda i: Markup("%s (รหัส \"%s\")") % i)))
        if bad:
            parts.append(Markup("<p class='text-danger'><b>ใช้ไม่ได้ %s ไฟล์</b></p><ul>%s</ul>")
                         % (len(bad), rows(bad, lambda i: Markup("%s — %s") % i)))
        if kept:
            parts.append(Markup("<p class='text-muted'><b>มีรูปอยู่แล้ว ไม่ได้แทน %s คน</b></p><ul>%s</ul>")
                         % (len(kept), rows(kept, who)))
        if done:
            parts.append(Markup("<details><summary>รายชื่อที่ใส่รูปแล้ว</summary><ul>%s</ul></details>")
                         % rows(done, who))
        return Markup("").join(parts)
