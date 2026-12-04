{
    "name": "Autozone HR Recruitment",
    "summary": "ใบขออัตรากำลัง อนุมัติตามผังองค์กร และ Pipeline ผู้สมัครตาม Flow การสรรหาของฝ่ายบุคคล",
    "description": """
Autozone HR Recruitment
=======================

ทำ Flow-ขั้นตอนการสรรหา.xlsx ของฝ่ายบุคคลให้เดินใน Odoo:

1. แผนกขออัตรา (ทดแทน / เพิ่มใหม่) ด้วยใบขออัตรากำลัง
2. ผู้จัดการฝ่ายอนุมัติ — อัตราเพิ่มใหม่ต้องผ่านสายงาน/รองกรรมการ/กรรมการอีกขั้น
   ผู้อนุมัติหาจากผังองค์กรเอง (ฝ่าย/สายงานของแผนก) ไม่อนุมัติ = กลับไปแก้ส่งใหม่
3. HR รับเรื่อง → เปิดรับสมัคร (รวมหน้าเว็บ /jobs) ผู้อนุมัติเห็นผู้สมัครของตำแหน่งนั้น
4. ผู้สมัคร: ใหม่ → คัดกรอง → สัมภาษณ์ → ประเมินผล → รออนุมัติจ้าง → นัดเริ่มงาน → เริ่มงานแล้ว
   ด่านรออนุมัติจ้างผ่านได้เมื่อสายงาน/กรรมการกดอนุมัติเท่านั้น
5. "เริ่มงาน" สร้างพนักงาน + สัญญาร่าง แล้วแจ้งแผนกให้กดรับทราบ
""",
    # 1.10.0: Settings › Employees › HR ผู้ดูแลงานบุคคล — hr_people() ให้คนนี้ก่อน แล้วคนในแผนกบุคคล
    # 1.4.1: hr.candidate.az_study_field (สาขาวิชา) -> employee.study_field
    # 1.5.0: นัดสัมภาษณ์ (ปฏิทิน + To-do ผู้สัมภาษณ์ + อีเมลผู้สมัคร) / เลื่อน / ไม่มา / ยกเลิก
    # 1.6.0: หลังสัมภาษณ์เดินเอง (คะแนนครบ -> ประเมินผล -> อนุมัติจ้าง), ไม่ผ่าน -> Refuse + อีเมลไทย, นัดเริ่มงาน
    # 1.7.0: First Interview (รอบแรก มีหรือไม่มีก็ได้) + นัดทางโทรศัพท์
    # 1.8.0: พิมพ์ FM-HR-05 ใบประเมินสัมภาษณ์
    # 1.8.1: ค่าจ้างที่เสนอเป็นรายเดือน/รายวัน (az_salary_offer_unit -> contract.az_wage_unit)
    # 1.8.2: หน่วยค่าจ้างแยก ทดลองงาน / ผ่านทดลองงาน (az_salary_after_unit)
    # 1.9.0: นำเข้าผู้ใช้จาก Excel (template + ตรวจก่อนสร้าง + กันซ้ำ)
    # 1.10.1: นำเข้าผู้ใช้จาก Excel เฉพาะผู้ดูแลระบบ (เดิม HR Manager ก็ได้ = MD/รอง MD/HR สร้าง user + ให้สิทธิ์ HR ได้)
    # 1.10.2: HR ผู้ดูแลงานบุคคล (Settings) ใช้ได้แม้บัญชียังไม่ผูกพนักงาน
    # 1.10.3: นำเข้าผู้ใช้ — บัญชีใหม่ที่ไม่ส่งลิงก์ (หรือส่งไม่ได้) ได้รหัสผ่านชั่วคราวในไฟล์ผล
    # 1.10.4: ตั้งรหัสชั่วคราวแบบเขียน hash ตรง — ไม่มีอีเมล "Password Changed" (HR: ปิดการส่งอีเมล)
    # 1.10.5: วันสิ้นสุดสัญญาบนใบสมัคร (ใบขออัตราแบบมีกำหนดระยะเวลา) -> สัญญาร่างตอนกด "เริ่มงาน"
    # 1.10.6: นำเข้าผู้ใช้ "ผูกบัญชีเดิม" ไม่ใส่กลุ่มเห็นเฉพาะแอปงานบุคคล (ไม่ซ่อนแอปเดิมของเขา)
    "version": "18.0.1.10.8",
    "license": "LGPL-3",
    "author": "Autozone IT",
    "category": "Autozone/HR",
    "depends": [
        "hr_recruitment",
        "website_hr_recruitment",
        "autozone_org_chart",      # division_id / line_id on departments, headcount plan on jobs
        "autozone_hr_blacklist",   # blacklist gate on applicants and new employees
        "autozone_hr_employee",    # hr.contract.term_type, probation_days, printed contracts
    ],
    "data": [
        "views/res_config_settings_views.xml",
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/sequence.xml",
        "data/interview_mail_templates.xml",
        "data/after_interview_data.xml",
        "wizard/reject_wizard_views.xml",
        "wizard/interview_wizard_views.xml",
        "wizard/onboarding_wizard_views.xml",
        "views/manpower_request_views.xml",
        "views/hr_applicant_views.xml",
        "views/hr_candidate_views.xml",
        "views/website_templates.xml",
        "views/menus.xml",
        "wizard/user_import_views.xml",   # งานบุคคล › นำเข้าผู้ใช้จาก Excel (HR Manager)
        "report/interview_appraisal.xml",   # พิมพ์ › ใบประเมินสัมภาษณ์ FM-HR-05
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
    "application": False,
}
