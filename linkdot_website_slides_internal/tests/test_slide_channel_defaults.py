from odoo.tests import HttpCase, Form, new_test_user, tagged


@tagged('post_install', '-at_install')
class TestSlideChannelDefaults(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = new_test_user(cls.env, login='slides_employee', groups='base.group_user')
        cls.portal = new_test_user(cls.env, login='slides_portal', groups='base.group_portal')

    def test_new_course_defaults(self):
        channel = self.env['slide.channel'].create({'name': 'Employees Only', 'is_published': True})
        self.assertEqual(channel.visibility, 'members')
        self.assertEqual(channel.enroll, 'invite')
        self.assertEqual(channel.enroll_group_ids, self.env.ref('base.group_user'))
        self.assertIn(self.employee.partner_id, channel.partner_ids)
        self.assertNotIn(self.portal.partner_id, channel.partner_ids)

        # 之後新建的員工也自動加入
        late = new_test_user(self.env, login='slides_late_employee', groups='base.group_user')
        self.assertIn(late.partner_id, channel.partner_ids)

        url = f'/slides/{channel.id}'
        self.assertEqual(self.url_open(url, allow_redirects=False).status_code, 303)
        self.authenticate('slides_portal', 'slides_portal')
        self.assertEqual(self.url_open(url, allow_redirects=False).status_code, 303)
        self.authenticate('slides_employee', 'slides_employee')
        self.assertEqual(self.url_open(url, allow_redirects=False).status_code, 200)

    def test_form_defaults(self):
        with Form(self.env['slide.channel']) as form:
            form.name = 'From the form'
            self.assertEqual(form.visibility, 'members')
            self.assertEqual(form.enroll, 'invite')

    def test_public_course_still_possible(self):
        channel = self.env['slide.channel'].create({'name': 'Public', 'visibility': 'public', 'enroll': 'public'})
        self.assertEqual(channel.visibility, 'public')
