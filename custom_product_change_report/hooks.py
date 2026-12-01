def post_init_hook(env):
    """ดึงประวัติย้อนหลัง: ราคาขายจาก chatter + ต้นทุนจาก valuation layer ที่แก้มือ"""
    env["az.product.change.log"]._backfill_history()
