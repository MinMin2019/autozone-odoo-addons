{
    "name": "Autozone PR/BN Auto Number",
    "version": "18.0.1.0.0",
    "category": "Autozone/Accounting",
    "author": "Autozone",
    "summary": "รายงานการชำระเงิน (PR) และใบวางบิล (BN): ระบบออกเลขให้เองทุกใบ แก้เลขเองไม่ได้ "
               "ตัวนับแยกรายเดือนตาม 'วันที่' ของเอกสาร (คีย์ย้อนหลังได้เลขของเดือนนั้น ต่อจากเลขสูงสุดที่ใช้แล้ว) "
               "แก้วันที่ใบร่างเป็นเดือนอื่น = ออกเลขใหม่ของเดือนนั้น",
    "depends": ["custom_vendor_payment_report", "custom_billing_note"],
    "data": [
        "views/doc_number_views.xml",
        "data/sequence_setup.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
