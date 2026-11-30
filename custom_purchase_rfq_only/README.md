# custom_purchase_rfq_only

แยกเมนูใบขอราคากับใบสั่งซื้อให้ชัดเจน

| เมนู | แสดง |
|---|---|
| Purchase → Orders → Requests for Quotation | สถานะ RFQ, RFQ Sent, To Approve, Cancelled |
| Purchase → Orders → Purchase Orders | สถานะ Purchase Order, Locked (มาตรฐาน Odoo ไม่ได้แก้) |

- แก้แค่ domain ของ action `purchase.purchase_rfq` ไม่แตะข้อมูล
- กด Confirm Order ในหน้า RFQ แล้ว ฟอร์มยังเปิดอยู่ตามปกติ แต่กลับไปที่รายการจะไม่เห็นใบนั้นแล้ว (ย้ายไปอยู่เมนู Purchase Orders)
- ถอนโมดูล → เมนู RFQ กลับมาแสดงทุกสถานะเหมือนเดิม
