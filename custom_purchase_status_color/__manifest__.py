{
    "name": "Purchase Status Colors",
    "version": "18.0.1.0.0",
    "category": "Autozone/Purchase",
    "author": "Autozone",
    "summary": "สีสถานะ + สีตัวอักษรแถว ในรายการ RFQ/PO: ขอเสนอราคา=เหลือง, "
               "ใบสั่งซื้อ=ดำ, รอออกบิล=ฟ้า, ออกบิลครบ=เขียว",
    "depends": ["purchase"],
    "data": [
        "views/purchase_order_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "custom_purchase_status_color/static/src/scss/purchase_status_color.scss",
        ],
    },
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
