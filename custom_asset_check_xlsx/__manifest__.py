# -*- coding: utf-8 -*-
{
    'name': 'Asset Check Report - Export Excel',
    'summary': 'ปุ่ม Excel บนหน้าต่าง Asset Check Report: ส่งออกรายการตรวจเช็คทรัพย์สินเป็น .xlsx (1 sheet ต่อสาขา)',
    'description': """
เพิ่มปุ่ม Excel ข้างปุ่ม Print ใน Asset Check Report (custom_asset_tracking)
ใช้ตัวกรองเดียวกับ PDF (สาขา / ผู้ถือครอง / รวมที่ไม่มีผู้ถือครอง / รายการที่ติ๊กจากลิสต์)
เฉพาะสถานะ Draft / Running / Paused

- 1 sheet ต่อสาขา แยกหัวหมวด (Asset Model) เรียงตามเลขบัญชีสินทรัพย์ของหมวด เหมือน PDF
- คอลัมน์ Brand / Model / Serial Number แยกกัน ไม่มีรูป
- ช่องผลตรวจ สภาพดี / ชำรุด / ไม่พบ / หมายเหตุ ว่างไว้ให้กรอก
- รวมมูลค่าเดิมด้วย =SUBTOTAL(9, ...) ยอดเปลี่ยนตามตัวกรอง

แยกเป็นโมดูลต่างหากเพื่อขึ้น production ได้โดยไม่ต้องอัปเกรด custom_asset_tracking
(ใช้ได้กับ custom_asset_tracking 1.7.0 ขึ้นไป: ต้องมี _get_assets, custodian_id, main_analytic_account_id)
""",
    'version': '18.0.1.0.0',
    'category': 'Autozone/Assets',
    'author': 'Autozone',
    'website': 'https://www.autozonegroup.com',
    'license': 'LGPL-3',
    'depends': ['custom_asset_tracking'],
    'data': [
        'views/asset_check_report_wizard_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
