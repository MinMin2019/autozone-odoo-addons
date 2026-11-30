# custom_asset_check_xlsx — Asset Check Report: Export Excel

เพิ่มปุ่ม **Excel** ข้างปุ่ม **Print** ในหน้าต่าง Asset Check Report

- เงื่อนไขเดียวกับ PDF (ใช้ `_get_assets()` ของ `custom_asset_tracking`)
- 1 sheet ต่อสาขา (Main Analytic), หัวหมวดตาม Asset Model เรียงตามเลขบัญชีสินทรัพย์
- คอลัมน์: ลำดับ, รหัสทรัพย์สิน, ชื่อ, Brand, Model, Serial Number, ผู้ถือครอง, Location,
  Description, วันที่ได้มา, มูลค่าเดิม, สภาพดี, ชำรุด, ไม่พบ, หมายเหตุ
- แถวรวมใช้ `=SUBTOTAL(9, …)` → กรองแล้วยอดเปลี่ยนตาม
- ไม่มีรูป (ดูรูปใน PDF)

ขึ้นกับ: `custom_asset_tracking` ≥ 1.7.0, `asset_module` (x_asset_brand/model/serial/description)
ฟิลด์ Studio `x_studio_asset_code`, `x_studio_location` ใช้ถ้ามีใน DB
