# -*- coding: utf-8 -*-
{
    'name': "Asset Sell from Sales Receipt (CT)",
    'summary': "ขายทรัพย์สินโดยเลือกใบเสร็จขาย (CT) ได้ ไม่ต้องเป็น Customer Invoice",
    'description': """
หน้า Modify Depreciation > ขาย ช่อง Customer Invoice เดิม Odoo ให้เลือกได้แค่
Customer Invoice (out_invoice) แต่ Autozone ขายทรัพย์สินด้วยใบเสร็จขาย CT
(สมุด RCV = Sales Receipt) จึงค้นไม่เจอ โมดูลนี้เปิดให้เลือก Sales Receipt ได้ด้วย

ขายหลายทรัพย์สินในใบ CT เดียว: ทำทีละทรัพย์สิน เลือก CT ใบเดิม แล้วเลือก
Invoice Line ของบรรทัดที่ตรงกับทรัพย์สินตัวนั้น (CT ต้องแยกบรรทัดต่อทรัพย์สิน)
    """,
    'author': 'Autozone',
    'website': "https://www.autozonegroup.com",
    'category': 'Autozone/Accounting',
    'version': '18.0.1.0.0',
    'depends': ['account_asset'],
    'data': [],
    'license': 'LGPL-3',
}
