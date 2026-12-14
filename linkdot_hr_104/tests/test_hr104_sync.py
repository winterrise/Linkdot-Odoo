import copy

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..tools.hr104_api import Hr104ApiError

TEAM_B = 5000000003  # 104 ids are 64-bit

CHART = {
    'id': 1, 'name': 'Root Org', 'parentId': 0, 'enable': 1, 'empId': 10, 'children': [
        {'id': 2, 'name': 'Dept A ', 'parentId': 1, 'enable': 1, 'empId': 11, 'children': [
            {'id': TEAM_B, 'name': 'Team B', 'parentId': 2, 'enable': 1, 'empId': 0, 'children': []},
        ]},
    ],
}

# id: (empNo, name, workStatus, depId, jobName)
PEOPLE = {
    10: ('E010', 'Boss', 1, 1, 'Director'),
    11: ('E011', 'Alice', 1, 2, 'Manager'),
    7000000012: ('E012', 'Bob', 1, TEAM_B, 'Officer'),
    13: ('E013', 'Carol', 3, 2, 'Officer'),
    14: ('E014', 'Dan', 0, 2, 'Officer'),
    15: ('E015', 'Eve', 2, TEAM_B, 'Assistant'),
}


def make_data():
    rows, profiles = [], {}
    for emp_id, (no, name, status, dep, job) in PEOPLE.items():
        rows.append({'id': emp_id, 'empNo': no, 'name': name + ' ', 'hireDate': '2020/01/02',
                     'workStatus': status, 'deptName': 'x', 'positionCatName': 'x', 'cardNo': ''})
        profiles[emp_id] = {
            'empId': emp_id,
            'basic': {'empNo': no, 'name': name, 'englishName': name.upper(), 'identityNo': 'A123456789',
                      'birthday': '1990/01/01'},
            'contact': {'email': '%s@old.example ' % name.lower(), 'tel': '02-1234', 'ext': '5%s' % no[-2:],
                        'mobile': '0912-000-%s' % no[-3:], 'privateMail': 'private@example.com',
                        'residenceAddr': 'secret street'},
            'work': {'depId': dep, 'depName': 'x', 'jobName': job, 'comName': 'Org Ltd',
                     'hireDate': '2020/01/02', 'workStatus': status},
        }
    return rows, profiles


class FakeClient:
    def __init__(self, chart=None, rows=None, profiles=None, fail=False):
        default_rows, default_profiles = make_data()
        self.chart = copy.deepcopy(chart or CHART)
        self.rows = rows if rows is not None else default_rows
        self.profiles_data = profiles if profiles is not None else default_profiles
        self.fail = fail

    def org_chart(self):
        if self.fail:
            raise Hr104ApiError("104 answered HTTP 401 on /oauth/token: invalid_client")
        return self.chart

    def employees(self):
        return self.rows

    def profiles(self, emp_ids):
        return {i: self.profiles_data[i] for i in emp_ids if i in self.profiles_data}

    def companies(self):
        return [{'id': 1, 'name': 'Org Ltd'}]


@tagged('post_install', '-at_install')
class TestHr104Sync(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        params = cls.env['ir.config_parameter'].sudo()
        params.set_str('linkdot_hr_104.api_key', 'ak_oat_cid.secret')
        params.set_str('linkdot_hr_104.email_domain', 'new.example')
        params.set_bool('linkdot_hr_104.create_users', True)
        cls.Sync = cls.env['linkdot.hr104.sync']
        cls.Employee = cls.env['hr.employee'].with_context(active_test=False)

    def emp(self, emp_id):
        return self.Employee.search([('linkdot_hr104_id', '=', str(emp_id))])

    def dept(self, dep_id):
        return self.env['hr.department'].with_context(active_test=False).search([('linkdot_hr104_id', '=', str(dep_id))])

    def test_first_sync(self):
        log = self.Sync.run(FakeClient())
        self.assertEqual(log.state, 'done', log.message)
        self.assertEqual(log.employees_fetched, 6)
        self.assertEqual(log.employees_created, 6)
        self.assertEqual(log.departments_created, 3)

        # departments, hierarchy and managers
        self.assertEqual(self.dept(2).name, 'Dept A')
        self.assertEqual(self.dept(TEAM_B).parent_id, self.dept(2))
        self.assertEqual(self.dept(2).parent_id, self.dept(1))
        self.assertEqual(self.dept(2).manager_id, self.emp(11))
        self.assertFalse(self.dept(TEAM_B).manager_id)

        bob = self.emp(7000000012)
        self.assertEqual(bob.name, 'Bob')
        self.assertEqual(bob.linkdot_hr104_emp_no, 'E012')
        self.assertEqual(bob.department_id, self.dept(TEAM_B))
        self.assertEqual(bob.job_title, 'Officer')
        self.assertEqual(bob.work_email, 'bob@new.example')
        self.assertEqual(bob.work_phone, '02-1234 #512')
        self.assertEqual(bob.mobile_phone, '0912-000-012')
        self.assertEqual(str(bob.linkdot_hr104_hire_date), '2020-01-02')
        self.assertEqual(bob.linkdot_hr104_work_status, '1')
        # Team B has no manager: the next one up (Alice); Alice reports to Boss
        self.assertEqual(bob.parent_id, self.emp(11))
        self.assertEqual(self.emp(11).parent_id, self.emp(10))
        self.assertFalse(self.emp(10).parent_id)

        # sensitive 104 data is not imported
        self.assertNotEqual(bob.sudo().identification_id, 'A123456789')
        self.assertFalse(bob.sudo().private_email)
        self.assertFalse(bob.sudo().private_street)

        # left: archived, no user; to report: no user; unpaid leave: user
        self.assertFalse(self.emp(13).active)
        self.assertFalse(self.emp(13).user_id)
        self.assertTrue(self.emp(14).active)
        self.assertFalse(self.emp(14).user_id)
        self.assertTrue(self.emp(15).user_id)

        user = bob.user_id
        self.assertEqual(user.login, 'bob@new.example')
        self.assertFalse(user.share)
        self.assertTrue(user.has_group('base.group_user'))
        self.assertEqual(log.users_created, 4)

    def test_second_sync_changes_nothing(self):
        self.Sync.run(FakeClient())
        log = self.Sync.run(FakeClient())
        self.assertEqual((log.employees_created, log.employees_updated, log.departments_created,
                          log.departments_updated, log.users_created, log.users_linked),
                         (0, 0, 0, 0, 0, 0))

    def test_leaving_and_rehire(self):
        self.Sync.run(FakeClient())
        bob = self.emp(7000000012)
        user = bob.user_id
        rows, profiles = make_data()
        for row in rows:
            if row['id'] == 7000000012:
                row['workStatus'] = 3
        log = self.Sync.run(FakeClient(rows=rows, profiles=profiles))
        self.assertEqual(log.employees_archived, 1)
        self.assertEqual(log.users_archived, 1)
        self.assertFalse(bob.active)
        self.assertFalse(user.active)

        log = self.Sync.run(FakeClient())
        self.assertTrue(bob.active)
        self.assertTrue(user.active)
        self.assertEqual(log.users_reactivated, 1)

    def test_user_archived_by_hand_stays_archived(self):
        self.Sync.run(FakeClient())
        user = self.emp(7000000012).user_id
        user.active = False
        self.Sync.run(FakeClient())
        self.assertFalse(user.active)

    def test_existing_records_are_matched(self):
        by_number = self.env['hr.employee'].create({'name': 'Old Alice', 'linkdot_hr104_emp_no': 'E011'})
        by_email = self.env['hr.employee'].create({'name': 'Old Bob', 'work_email': 'bob@new.example'})
        user = self.env['res.users'].create({'name': 'Boss', 'login': 'boss@new.example'})
        log = self.Sync.run(FakeClient())
        self.assertEqual(log.employees_created, 4)
        self.assertEqual(self.emp(11), by_number)
        self.assertEqual(by_number.name, 'Alice')
        self.assertEqual(self.emp(7000000012), by_email)
        self.assertEqual(self.emp(10).user_id, user)
        self.assertEqual(log.users_linked, 1)

    def test_users_off(self):
        self.env['ir.config_parameter'].sudo().set_bool('linkdot_hr_104.create_users', False)
        log = self.Sync.run(FakeClient())
        self.assertEqual(log.users_created, 0)
        self.assertFalse(self.emp(7000000012).user_id)

    def test_missing_profile_warns(self):
        rows, profiles = make_data()
        del profiles[7000000012]
        log = self.Sync.run(FakeClient(rows=rows, profiles=profiles))
        self.assertEqual(log.state, 'warning')
        self.assertIn('E012', log.message)
        self.assertEqual(self.emp(7000000012).name, 'Bob')

    def test_api_failure_changes_nothing(self):
        count = self.Employee.search_count([])
        log = self.Sync.run(FakeClient(fail=True))
        self.assertEqual(log.state, 'failed')
        self.assertIn('invalid_client', log.message)
        self.assertEqual(self.Employee.search_count([]), count)

    def test_department_gone_is_archived(self):
        self.Sync.run(FakeClient())
        chart = copy.deepcopy(CHART)
        chart['children'][0]['children'] = []
        rows, profiles = make_data()
        for emp_id in (7000000012, 15):
            profiles[emp_id]['work']['depId'] = 2
        self.Sync.run(FakeClient(chart=chart, rows=rows, profiles=profiles))
        self.assertFalse(self.dept(TEAM_B).active)
        self.assertEqual(self.emp(7000000012).department_id, self.dept(2))

    def test_needs_key_and_admin(self):
        self.env['ir.config_parameter'].sudo().set_str('linkdot_hr_104.api_key', '')
        with self.assertRaises(UserError):
            self.Sync.run()
        hr_user = self.env['res.users'].create({
            'name': 'HR', 'login': 'hr_officer',
            'group_ids': [(6, 0, [self.env.ref('hr.group_hr_manager').id])]})
        with self.assertRaises(Exception):
            self.Sync.with_user(hr_user).run(FakeClient())

    def test_no_duplicate_contacts(self):
        """ 2026-12-14：每個建了帳號的員工都多一個聯絡人（員工的工作聯絡人＋帳號的聯絡人）。 """
        Partner = self.env['res.partner'].with_context(active_test=False)
        self.Sync.run(FakeClient())
        for emp_id in (10, 11, 7000000012, 15):
            employee = self.emp(emp_id)
            self.assertEqual(employee.user_id.partner_id, employee.work_contact_id)
            self.assertEqual(Partner.search_count([('name', '=', employee.name)]), 1, employee.name)
        self.assertEqual(self.emp(7000000012).work_email, 'bob@new.example')

    def test_linking_existing_user_drops_new_contact(self):
        user = self.env['res.users'].create({'name': 'Boss (old account)', 'login': 'boss@new.example'})
        kept = self.env['res.partner'].create({'name': 'Boss'})  # someone else's contact with the same name
        self.Sync.run(FakeClient())
        self.assertEqual(self.emp(10).user_id, user)
        self.assertEqual(self.emp(10).work_contact_id, user.partner_id)
        self.assertEqual(self.env['res.partner'].with_context(active_test=False).search([('name', '=', 'Boss')]), kept,
                         "the employee's own new contact is deleted, other contacts are left alone")
