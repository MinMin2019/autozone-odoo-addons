# -*- coding: utf-8 -*-
{
    'name': 'Purchase: RFQ Menu Shows RFQs Only',
    'summary': 'เมนู Requests for Quotation แสดงเฉพาะใบขอราคา (ร่าง/ส่งแล้ว/รออนุมัติ/ยกเลิก) ไม่ปน PO ที่ยืนยันแล้ว',
    'version': '18.0.1.0.0',
    'category': 'Autozone/Purchase',
    'author': 'Autozone',
    'license': 'LGPL-3',
    'depends': ['purchase'],
    'data': [
        'views/purchase_actions.xml',
    ],
    'installable': True,
    'application': False,
}
