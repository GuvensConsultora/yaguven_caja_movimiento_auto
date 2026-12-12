from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    # Apagado por defecto: sin la casilla, la caja funciona como siempre.
    yg_movimiento_auto = fields.Boolean(
        string='Cargar el movimiento de caja automáticamente',
        copy=False,
        help='Al confirmar un cobro o un pago en efectivo de esta caja se carga solo su movimiento de '
             'caja, apareado con el recibo. Al cancelar el recibo se carga el movimiento contrario.',
    )

    @api.constrains('yg_movimiento_auto', 'type', 'currency_id', 'default_account_id',
                    'inbound_payment_method_line_ids', 'outbound_payment_method_line_ids')
    def _check_yg_movimiento_auto(self):
        for journal in self.filtered('yg_movimiento_auto'):
            if journal.type != 'cash':
                raise ValidationError(_(
                    'El movimiento de caja automático es sólo para diarios de efectivo («%s» no lo es).',
                    journal.name))
            if journal.currency_id and journal.currency_id != journal.company_id.currency_id:
                raise ValidationError(_(
                    'El movimiento de caja automático no está preparado para cajas en otra moneda («%s»).',
                    journal.name))
            # El movimiento se aparea contra la cuenta pendiente del método. Si el método apunta directo
            # a la cuenta de la caja, el cobro ya sumó y el movimiento lo duplicaría.
            for metodo in journal.inbound_payment_method_line_ids | journal.outbound_payment_method_line_ids:
                cuenta = metodo.payment_account_id
                if not cuenta or cuenta == journal.default_account_id or not cuenta.reconcile:
                    raise ValidationError(_(
                        'En «%(caja)s», el método de pago «%(metodo)s» tiene que usar una cuenta pendiente '
                        'conciliable, distinta de la cuenta de la caja.',
                        caja=journal.name, metodo=metodo.name))
