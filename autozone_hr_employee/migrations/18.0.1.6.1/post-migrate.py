def migrate(cr, version):
    # สัญญาที่ยังอยู่ในช่วงทดลองงานและไม่มีวันครบทดลองงาน (สร้างจากปุ่ม "เริ่มงาน" ก่อน 1.6.1)
    cr.execute("""
        UPDATE hr_contract
           SET trial_date_end = date_start + (probation_days - 1)
         WHERE trial_date_end IS NULL AND probation_days > 0 AND state IN ('draft', 'open')
           AND date_start + (probation_days - 1) >= CURRENT_DATE
    """)
