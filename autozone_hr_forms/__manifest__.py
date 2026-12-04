{
    "name": "Autozone HR Forms",
    "summary": "แบบฟอร์มบุคคลในระบบ: ใบลาออก FM-HR-27, ประเมิน OJT FM-HR-12, Skill Map FM-HR-14, ความยินยอมข้อมูลอ่อนไหว",
    "description": """
Autozone HR Forms
=================

แบบฟอร์มกระดาษของฝ่ายบุคคล ทำเป็นระเบียนใน Odoo ตามช่องในฟอร์มจริง:

* FM-HR-27 ใบลาออก — อนุมัติตามลำดับ ผู้จัดการ → GM → แผนกบุคคล → กรรมการผู้จัดการ
  (หาจากผังองค์กร) พร้อมแบบสำรวจคืนของส่วน HR / ส่วนบัญชี แล้วลงลาออกในระบบได้จากใบลาออก
* ใบขอย้าย / ปรับตำแหน่ง / ปรับค่าจ้าง / ผ่านทดลองงาน — ผู้จัดการฝ่าย (ต้นสังกัด + ปลายทาง)
  → สายงาน → ฝ่ายบุคคลกดบันทึก แล้วระบบแก้หน้าพนักงานและสัญญาจ้างให้
* FM-HR-12 ใบประเมินผลการปฏิบัติงานหลังการฝึกอบรม OJT — 10 หัวข้อ ผ่านที่ 40 คะแนน
* FM-HR-14 แบบประเมินทักษะ Skill Map — หัวข้อ Skill/Task ต่อตำแหน่ง ประเมินเป็นครั้ง
  ระดับ A–E, ผ่านทดลองงานที่ 75% และตาราง Skill Map Chart
* FM-HR-04 หน้า 3 การขอความยินยอมใช้ข้อมูลส่วนตัว (ข้อมูลอ่อนไหว 5 ข้อ) บนหน้าพนักงาน
""",
    # 1.4.1: ใบลาออกอนุมัติขั้นสุดท้ายไม่ล้มเพราะร่างใบขอทดแทน (ใช้แผนกของตำแหน่ง + savepoint)
    # 1.5.0: ติดตามทดลองงาน 30-60-90 วัน (hr.probation) + cron แจ้งเตือน 15 วันก่อนครบ
    # 1.6.0: เริ่มงาน -> Activity Plan "รับพนักงานใหม่เข้าระบบ (FM-HR-29)" ให้ HR
    # 1.6.1: ใบผ่านทดลองงานดึงค่าจ้างผ่านทดลองงานจากใบสมัคร
    "version": "18.0.1.8.1",
    "license": "LGPL-3",
    "author": "Autozone IT",
    "category": "Autozone/HR",
    "depends": [
        "hr_contract",
        "autozone_hr_recruitment",   # org-chart approver resolution (autozone.manpower.approver)
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/sequence.xml",
        "data/onboarding_plan.xml",
        "views/resignation_views.xml",
        "views/personnel_change_views.xml",
        "views/ojt_views.xml",
        "views/skillmap_views.xml",
        "views/hr_employee_views.xml",
        "views/probation_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "auto_install": False,
    "application": False,
}
