from lxml import etree

from odoo import fields, models

GANTT_VALID_ATTRIBUTES = {
    '__validate__',     # ir.ui.view implementation detail
    'class',
    'js_class',
    'string',
    'create',
    'edit',
    'delete',
    'default_scale',
}


class IrUiView(models.Model):
    _inherit = 'ir.ui.view'

    type = fields.Selection(selection_add=[('linkdot_gantt', 'Gantt (Linkdot)')])

    def _validate_tag_linkdot_gantt(self, node, name_manager, node_info):
        if not node_info['validate']:
            return
        for child in node.iterchildren(tag=etree.Element):
            self._raise_view_error(self.env._('A Gantt view cannot have child elements, got <%s>.', child.tag), child)
        remaining = set(node.attrib) - GANTT_VALID_ATTRIBUTES
        if remaining:
            self._raise_view_error(self.env._(
                'Invalid attributes (%(invalid)s) in Gantt view. Attributes must be in (%(valid)s).',
                invalid=', '.join(sorted(remaining)), valid=', '.join(sorted(GANTT_VALID_ATTRIBUTES)),
            ), node)
        scale = node.get('default_scale')
        if scale and scale not in ('day', 'week', 'month', 'quarter', 'year'):
            self._raise_view_error(self.env._('Invalid default_scale "%s" in Gantt view.', scale), node)

    def _get_view_info(self):
        return {'linkdot_gantt': {'icon': 'view_timeline'}} | super()._get_view_info()
