import logging

from odoo import _
from odoo.tools import split_every

from odoo.addons.sms.tools.sms_api import SmsApiBase

from .flydove_api import MAX_DESTINATIONS, FlydoveApiError, FlydoveSmsApi, digits_only, to_e164

_logger = logging.getLogger(__name__)


def flydove_enabled(env):
    """True when Settings > SMS Provider is Flydove (one choice for the whole database)."""
    return env['ir.config_parameter'].sudo().get_str('sms_flydove.provider') == 'flydove'


class SmsApiFlydove(SmsApiBase):
    """Odoo 20 SMS provider plug-in (same contract as sms_twilio's SmsApiTwilio).

    sms.sms._send_with_api turns the returned states into SMS / notification /
    marketing trace states; the delivery reports come later from the cron of
    sms.flydove.message, since Flydove has no delivery webhook.
    """
    PROVIDER_TO_SMS_FAILURE_TYPE = SmsApiBase.PROVIDER_TO_SMS_FAILURE_TYPE | {
        'unregistered': 'sms_acc',  # token missing or rejected
    }

    def __init__(self, env, account=None):
        super().__init__(env, account)
        get_str = env['ir.config_parameter'].sudo().get_str
        # a missing token fails the SMS (sms_acc) rather than silently falling back to IAP
        self.client = FlydoveSmsApi(get_str('sms_flydove.token'), endpoint=get_str('sms_flydove.endpoint'))

    def _get_sms_api_error_messages(self):
        return super()._get_sms_api_error_messages() | {
            'unregistered': _("The Flydove API token is missing or was rejected (Settings > SMS Provider)."),
            'wrong_number_format': _("The number you're trying to reach is not correctly formatted."),
            'server_error': _("Flydove could not be reached or returned an error."),
        }

    def _send_sms_batch(self, messages, delivery_reports_url=False):
        """Send through Flydove; return [{'uuid', 'state'[, 'failure_reason']}] like the IAP API."""
        results, sent_vals = [], []
        for message in messages:
            body = message.get('content') or ''
            valid = []
            for number_info in message.get('numbers') or []:
                e164 = to_e164(number_info['number'])
                if e164:
                    valid.append((number_info['uuid'], e164))
                else:
                    results.append({'uuid': number_info['uuid'], 'state': 'wrong_number_format'})
            for chunk in split_every(MAX_DESTINATIONS, valid, list):
                try:
                    batch_id = self.client.send(body, [e164 for _uuid, e164 in chunk])
                except FlydoveApiError as e:
                    _logger.info('Flydove: batch of %s SMS failed: %s', len(chunk), e)
                    results += [{'uuid': uuid, 'state': e.state, 'failure_reason': str(e)} for uuid, _e164 in chunk]
                    continue
                _logger.info('Flydove: sent %s SMS as batch %s', len(chunk), batch_id)
                results += [{'uuid': uuid, 'state': 'success'} for uuid, _e164 in chunk]
                sent_vals += [{
                    'batch_id': batch_id,
                    'sms_uuid': uuid,
                    'number': digits_only(e164),
                } for uuid, e164 in chunk]
        if sent_vals:
            self.env['sms.flydove.message'].sudo().create(sent_vals)
        return results
