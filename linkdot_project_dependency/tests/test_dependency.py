from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from odoo.addons.linkdot_project_schedule.tests.common import ScheduleCase

from ..services import dependency_rules as rules


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyRules(ScheduleCase):
    """Rules on the Monday-Friday test calendar (2027-03-01 is a Monday)."""

    def setUp(self):
        super().setUp()
        self.cal = self.project._get_working_calendar()

    def es(self, link_type, lag, pred, duration=1):
        return rules.earliest_start(self.cal, link_type, lag, self.d(pred[0]), self.d(pred[1]), duration)

    def test_shift(self):
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-05'), 1), self.d('2027-03-08'))
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-08'), -1), self.d('2027-03-05'))
        self.assertEqual(rules.shift_working_days(self.cal, self.d('2027-03-06'), 0), self.d('2027-03-08'))

    def test_finish_to_start(self):
        pred = ('2027-03-01', '2027-03-03')  # Mon-Wed
        self.assertEqual(self.es(rules.FS, 0, pred), self.d('2027-03-04'))
        self.assertEqual(self.es(rules.FS, 2, pred), self.d('2027-03-08'))
        self.assertEqual(self.es(rules.FS, -1, pred), self.d('2027-03-03'))  # lead: overlap one day
        # a Friday finish: the successor starts on Monday
        self.assertEqual(self.es(rules.FS, 0, ('2027-03-01', '2027-03-05')), self.d('2027-03-08'))

    def test_start_to_start(self):
        pred = ('2027-03-01', '2027-03-03')
        self.assertEqual(self.es(rules.SS, 0, pred), self.d('2027-03-01'))
        self.assertEqual(self.es(rules.SS, 3, pred), self.d('2027-03-04'))

    def test_finish_to_finish(self):
        # predecessor finishes Wed 03-10, successor of 2 days finishes at the earliest that day
        self.assertEqual(self.es(rules.FF, 0, ('2027-03-04', '2027-03-10'), duration=2), self.d('2027-03-09'))
        self.assertEqual(self.es(rules.FF, 2, ('2027-03-04', '2027-03-10'), duration=2), self.d('2027-03-11'))

    def test_start_to_finish(self):
        # predecessor starts Monday 03-08: the successor finishes at the earliest on Friday 03-05
        self.assertEqual(self.es(rules.SF, 0, ('2027-03-08', '2027-03-09'), duration=1), self.d('2027-03-05'))
        self.assertEqual(self.es(rules.SF, 0, ('2027-03-08', '2027-03-09'), duration=3), self.d('2027-03-03'))

    def test_unscheduled_respects(self):
        self.assertTrue(rules.is_respected(self.cal, rules.FS, 0, None, None, self.d('2027-03-01'), 1))
        self.assertTrue(rules.is_respected(self.cal, rules.FS, 0, self.d('2027-03-01'), self.d('2027-03-03'), None, 0))


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyPush(ScheduleCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def link(self, pred, succ, link_type='fs', lag=0):
        return self.env['project.task'].linkdot_dependency_create(self.tasks[pred].id, self.tasks[succ].id, link_type, lag)

    def dates(self, code):
        task = self.tasks[code]
        task.invalidate_recordset()
        return task.schedule_start, task.schedule_finish, task.schedule_duration

    def test_links_between_unscheduled_tasks_do_not_push(self):
        """Odoo copying a project restores the links one task at a time on copies
        without dates: no push is computed (it used to make large copies quadratic)."""
        from unittest.mock import patch
        Task = type(self.env["project.task"])
        undated = self.env["project.task"].create([{"name": "U%d" % i, "project_id": self.project.id} for i in range(3)])
        with patch.object(Task, "_dependency_push", autospec=True) as push:
            undated[1].depend_on_ids = [(4, undated[0].id)]
            undated[2].dependent_ids = [(4, undated[1].id)]
            self.project.copy()
        push.assert_not_called()
        # a scheduled task still pushes its successors
        with patch.object(Task, "_dependency_push", autospec=True) as push:
            self.tasks["1.3"].depend_on_ids = [(4, self.tasks["1.2"].id)]
        push.assert_called()

    def test_link_respected_moves_nothing(self):
        self.assertEqual(self.link('1.2', '1.3'), [])
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-11'), self.d('2027-03-12'), 2))
        self.assertIn(self.tasks['1.2'], self.tasks['1.3'].depend_on_ids)  # native relation

    def test_move_predecessor_pushes_successor(self):
        self.link('1.2', '1.3')
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})  # 5 days -> Fri 03-12
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-15'), self.d('2027-03-16'), 2))

    def test_chain_is_pushed(self):
        self.link('1.1', '1.2')
        self.link('1.2', '1.3')
        self.tasks['1.1'].write({'schedule_duration': 5})  # finishes Fri 03-05
        self.assertEqual(self.dates('1.2'), (self.d('2027-03-08'), self.d('2027-03-12'), 5))
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-15'), self.d('2027-03-16'), 2))

    def test_never_pulled_earlier(self):
        self.link('1.2', '1.3')
        self.tasks['1.2'].write({'schedule_start': '2027-03-01'})
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-11'), self.d('2027-03-12'), 2))

    def test_successor_moved_by_user_is_not_corrected(self):
        self.link('1.2', '1.3')
        self.tasks['1.3'].write({'schedule_start': '2027-03-01'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-01'))
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        [link] = data['links']
        self.assertTrue(link['violated'])

    def test_start_to_start_with_lag_and_update(self):
        moved = self.link('2.1', '2.2', 'ss', 3)  # 2.1 starts Mon 03-15 -> 2.2 at the earliest Thu 03-18
        self.assertEqual(moved, [self.tasks['2.2'].id])
        self.assertEqual(self.dates('2.2'), (self.d('2027-03-18'), self.d('2027-03-29'), 8))
        details = self.env['linkdot.task.dependency'].search([('task_id', '=', self.tasks['2.2'].id)])
        self.assertEqual((details.link_type, details.lag), ('ss', 3))
        self.env['project.task'].linkdot_dependency_update(self.tasks['2.1'].id, self.tasks['2.2'].id, 'ss', 5)
        self.assertEqual(self.dates('2.2')[0], self.d('2027-03-22'))
        # back to FS without lag: the details row is not needed any more
        self.env['project.task'].linkdot_dependency_update(self.tasks['2.1'].id, self.tasks['2.2'].id, 'fs', 0)
        self.assertFalse(details.exists())

    def test_delete_and_native_removal_clean_details(self):
        self.link('2.1', '2.2', 'ss', 1)
        Details = self.env['linkdot.task.dependency']
        self.env['project.task'].linkdot_dependency_delete(self.tasks['2.1'].id, self.tasks['2.2'].id)
        self.assertFalse(Details.search([('task_id', '=', self.tasks['2.2'].id)]))
        self.assertNotIn(self.tasks['2.1'], self.tasks['2.2'].depend_on_ids)
        # removed from the native form
        self.link('2.1', '2.2', 'ss', 1)
        self.tasks['2.2'].write({'depend_on_ids': [(3, self.tasks['2.1'].id)]})
        self.assertFalse(Details.search([('task_id', '=', self.tasks['2.2'].id)]))

    def test_native_link_is_finish_to_start(self):
        self.tasks['1.3'].write({'depend_on_ids': [(4, self.tasks['2.1'].id)]})  # 2.1 finishes Fri 03-19
        self.assertEqual(self.dates('1.3'), (self.d('2027-03-22'), self.d('2027-03-23'), 2))

    def test_summary_predecessor(self):
        self.link('1', '2.1')  # summary 1 finishes Fri 03-12, 2.1 starts Mon 03-15: respected
        self.assertEqual(self.dates('2.1')[0], self.d('2027-03-15'))
        self.tasks['1.3'].write({'schedule_start': '2027-03-15'})  # summary 1 now finishes Tue 03-16
        self.assertEqual(self.dates('2.1'), (self.d('2027-03-17'), self.d('2027-03-23'), 5))

    def test_summary_successor_and_closed_task_are_not_moved(self):
        self.link('1.3', '2.3')  # summary successor
        self.tasks['2.1'].write({'state': '1_done'})
        self.link('1.3', '2.1')
        self.tasks['1.3'].write({'schedule_start': '2027-04-26'})
        self.assertEqual(self.dates('2.3.1')[0], self.d('2027-03-22'))
        self.assertEqual(self.dates('2.1')[0], self.d('2027-03-15'))
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        self.assertTrue(all(link['violated'] for link in data['links']))

    def test_unscheduled_successor_stays_unscheduled(self):
        task = self.env['project.task'].create({'name': 'Later', 'project_id': self.project.id})
        task.write({'depend_on_ids': [(4, self.tasks['1.3'].id)]})
        self.tasks['1.3'].write({'schedule_start': '2027-04-26'})
        self.assertFalse(task.schedule_start)

    def test_create_with_predecessor(self):
        task = self.env['project.task'].create({
            'name': 'After approval', 'project_id': self.project.id,
            'schedule_start': '2027-03-01', 'schedule_duration': 2,
            'depend_on_ids': [(4, self.tasks['1.3'].id)],
        })
        self.assertEqual((task.schedule_start, task.schedule_finish), (self.d('2027-03-15'), self.d('2027-03-16')))

    def test_project_without_dependencies(self):
        self.project.allow_task_dependencies = False
        with self.assertRaises(UserError):
            self.link('1.2', '1.3')
        self.tasks['1.3'].write({'depend_on_ids': [(4, self.tasks['1.2'].id)]})
        self.tasks['1.2'].write({'schedule_start': '2027-03-08'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-11'))  # not scheduled by the Gantt

    def test_invalid_links(self):
        with self.assertRaises(UserError):
            self.link('1.2', '1.2')
        self.link('1.1', '1.2')
        with self.assertRaises(UserError):
            self.link('1.1', '1.2')
        with self.assertRaises(UserError):
            self.link('1.2', '1.1')
        self.link('1.2', '1.3')
        with self.assertRaises(ValidationError):
            self.link('1.3', '1.1')  # native cycle check
        with self.assertRaises(UserError):
            self.link('2.1', '2.2', 'xx')
        with self.assertRaises(UserError):
            self.link('2.1', '2.2', 'fs', 1.5)

    def test_successor_not_writable_rolls_back(self):
        other = self.env['project.project'].create({
            'name': 'Restricted', 'allow_gantt': True, 'allow_task_dependencies': True,
            'privacy_visibility': 'followers', 'schedule_calendar_id': self.calendar.id,
        })
        hidden = self.env['project.task'].create({
            'name': 'Hidden', 'project_id': other.id, 'schedule_start': '2027-03-15', 'schedule_duration': 1,
        })
        self.env['project.task'].linkdot_dependency_create(self.tasks['1.3'].id, hidden.id, 'fs', 0)
        user = new_test_user(self.env, 'dep_user', groups='project.group_project_user')
        self.project.privacy_visibility = 'employees'
        with self.assertRaises(UserError):
            self.tasks['1.3'].with_user(user).write({'schedule_start': '2027-03-18'})
        self.assertEqual(self.dates('1.3')[0], self.d('2027-03-11'))
        self.assertEqual(hidden.schedule_start, self.d('2027-03-15'))

    def test_load_links(self):
        self.link('2.1', '2.2', 'ss', 3)
        self.link('1.3', '2.1')
        data = self.env['project.task'].linkdot_gantt_load([('project_id', '=', self.project.id)])
        self.assertTrue(data['groups'][0]['project']['allow_dependencies'])
        by_key = {link['key']: link for link in data['links']}
        link = by_key[f"{self.tasks['2.1'].id}-{self.tasks['2.2'].id}"]
        self.assertEqual((link['type'], link['lag'], link['violated'], link['can_write']), ('ss', 3, False, True))
        # filtered out tasks: their links are not sent
        data = self.env['project.task'].linkdot_gantt_load([('id', '=', self.tasks['2.2'].id)])
        self.assertEqual([l['key'] for l in data['links']], [f"{self.tasks['2.1'].id}-{self.tasks['2.2'].id}"] if
                         self.tasks['2.1'].id in {r['id'] for r in data['groups'][0]['rows']} else [])

    def test_read_only_user_cannot_link(self):
        reader = new_test_user(self.env, 'dep_reader', groups='base.group_user')
        with self.assertRaises(Exception):
            self.env['project.task'].with_user(reader).linkdot_dependency_create(
                self.tasks['1.2'].id, self.tasks['1.3'].id, 'fs', 0)
        self.assertFalse(self.tasks['1.3'].depend_on_ids)


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestDependencyRpc(ScheduleCase):
    """Through the RPC dispatcher, as the web client calls them (model methods, no ids)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def test_rpc_entry_points(self):
        from odoo.service.model import call_kw
        Task = self.env['project.task']
        pred, succ = self.tasks['1.2'].id, self.tasks['1.3'].id
        self.assertEqual(call_kw(Task, 'linkdot_dependency_create', [pred, succ, 'ss', 1], {}), [])
        self.assertEqual(call_kw(Task, 'linkdot_dependency_update', [pred, succ, 'fs', 0], {}), [])
        data = call_kw(Task, 'linkdot_gantt_load', [[('project_id', '=', self.project.id)]], {})
        self.assertEqual(len(data['links']), 1)
        self.assertTrue(call_kw(Task, 'linkdot_dependency_delete', [pred, succ], {}))
        self.assertFalse(self.tasks['1.3'].depend_on_ids)


@tagged('post_install', '-at_install', 'linkdot_project_dependency')
class TestCriticalPath(ScheduleCase):
    """Critical path of the reference project.  Without links, the project
    finishes on Friday 2027-06-04 with 4.3 (結案報告)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.project.allow_task_dependencies = True

    def link(self, pred, succ, link_type='fs', lag=0):
        self.env['project.task'].linkdot_dependency_create(self.tasks[pred].id, self.tasks[succ].id, link_type, lag)

    def analyse(self):
        self.env.invalidate_all()
        tasks, links = self.env['project.task']._critical_path(self.project)
        code_of = {task.id: code for code, task in self.tasks.items()}
        return ({code_of[tid]: value for tid, value in tasks.items()},
                {(code_of[p], code_of[s]): value for (p, s), value in links.items()})

    def test_rules_offset(self):
        cal = self.project._get_working_calendar()
        self.assertEqual(rules.working_day_offset(cal, self.d('2027-03-05'), self.d('2027-03-08')), 1)
        self.assertEqual(rules.working_day_offset(cal, self.d('2027-03-08'), self.d('2027-03-05')), -1)
        self.assertEqual(rules.working_day_offset(cal, self.d('2027-03-08'), self.d('2027-03-08')), 0)

    def test_without_links(self):
        tasks, links = self.analyse()
        self.assertEqual(tasks['4.3'], (0, True))
        self.assertEqual(tasks['4.2'], (5, False))   # finishes Fri 05-28, one week before the end
        self.assertEqual(tasks['4.1'], (10, False))
        self.assertTrue(tasks['4'][1])                # summary of a critical task
        self.assertFalse(tasks['1'][1])
        self.assertEqual(links, {})

    def test_finish_to_start_chain(self):
        self.link('4.1', '4.3')
        self.link('4.2', '4.3')
        tasks, links = self.analyse()
        self.assertEqual(tasks['4.2'], (0, True))
        self.assertEqual(tasks['4.1'], (5, False))
        self.assertTrue(links[('4.2', '4.3')])
        self.assertFalse(links[('4.1', '4.3')])

    def test_chain_float_is_shared(self):
        for pred, succ in (('1.1', '1.2'), ('1.2', '1.3'), ('1.3', '2.1'), ('2.1', '4.3')):
            self.link(pred, succ)
        tasks, links = self.analyse()
        # 2.1 finishes 03-19, 4.3 starts 05-31: 10 weeks of float along the whole chain
        for code in ('1.1', '1.2', '1.3', '2.1'):
            self.assertEqual(tasks[code], (50, False), code)
        self.assertFalse(any(links.values()))

    def test_lead(self):
        self.link('4.2', '4.3', 'fs', -2)
        tasks, _links = self.analyse()
        self.assertEqual(tasks['4.2'][0], 2)

    def test_start_to_start(self):
        self.link('3.1', '3.2', 'ss', 0)
        tasks, _links = self.analyse()
        self.assertEqual(tasks['3.2'][0], 20)  # finishes 05-07
        self.assertEqual(tasks['3.1'][0], 20)  # can start as late as 3.2

    def test_summary_predecessor(self):
        # 2 (宣傳製作) finishes 04-15 with 2.3.3; 3.3 on 04-20 waits for it
        self.link('2', '3.3')
        self.link('3.3', '4.3')
        tasks, links = self.analyse()
        self.assertEqual(tasks['3.3'][0], 28)
        self.assertEqual(tasks['2.3.3'][0], 30)   # 2 days of gap before 3.3
        self.assertEqual(tasks['2.2'][0], 44)     # finishes 03-26, 14 days before its parent
        self.assertEqual(tasks['2'][0], 30)
        self.assertIn(('2', '3.3'), links)

    def test_negative_float(self):
        self.link('4.2', '4.3')
        # moving the successor earlier breaks the link (it is not pulled back)
        self.tasks['4.3'].write({'schedule_start': '2027-05-24'})
        tasks, links = self.analyse()
        self.assertEqual(tasks['4.3'], (0, True))
        self.assertEqual(tasks['4.2'], (-5, True))
        self.assertTrue(links[('4.2', '4.3')])

    def test_done_and_cancelled(self):
        self.link('4.2', '4.3')
        self.tasks['4.3'].state = '1_done'
        tasks, links = self.analyse()
        self.assertEqual(tasks['4.3'], (0, False))  # done: never critical
        self.assertTrue(tasks['4.2'][1])
        self.assertFalse(links[('4.2', '4.3')])
        self.tasks['4.3'].state = '1_canceled'
        tasks, _links = self.analyse()
        self.assertNotIn('4.3', tasks)
        self.assertEqual(tasks['4.2'], (0, True))  # now the last task of the project

    def test_project_without_dependencies(self):
        self.project.allow_task_dependencies = False
        self.assertEqual(self.env['project.task']._critical_path(self.project), ({}, {}))

    def test_gantt_load_filtered(self):
        self.link('4.2', '4.3')
        user = new_test_user(self.env, 'cp_reader', groups='project.group_project_user')
        Task = self.env['project.task'].with_user(user)
        data = Task.linkdot_gantt_load([('project_id', '=', self.project.id), ('name', '=', '財務核銷')])
        rows = {row['id']: row for group in data['groups'] for row in group['rows']}
        row = rows[self.tasks['4.2'].id]
        # computed on the whole project, not only on the filtered rows
        self.assertEqual((row['total_float'], row['critical']), (0, True))
        data = Task.linkdot_gantt_load([('project_id', '=', self.project.id)])
        link = next(l for l in data['links'] if l['pred'] == self.tasks['4.2'].id)
        self.assertTrue(link['critical'])
        rows = {row['id']: row for group in data['groups'] for row in group['rows']}
        self.assertEqual(rows[self.tasks['1.1'].id]['critical'], False)

    def test_performance_1000_tasks(self):
        import logging
        import time
        project = self.env['project.project'].create({
            'name': 'Load test', 'allow_gantt': True, 'allow_task_dependencies': True,
            'schedule_calendar_id': self.calendar.id,
        })
        Task = self.env['project.task'].with_context(linkdot_dependency_no_push=True)
        parents = Task.create([{"name": f"Phase {i}", "project_id": project.id} for i in range(100)])
        index = rules.WorkingDayIndex(project._get_working_calendar())
        # 10 streams of 10 phases; each phase is a chain of 9 tasks of 2-4 days, scheduled in sequence
        vals = []
        for i, parent in enumerate(parents):
            if i % 10 == 0:
                cursor = date(2027, 3, 1)
            for j in range(9):
                duration = 2 + j % 3
                vals.append({"name": f"T{i}.{j}", "project_id": project.id, "parent_id": parent.id,
                             "schedule_start": cursor, "schedule_duration": duration})
                cursor = index.shift(index.add_working_days(cursor, duration), 1)
        children = Task.create(vals)
        rows = []
        for i in range(100):
            chain = children[i * 9:(i + 1) * 9]
            rows += [(chain[k + 1].id, chain[k].id) for k in range(8)]
            if i % 10:
                rows.append((children[i * 9].id, children[i * 9 - 1].id))
        self.env.flush_all()
        self.env.cr.executemany('INSERT INTO task_dependencies_rel (task_id, depends_on_id) VALUES (%s, %s)', rows)
        self.env.invalidate_all()
        started = time.time()
        self.env["project.task"].linkdot_gantt_load([("project_id", "=", project.id)])
        load_time = time.time() - started
        self.env.invalidate_all()
        started = time.time()
        tasks, links = self.env["project.task"]._critical_path(project)
        elapsed = time.time() - started
        logging.getLogger(__name__).info("Gantt load with critical path: %.2fs", load_time)
        logging.getLogger(__name__).info('critical path of %s tasks / %s links: %.2fs', len(tasks), len(links), elapsed)
        self.assertEqual(len(tasks), 1000)
        self.assertEqual(len(links), len(rows))
        self.assertTrue(tasks[children[-1].id][1])  # the end of the last chain is critical
        self.assertLess(elapsed, 3)

    def test_working_day_index_matches_calendar(self):
        cal = self.project._get_working_calendar()
        index = rules.WorkingDayIndex(cal)
        base = self.d('2027-03-06')  # a Saturday
        for delta in range(-30, 30, 3):
            day = base + rules.timedelta(days=delta)
            self.assertEqual(index.next_working_day(day), cal.next_working_day(day))
            self.assertEqual(index.previous_working_day(day), cal.previous_working_day(day))
            for offset in (-700, -3, -1, 0, 1, 4, 900):
                walked = cal.next_working_day(day)
                for _i in range(abs(offset)):
                    walked = (cal.next_working_day(walked + rules.ONE_DAY) if offset > 0
                              else cal.previous_working_day(walked - rules.ONE_DAY))
                self.assertEqual(index.shift(day, offset), walked, (day, offset))
            for duration in (1, 2, 7):
                self.assertEqual(index.add_working_days(day, duration), cal.add_working_days(day, duration))
                self.assertEqual(index.subtract_working_days(day, duration), cal.subtract_working_days(day, duration))
            self.assertEqual(index.count_working_days(day, base + rules.timedelta(days=40)),
                             cal.count_working_days(day, base + rules.timedelta(days=40)))
