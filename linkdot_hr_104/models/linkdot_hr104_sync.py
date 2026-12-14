"""Import the organisation chart and the employees of 104 HRM into Odoo.

104 is the source of truth for what it holds: departments (with their parents and managers),
employees' name, number, department, job, company email and phones, hire date and work
status, and each employee's manager. Nothing is ever deleted: employees who left and
departments that disappeared are archived. Sensitive personal data from the 104 profile
(national ID, birthday, addresses, family, salaries...) is deliberately not imported.
"""
import logging
from collections import defaultdict
from datetime import datetime

from odoo import SUPERUSER_ID, api, models
from odoo.exceptions import AccessError, UserError

from ..tools.hr104_api import Hr104ApiError, Hr104Client

_logger = logging.getLogger(__name__)

PARAM_API_KEY = 'linkdot_hr_104.api_key'
PARAM_EMAIL_DOMAIN = 'linkdot_hr_104.email_domain'
PARAM_CREATE_USERS = 'linkdot_hr_104.create_users'

LOCK_ID = 104010400          # pg advisory lock: one sync at a time
STATUS_LEFT = 3
STATUSES_WITH_USER = (1, 2)  # employed, unpaid leave


def _clean(value):
    return value.strip() if isinstance(value, str) else ''


def _parse_date(value):
    value = _clean(value)[:10].replace('-', '/')
    try:
        return datetime.strptime(value, '%Y/%m/%d').date()
    except ValueError:
        return False


def _flatten(chart):
    nodes, stack = [], [chart] if chart else []
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack.extend(node.get('children') or [])
    return nodes


def _write_changes(record, vals):
    """Write only the values that differ; return whether anything was written."""
    changes = {}
    for name, value in vals.items():
        current = record[name]
        if isinstance(current, models.BaseModel):
            current = current.id
        if current != value and (current or value):
            changes[name] = value
    if changes:
        record.write(changes)
    return bool(changes)


class LinkdotHr104Sync(models.AbstractModel):
    _name = 'linkdot.hr104.sync'
    _description = '104 HRM Sync'

    # ------------------------------------------------------------------ entry points

    @api.model
    def _get_client(self):
        api_key = self.env['ir.config_parameter'].sudo().get_str(PARAM_API_KEY)
        if not api_key:
            raise UserError(self.env._("Enter the 104 API key in Settings › Employees first."))
        try:
            return Hr104Client(api_key)
        except Hr104ApiError as e:
            raise UserError(str(e)) from None

    @api.model
    def test_connection(self, client=None):
        """Return the companies 104 knows, to check the key and the IP whitelist."""
        self._check_access()
        client = client or self._get_client()
        try:
            return client.companies()
        except Hr104ApiError as e:
            raise UserError(str(e)) from None

    @api.model
    def run(self, client=None):
        """Run one sync and return its ``linkdot.hr104.sync.log``."""
        self._check_access()
        self.env.cr.execute('SELECT pg_try_advisory_xact_lock(%s)', [LOCK_ID])
        if not self.env.cr.fetchone()[0]:
            raise UserError(self.env._("A 104 sync is already running."))
        Log = self.env['linkdot.hr104.sync.log'].sudo()
        client = client or self._get_client()
        # Read everything first: an API failure then leaves Odoo untouched and is logged.
        try:
            nodes = _flatten(client.org_chart())
            rows = client.employees()
            profiles = client.profiles([row['id'] for row in rows])
        except Hr104ApiError as e:
            _logger.warning("104 HRM sync failed: %s", e)
            return Log.create({'state': 'failed', 'message': str(e)})

        self = self.sudo().with_context(active_test=False)
        stats, warnings = defaultdict(int), []
        departments = self._sync_departments(nodes, rows, profiles, stats)
        employees, statuses, contacts, new_contacts = self._sync_employees(
            rows, profiles, departments, stats, warnings)
        self._sync_managers(nodes, departments, employees, statuses, profiles)
        if self.env['ir.config_parameter'].get_bool(PARAM_CREATE_USERS):
            self._sync_users(employees, statuses, new_contacts, stats, warnings)
            # Linking a user makes its partner the employee's work contact, which carries
            # the work email and phone: write them again on that contact.
            for emp_id, employee in employees.items():
                _write_changes(employee, contacts[emp_id])
        self._archive_missing_departments(departments, stats)

        log = Log.create({
            'state': 'warning' if warnings else 'done',
            'employees_fetched': len(rows),
            'message': '\n'.join(warnings),
            **stats,
        })
        _logger.info("104 HRM sync done: %s", dict(stats))
        return log

    def _check_access(self):
        if not self.env.is_system():
            raise AccessError(self.env._("Only administrators can run the 104 sync."))

    # ------------------------------------------------------------------ departments

    def _sync_departments(self, nodes, rows, profiles, stats):
        """Create or update one department per 104 department; return ``{104 id: department}``."""
        Department = self.env['hr.department']
        company = self.env.company
        existing = {d.linkdot_hr104_id: d for d in Department.search([
            ('linkdot_hr104_id', '!=', False), ('company_id', '=', company.id)])}

        wanted = {}
        for node in nodes:
            wanted[node['id']] = {
                'name': _clean(node.get('name')) or str(node['id']),
                'parent': node.get('parentId'),
                'enabled': node.get('enable', 1) != 0,
            }
        # Departments employees belong to but the active chart does not show
        for row in rows:
            work = (profiles.get(row['id']) or {}).get('work') or {}
            dep_id = work.get('depId')
            if dep_id and dep_id not in wanted:
                wanted[dep_id] = {'name': _clean(work.get('depName')) or str(dep_id),
                                  'parent': None, 'enabled': True}

        used = {((profiles.get(r['id']) or {}).get('work') or {}).get('depId')
                for r in rows if r.get('workStatus') != STATUS_LEFT}
        result = {}
        for dep_id, info in wanted.items():
            vals = {'name': info['name'], 'active': info['enabled'] or dep_id in used}
            department = existing.get(str(dep_id))
            if department:
                stats['departments_updated'] += _write_changes(department, vals)
            else:
                department = Department.create({**vals, 'linkdot_hr104_id': str(dep_id), 'company_id': company.id})
                stats['departments_created'] += 1
            result[dep_id] = department
        for dep_id, info in wanted.items():
            parent = result.get(info['parent'])
            if _write_changes(result[dep_id], {'parent_id': parent.id if parent else False}):
                stats['departments_updated'] += 1
        return result

    def _archive_missing_departments(self, departments, stats):
        seen = {d.id for d in departments.values()}
        gone = self.env['hr.department'].search([
            ('linkdot_hr104_id', '!=', False), ('company_id', '=', self.env.company.id),
            ('active', '=', True), ('id', 'not in', list(seen))])
        for department in gone:
            if not department.with_context(active_test=True).member_ids:
                department.active = False
                stats['departments_updated'] += 1

    # ------------------------------------------------------------------ employees

    def _company_email(self, email):
        email = _clean(email).lower()
        domain = _clean(self.env['ir.config_parameter'].get_str(PARAM_EMAIL_DOMAIN)).lstrip('@').lower()
        if domain and '@' in email:
            email = email.rpartition('@')[0] + '@' + domain
        return email

    def _employee_values(self, row, profile, departments):
        status = row.get('workStatus')
        vals = {
            'name': _clean((profile.get('basic') or {}).get('name')) or _clean(row.get('name')),
            'linkdot_hr104_id': str(row['id']),
            'linkdot_hr104_emp_no': _clean(row.get('empNo')),
            'linkdot_hr104_hire_date': _parse_date(row.get('hireDate')),
            'linkdot_hr104_work_status': str(status) if status in (0, 1, 2, 3) else False,
            'active': status != STATUS_LEFT,
        }
        if not profile:
            return vals
        basic = profile.get('basic') or {}
        contact = profile.get('contact') or {}
        work = profile.get('work') or {}
        phone, ext = _clean(contact.get('tel')), _clean(contact.get('ext'))
        department = departments.get(work.get('depId'))
        vals.update({
            'linkdot_hr104_english_name': _clean(basic.get('englishName')),
            'linkdot_hr104_hire_date': _parse_date(work.get('hireDate')) or vals['linkdot_hr104_hire_date'],
            'linkdot_hr104_company_name': _clean(work.get('comName')),
            'work_email': self._company_email(contact.get('email')),
            'work_phone': '%s #%s' % (phone, ext) if phone and ext else phone,
            'mobile_phone': _clean(contact.get('mobile')),
            'department_id': department.id if department else False,
            'job_title': _clean(work.get('jobName')),
        })
        return vals

    def _sync_employees(self, rows, profiles, departments, stats, warnings):
        """Return ``{104 id: employee}``, ``{104 id: work status}``, ``{104 id: work email/phone}`` and the
        work contacts Odoo created for new employees."""
        Employee = self.env['hr.employee']
        by_id = {e.linkdot_hr104_id: e for e in Employee.search([('linkdot_hr104_id', '!=', False)])}
        unlinked = Employee.search([('linkdot_hr104_id', '=', False)])
        by_number = {e.linkdot_hr104_emp_no: e for e in unlinked if e.linkdot_hr104_emp_no}
        by_email = defaultdict(lambda: Employee)
        for employee in unlinked:
            if employee.work_email:
                by_email[employee.work_email.lower()] |= employee

        employees, statuses, contacts = {}, {}, {}
        new_contacts = self.env['res.partner']
        for row in rows:
            profile = profiles.get(row['id']) or {}
            label = '%s %s' % (_clean(row.get('empNo')), _clean(row.get('name')))
            if not profile:
                warnings.append(self.env._("%s: 104 returned no profile; only the list data was updated.", label))
            vals = self._employee_values(row, profile, departments)
            employee = by_id.get(str(row['id'])) or by_number.pop(vals['linkdot_hr104_emp_no'], None)
            if not employee and vals.get('work_email'):
                matches = by_email.pop(vals['work_email'], Employee)
                # several unlinked employees with that email: leave them alone, create a new one
                employee = matches if len(matches) == 1 else None
            if employee:
                was_active = employee.active
                if _write_changes(employee, vals):  # also reactivates a rehired employee
                    stats['employees_updated'] += 1
                    stats['employees_archived'] += was_active and not employee.active
            else:
                employee = Employee.with_context(mail_create_nolog=True, mail_create_nosubscribe=True).create(vals)
                new_contacts |= employee.work_contact_id
                stats['employees_created'] += 1
            employees[row['id']] = employee
            statuses[row['id']] = row.get('workStatus')
            contacts[row['id']] = {k: vals[k] for k in ('work_email', 'work_phone') if k in vals}
        return employees, statuses, contacts, new_contacts

    # ------------------------------------------------------------------ managers

    def _sync_managers(self, nodes, departments, employees, statuses, profiles):
        def active_employee(emp_id):
            employee = employees.get(emp_id)
            return employee if employee and statuses.get(emp_id) != STATUS_LEFT else None

        chart = {node['id']: node for node in nodes}
        for dep_id, node in chart.items():
            manager = active_employee(node.get('empId'))
            _write_changes(departments[dep_id], {'manager_id': manager.id if manager else False})

        for emp_id, employee in employees.items():
            if statuses[emp_id] == STATUS_LEFT:
                continue
            work = (profiles.get(emp_id) or {}).get('work') or {}
            node, seen, manager = chart.get(work.get('depId')), set(), None
            # The department's manager; for the manager themselves, the next one up
            while node and node['id'] not in seen and not manager:
                seen.add(node['id'])
                candidate = active_employee(node.get('empId'))
                if candidate and candidate != employee:
                    manager = candidate
                node = chart.get(node.get('parentId'))
            _write_changes(employee, {'parent_id': manager.id if manager else False})

    # ------------------------------------------------------------------ users

    def _sync_users(self, employees, statuses, new_contacts, stats, warnings):
        """ new_contacts: work contacts Odoo made for the employees created in this run. A new user reuses
        its employee's contact; when an existing user is linked instead, that contact is left unused and deleted
        (otherwise each such employee leaves a duplicate contact behind). """
        Users = self.env['res.users'].with_context(no_reset_password=True, mail_create_nosubscribe=True)
        protected = {SUPERUSER_ID, self.env.uid, self.env.ref('base.user_admin').id}
        for emp_id, employee in employees.items():
            status = statuses[emp_id]
            user = employee.user_id
            label = employee.name
            if status == STATUS_LEFT:
                if user.active and not user.share and user.id not in protected:
                    user.write({'active': False, 'linkdot_hr104_archived': True})
                    stats['users_archived'] += 1
                continue
            if status not in STATUSES_WITH_USER:
                continue
            if user:
                if not user.active and user.linkdot_hr104_archived:
                    user.write({'active': True, 'linkdot_hr104_archived': False})
                    stats['users_reactivated'] += 1
                continue
            email = employee.work_email
            if not email:
                warnings.append(self.env._("%s: no company email in 104, so no user was created.", label))
                continue
            existing = Users.search([('login', '=ilike', email)])
            if len(existing) > 1 or existing.share:
                warnings.append(self.env._("%(name)s: user %(login)s is not a single internal user; not linked.",
                                           name=label, login=email))
                continue
            if existing:
                if existing.employee_ids.filtered(lambda e: e.company_id == employee.company_id):
                    warnings.append(self.env._("%(name)s: user %(login)s already belongs to another employee; "
                                               "not linked.", name=label, login=email))
                    continue
                if not existing.active:
                    if not existing.linkdot_hr104_archived:
                        warnings.append(self.env._("%(name)s: user %(login)s was archived by hand; "
                                                   "not reactivated.", name=label, login=email))
                        continue
                    existing.write({'active': True, 'linkdot_hr104_archived': False})
                    stats['users_reactivated'] += 1
                own_contact = employee.work_contact_id
                employee.user_id = existing
                stats['users_linked'] += 1
                if own_contact & new_contacts and own_contact != employee.work_contact_id:
                    self._drop_unused_contact(own_contact)
            else:
                company = employee.company_id
                contact = employee.work_contact_id
                vals = {
                    'name': employee.name,
                    'login': email,
                    'email': email,
                    'company_id': company.id,
                    'company_ids': [(6, 0, company.ids)],
                }
                if contact and not contact.user_ids:
                    vals['partner_id'] = contact.id
                employee.user_id = Users.create(vals)
                stats['users_created'] += 1

    def _drop_unused_contact(self, partner):
        """ Delete a work contact this sync just created when nothing uses it any more. """
        if (partner.user_ids or partner.child_ids
                or self.env['hr.employee'].search_count([('work_contact_id', '=', partner.id)])):
            return
        partner.unlink()
