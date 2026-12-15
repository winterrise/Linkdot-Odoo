from datetime import date

from odoo.tests import TransactionCase

# WBS of the reference test project (specification, chapter 14)
FUNDRAISING_WBS = [
    ('1', '前期規劃', None),
    ('1.1', '需求確認', ('2027-03-01', 3)),
    ('1.2', '預算編列', ('2027-03-04', 5)),
    ('1.3', '主管核定', ('2027-03-11', 2)),
    ('2', '宣傳製作', None),
    ('2.1', '文案撰寫', ('2027-03-15', 5)),
    ('2.2', '視覺設計', ('2027-03-17', 8)),
    ('2.3', '活動網站', None),
    ('2.3.1', '網頁設計', ('2027-03-22', 5)),
    ('2.3.2', '前端開發', ('2027-03-29', 10)),
    ('2.3.3', '功能測試', ('2027-04-12', 4)),
    ('3', '募款活動執行', None),
    ('3.1', '電子報發送', ('2027-04-19', 1)),
    ('3.2', '社群宣傳', ('2027-04-19', 15)),
    ('3.3', '活動正式上線', ('2027-04-20', 1)),
    ('4', '結案', None),
    ('4.1', '成果統計', ('2027-05-17', 5)),
    ('4.2', '財務核銷', ('2027-05-17', 10)),
    ('4.3', '結案報告', ('2027-05-31', 5)),
]


class ScheduleCase(TransactionCase):
    """Common fixtures: a Monday-to-Friday calendar in Asia/Taipei and the
    reference fundraising project."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, mail_create_nolog=True))
        cls.company = cls.env.company
        cls.company.tz = 'Asia/Taipei'
        cls.calendar = cls.env['resource.calendar'].create({
            'name': 'Taipei 40h (test)',
            'company_id': cls.company.id,
            'attendance_ids': [
                (0, 0, {'dayofweek': str(day), 'hour_from': start, 'hour_to': stop})
                for day in range(5)
                for start, stop in ((9, 12), (13, 18))
            ],
        })
        cls.project = cls.env['project.project'].create({
            'name': '2027 年度環境保育募款活動',
            'allow_gantt': True,
            'schedule_calendar_id': cls.calendar.id,
            'privacy_visibility': 'employees',
        })
        cls.tasks = cls.create_wbs(cls.project, FUNDRAISING_WBS)

    @classmethod
    def create_wbs(cls, project, structure):
        tasks = {}
        Task = cls.env['project.task']
        for code, name, plan in structure:
            parent_code = code.rpartition('.')[0]
            vals = {
                'name': name,
                'project_id': project.id,
                'parent_id': tasks[parent_code].id if parent_code else False,
            }
            if plan:
                vals.update(schedule_start=plan[0], schedule_duration=plan[1])
            tasks[code] = Task.create(vals)
        return tasks

    @staticmethod
    def d(value):
        return date.fromisoformat(value)
