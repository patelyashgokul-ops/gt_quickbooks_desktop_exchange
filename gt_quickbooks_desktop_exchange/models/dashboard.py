"""Read-only, record-rule filtered dashboard. Cards carry their exact search domain."""
from odoo import api, fields, models

from .foundation import require
from .issues import DIFFERENCES


class Observation(models.Model):
    _inherit = 'gt.qbd.reconciliation.line'

    current_job_ids = fields.One2many('gt.qbd.job','last_result_id')


class Connection(models.Model):
    _inherit = 'gt.qbd.connection'

    @api.model
    def dashboard(self, company_id=None, connection_id=None, start=None, end=None):
        self._authorize('viewer')
        company = self.env.company if not company_id else self.env['res.company'].browse(int(company_id))
        require(company in self.env.companies, 'Select an active company.')
        connections = self.search([('company_id','=',company.id)],order='name,id')
        selected = self.browse(int(connection_id)) if connection_id else connections[:1]
        require(not selected or selected in connections, 'Select an authorized connection.')
        start, end = fields.Date.to_date(start), fields.Date.to_date(end)
        require(not start or not end or start<=end, 'Check the accounting date range.')
        result = dict(companies=[(c.id,c.name) for c in self.env.companies], company=company.id,
                      connections=[(c.id,c.name) for c in connections], connection=selected.id,
                      cards=[], totals=[], issues=[])
        if not selected:
            return result
        base = [('company_id','=',company.id),('connection_id','=',selected.id)]
        period = base + [('financial','=',True)]
        if start:
            period.append(('accounting_date','>=',str(start)))
        if end:
            period.append(('accounting_date','<=',str(end)))
        result.update(health=selected.health,period=selected.period_status,hold=selected.hold_reason,
                      invoice_ready=selected.invoice_ready,payment_ready=selected.payment_ready,
                      checked=selected.last_verified_at, reconciled=selected.last_reconciliation)
        jobs, issues = self.env['gt.qbd.job'], self.env['gt.qbd.exception']
        opened = base+[('state','!=','resolved')]
        def card(title, model, domain):
            result['cards'].append(dict(title=title,model=model._name,domain=domain,
                                        count=model.search_count(domain)))
        def total(title, model, domain, columns):
            row = model._read_group(domain, [], [k+':sum' for k in columns]+['__count'])[0]
            result['totals'].append(dict(title=title, values=[
                (label, f'{value:,.2f}' if row[-1] and value is not None else '—')
                for value,label in zip(row,columns.values())]))
        for kind, title in [('customer_invoice','Invoices'),('customer_payment','Payments')]:
            scope = period+[('document_type','=',kind)]
            verified = scope+[('state','=','verified'),('verification','=','verified'),('divergent','=',False),
                              ('binding_id.verification_state','=','verified'),
                              ('issue_ids','not any',[('state','!=','resolved')])]
            card('Verified '+title.lower(),jobs,verified)
            total(title+' · selected',jobs,scope,dict(expected='Expected'))
            total(title+' · verified',jobs,verified,dict(actual='Remote'))
            latest = base+[('current_job_ids','any',scope),('amount_known','=',True)]
            lines = self.env['gt.qbd.reconciliation.line']
            total(title+' · latest checks',lines,latest,dict(net='Net',gross='Gross'))
            if kind=='customer_invoice':
                total('Managed open invoices',lines,latest+[('balance_known','=',True)],
                      dict(expected_balance='Expected',observed_balance='Observed',explained='Timing'))
            else:
                total('Applications',lines,latest,dict(allocation_gross='Gross difference'))
        card('Pending exchange',jobs,period+[('state','in',['queued','in_flight','acknowledged','retryable'])])
        card('Uncertain · all dates',jobs,base+[('financial','=',True),('state','=','uncertain')])
        card('Open issues · all dates',issues,opened)
        card('Differences · all dates',issues,opened+[('exception_type','in',sorted(DIFFERENCES))])
        for issue in issues.search(opened,limit=8):
            doc = issue.source_move_id or issue.source_payment_id
            result['issues'].append(dict(id=issue.id, urgency=issue.urgency,
                reason=issue.exception_type.replace('_',' '), source=doc.display_name if doc else selected.name,
                owner=issue.responsible_user_id.name or 'Unassigned', since=issue.detected_at,
                currency=doc.currency_id.name if doc else '',
                amount=f'{issue.source_amount:,.2f}' if doc else '—'))
        return result
