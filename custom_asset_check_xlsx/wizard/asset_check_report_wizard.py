# -*- coding: utf-8 -*-
import base64
import io
from datetime import datetime

from odoo import _, fields, models
from odoo.exceptions import UserError

# ฟิลด์จาก Odoo Studio (state=manual) มีเฉพาะ DB ที่เคยใช้ Studio → เช็คก่อนใช้เสมอ
ASSET_CODE_FIELD = 'x_studio_asset_code'
LOCATION_FIELD = 'x_studio_location'
# ฟิลด์จาก asset_module — กันไว้เผื่อ DB ไหนไม่มี
EXTRA_FIELDS = ('x_asset_brand', 'x_asset_model', 'x_asset_serial', 'x_asset_description')


class AssetCheckReportWizard(models.TransientModel):
    _inherit = 'az.asset.check.report.wizard'

    def action_export_xlsx(self):
        self.ensure_one()
        # เงื่อนไขเดียวกับ action_print ของ custom_asset_tracking
        if not (self.asset_ids or self.branch_ids or self.custodian_ids):
            raise UserError(_('กรุณาเลือกสาขา หรือ ผู้รับผิดชอบ อย่างน้อย 1 อย่าง'))
        assets = self._get_assets()
        if not assets:
            raise UserError(_('ไม่พบทรัพย์สินตามเงื่อนไขที่เลือก'))

        today = fields.Date.context_today(self)
        content = self._build_check_xlsx(self._prepare_check_sections(assets), today)
        attachment = self.env['ir.attachment'].create({
            'name': 'Asset_Check_%s.xlsx' % today.strftime('%Y%m%d'),
            'type': 'binary',
            'datas': base64.b64encode(content),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%d?download=true' % attachment.id,
            'target': 'self',
        }

    def _prepare_check_sections(self, assets):
        """[{'branch', 'company', 'count', 'groups': [{'name', 'lines': [dict]}]}]
        จัดกลุ่ม/เรียงแบบเดียวกับ PDF: สาขาตามชื่อ → หมวดตามเลขบัญชีสินทรัพย์ (ไม่มีหมวดท้ายสุด)
        """
        Asset = self.env['account.asset']
        has = {f: f in Asset._fields for f in (ASSET_CODE_FIELD, LOCATION_FIELD) + EXTRA_FIELDS}

        def val(asset, fname):
            return (asset[fname] or '') if has[fname] else ''

        # ชื่อผู้ถือครองอ่านจาก hr.employee.public — user บัญชีส่วนใหญ่ไม่มีสิทธิ์ HR
        names = {
            emp.id: emp.name
            for emp in self.env['hr.employee.public'].with_context(active_test=False).browse(
                assets.custodian_id.ids)
        }

        by_branch = {}
        for asset in assets:
            by_branch.setdefault(asset.main_analytic_account_id, Asset)
            by_branch[asset.main_analytic_account_id] |= asset

        sections = []
        for branch in sorted(by_branch, key=lambda b: b.name or '~'):
            branch_assets = by_branch[branch].sorted(
                lambda a: (not a.model_id, a.model_id.account_asset_id.code or '~',
                           a.model_id.name or '', val(a, ASSET_CODE_FIELD), a.name or '')
            )
            groups = []
            for seq, asset in enumerate(branch_assets, start=1):
                group_name = asset.model_id.name or _('ไม่ระบุหมวด')
                if not groups or groups[-1]['name'] != group_name:
                    groups.append({'name': group_name, 'lines': []})
                groups[-1]['lines'].append({
                    'seq': seq,
                    'code': val(asset, ASSET_CODE_FIELD),
                    'name': asset.name or '',
                    'brand': val(asset, 'x_asset_brand'),
                    'model': val(asset, 'x_asset_model'),
                    'serial': val(asset, 'x_asset_serial'),
                    'custodian': names.get(asset.custodian_id.id, ''),
                    'location': val(asset, LOCATION_FIELD),
                    'description': val(asset, 'x_asset_description'),
                    'date': asset.acquisition_date,
                    'value': asset.original_value or 0.0,
                })
            sections.append({
                'branch_name': branch.display_name or _('ไม่ระบุสาขา'),
                'company': branch_assets[:1].company_id or self.env.company,
                'count': len(branch_assets),
                'groups': groups,
            })
        return sections

    def _build_check_xlsx(self, sections, print_date):
        """1 sheet ต่อสาขา คอลัมน์เดียวกับ PDF (ไม่มีรูป) + ช่องผลตรวจให้กรอก + รวมมูลค่า =SUBTOTAL(9)"""
        import xlsxwriter
        from xlsxwriter.utility import xl_rowcol_to_cell

        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {'in_memory': True})
        font = {'font_name': 'Tahoma', 'font_size': 10}
        f_title = wb.add_format(dict(font, bold=True, font_size=14))
        f_info = wb.add_format(font)
        f_bold = wb.add_format(dict(font, bold=True))
        f_head = wb.add_format(dict(font, bold=True, bg_color='#EEEEEE', border=1,
                                    align='center', valign='vcenter', text_wrap=True))
        f_group = wb.add_format(dict(font, bold=True, bg_color='#F3F3F3', border=1))
        f_txt = wb.add_format(dict(font, border=1, valign='top', text_wrap=True))
        f_ctr = wb.add_format(dict(font, border=1, valign='top', align='center'))
        f_date = wb.add_format(dict(font, border=1, valign='top', align='center',
                                    num_format='dd/mm/yyyy'))
        f_num = wb.add_format(dict(font, border=1, valign='top', num_format='#,##0.00'))
        f_tot_lbl = wb.add_format(dict(font, bold=True, border=1, align='right'))
        f_tot = wb.add_format(dict(font, bold=True, border=1, num_format='#,##0.00'))

        cols = [
            ('ลำดับ', 6), ('รหัสทรัพย์สิน', 14), ('ชื่อทรัพย์สิน', 38), ('Brand', 14),
            ('Model', 14), ('Serial Number', 18), ('ผู้ถือครอง', 22), ('Location', 16),
            ('Description', 30), ('วันที่ได้มา', 12), ('มูลค่าเดิม', 14),
            ('สภาพดี', 8), ('ชำรุด', 8), ('ไม่พบ', 8), ('หมายเหตุ', 24),
        ]
        last_col = len(cols) - 1
        VAL_COL = 10
        used_names = set()

        for sec in sections:
            # ชื่อ sheet: ≤31 ตัว ห้าม []:*?/\ และห้ามซ้ำ (ไม่สนตัวพิมพ์)
            base = ''.join('_' if c in '[]:*?/\\' else c for c in sec['branch_name'])[:28] or 'Sheet'
            name, n = base, 1
            while name.lower() in used_names:
                n += 1
                name = '%s_%d' % (base, n)
            used_names.add(name.lower())
            ws = wb.add_worksheet(name)
            for ci, (_label, width) in enumerate(cols):
                ws.set_column(ci, ci, width)

            ws.write(0, 0, 'รายงานตรวจเช็คทรัพย์สิน', f_title)
            ws.write(1, 0, sec['company'].name, f_info)
            ws.write(2, 0, 'สาขา: %s    จำนวน: %d รายการ    วันที่พิมพ์: %s    วันที่ตรวจ: ............'
                     % (sec['branch_name'], sec['count'], print_date.strftime('%d/%m/%Y')), f_info)
            hr = 4
            for ci, (label, _w) in enumerate(cols):
                ws.write(hr, ci, label, f_head)
            ws.freeze_panes(hr + 1, 0)
            ws.autofilter(hr, 0, hr, last_col)

            r = first_data = hr + 1
            total = 0.0
            for group in sec['groups']:
                ws.merge_range(r, 0, r, last_col, '%s (%d)' % (group['name'], len(group['lines'])), f_group)
                r += 1
                for line in group['lines']:
                    ws.write_number(r, 0, line['seq'], f_ctr)
                    ws.write(r, 1, line['code'], f_ctr)
                    ws.write(r, 2, line['name'], f_txt)
                    ws.write(r, 3, line['brand'], f_txt)
                    ws.write(r, 4, line['model'], f_txt)
                    ws.write(r, 5, line['serial'], f_txt)
                    ws.write(r, 6, line['custodian'], f_txt)
                    ws.write(r, 7, line['location'], f_txt)
                    ws.write(r, 8, line['description'], f_txt)
                    if line['date']:
                        ws.write_datetime(r, 9, datetime.combine(line['date'], datetime.min.time()), f_date)
                    else:
                        ws.write_blank(r, 9, None, f_date)
                    ws.write_number(r, VAL_COL, line['value'], f_num)
                    for ci in range(11, 14):
                        ws.write_blank(r, ci, None, f_ctr)
                    ws.write_blank(r, 14, None, f_txt)
                    total += line['value']
                    r += 1

            # SUBTOTAL(9) = ไม่นับแถวที่ซ่อนตอนกรอง (แถวหมวดเป็น merge ข้อความ ไม่ถูกนับ)
            ws.merge_range(r, 0, r, VAL_COL - 1, 'รวม %d รายการ' % sec['count'], f_tot_lbl)
            ws.write_formula(r, VAL_COL, '=SUBTOTAL(9,%s:%s)' % (
                xl_rowcol_to_cell(first_data, VAL_COL), xl_rowcol_to_cell(r - 1, VAL_COL)), f_tot, total)
            r += 2
            ws.write(r, 0, 'สรุปผล — ทั้งหมด %d รายการ    สภาพดี ........ รายการ    '
                           'ชำรุด ........ รายการ    ไม่พบ ........ รายการ' % sec['count'], f_bold)

            ws.set_landscape()
            ws.set_paper(9)  # A4
            ws.fit_to_pages(1, 0)
            ws.repeat_rows(hr)

        wb.close()
        return buf.getvalue()
