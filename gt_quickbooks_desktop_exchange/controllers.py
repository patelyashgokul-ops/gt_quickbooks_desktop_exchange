from odoo import http
from odoo.http import request
from odoo.tools import config
from odoo.exceptions import AccessError, ValidationError, LockError
from lxml.etree import XMLSyntaxError

from . import codec


class Connector(http.Controller):
    @http.route(codec.PATH, type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False, max_content_length=codec.LIMIT)
    def callback(self, **params):
        req = request.httprequest
        mime = req.mimetype if req.mimetype in codec.SOAP else 'text/xml'
        soap = codec.SOAP[mime]
        headers = [('Content-Type', mime+'; charset=utf-8'), ('Cache-Control', 'no-store')]
        service = request.env['gt.qbd.connection'].sudo().with_context({})
        try:
            with request.env.cr.savepoint():
                codec.check(req.content_length and req.content_length <= codec.LIMIT)
                # Drain bounded POST data before rejecting routing arguments. Windows
                # can otherwise reset the socket while delivering the SOAP fault.
                payload = req.get_data(cache=True)
                codec.check(req.mimetype in codec.SOAP and not req.query_string and 'session_id' not in req.cookies)
                codec.check(list(config['db_name'] or []) == [request.env.cr.dbname])
                codec.check(service._connector_origin() == req.host_url.rstrip('/'))
                action = req.headers.get('SOAPAction', '').strip('"')
                alt = req.mimetype_params.get('action')
                codec.check(not alt or not action or alt == action)
                name, args = codec.decode(payload, soap, action or alt)
                result = service._callback(name, args, req.remote_addr or 'unknown')
                data = codec.encode(soap, name, result)
        except (ValueError, XMLSyntaxError, ValidationError, LockError):
            return request.make_response(codec.encode(soap), headers, status=500)
        return request.make_response(data, headers)

    @http.route(codec.PATH+'/support', type='http', auth='public', methods=['GET'], save_session=False)
    def support(self, **params):
        return request.make_response(
            'Golok Technology QuickBooks Desktop Exchange. Support: patelyash.gokul@gmail.com. '
            'Do not send passwords, tickets or company files.',
            [('Content-Type','text/plain; charset=utf-8')])

    @http.route(codec.PATH+'/<int:connection>/configuration.qwc', type='http',
                auth='user', methods=['GET'])
    def download(self, connection, **params):
        # Do not distinguish a different company's configuration from a missing one.
        if not 0 < connection <= 2147483647:
            raise request.not_found()
        try:
            record = request.env['gt.qbd.connection'].browse(connection).exists()
            if not record:
                raise request.not_found()
            configuration = record._configuration()
        except AccessError:
            raise request.not_found() from None
        return request.make_response(configuration, [
            ('Content-Type', 'application/xml; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="QuickBooks-Exchange-%d.qwc"' % connection),
            ('Cache-Control', 'private, no-store')])
