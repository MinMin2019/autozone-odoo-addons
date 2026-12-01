{
    "name": "Product Change Report (รายงานการแก้ไขสินค้า / ปรับราคา)",
    "version": "18.0.1.0.0",
    "category": "Autozone/Accounting",
    "author": "Autozone",
    "summary": "เก็บประวัติการแก้ราคาขาย ต้นทุน รหัสสินค้า ชื่อ บาร์โค้ด หมวด และราคา Pricelist "
               "ใครแก้ เมื่อไร จากเท่าไรเป็นเท่าไร ดูที่เมนูบัญชี > รายงาน + Export Excel",
    "description": """
รายงานการแก้ไขสินค้า (Inventory) สำหรับฝ่ายบัญชี

* บันทึกอัตโนมัติทุกครั้งที่มีการแก้: ราคาขาย, ต้นทุน, รหัสสินค้า (Internal Reference),
  ชื่อสินค้า, บาร์โค้ด, หมวดสินค้า, ราคาใน Pricelist (เพิ่ม/แก้/ลบ)
* แยกที่มา: ผู้ใช้แก้เอง / นำเข้าไฟล์ / ระบบคำนวณเอง (ต้นทุนเฉลี่ยตอนรับของ)
* ติดตั้งครั้งแรกดึงประวัติย้อนหลัง: ราคาขายจาก chatter, ต้นทุนจาก
  "แก้ไขมูลค่าผลิตภัณฑ์ด้วยตนเอง" ใน stock valuation (เฉพาะสินค้าที่มีของตอนแก้)
* เมนู: บัญชี > รายงาน > รายงานการแก้ไขสินค้า (list/pivot/graph) และ Export Excel
* ปุ่ม "ประวัติแก้ไข" บนฟอร์มสินค้า
    """,
    "depends": ["account", "stock_account"],
    "data": [
        "security/ir.model.access.csv",
        "views/product_change_log_views.xml",
        "views/product_views.xml",
        "wizard/product_change_report_wizard_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
