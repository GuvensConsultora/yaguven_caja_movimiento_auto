from odoo import _, models
from odoo.exceptions import UserError
from odoo.tools.misc import clean_context


class AccountMove(models.Model):
    """El enganche va en el asiento y no en el pago: los recibos (yaguven_payment_group) confirman
    `payment.move_id` directamente, sin pasar por `account.payment.action_post`."""
    _inherit = 'account.move'

    # ------------------------------------------------------------ nativos

    def _post(self, soft=True):
        confirmados = super()._post(soft=soft)
        for move in confirmados:
            if move.reversed_entry_id:
                move._yg_caja_cargar_contrario()
            elif move.origin_payment_id:
                move._yg_caja_cargar_movimiento()
        return confirmados

    def button_draft(self):
        # Antes del nativo: con el movimiento apareado, el pago quedaría conciliado contra nada.
        self._yg_caja_quitar_movimiento()
        return super().button_draft()

    # -------------------------------------------------------------- carga

    def _yg_caja_cargar_movimiento(self):
        """Cobro o pago recién confirmado: carga su movimiento de caja y lo aparea."""
        self.ensure_one()
        payment = self.origin_payment_id.sudo()
        if not payment.journal_id.yg_movimiento_auto:
            return
        Vinculo = self.env['yaguven.caja.movimiento'].sudo()
        if Vinculo.search_count([('payment_id', '=', payment.id)], limit=1):
            return
        st_line = self._yg_caja_crear_linea(payment, self._yg_caja_pendientes(payment), self.name)
        if st_line:
            Vinculo.create({
                'payment_id': payment.id,
                'st_line_id': st_line.id,
                'company_id': self.company_id.id,
            })

    def _yg_caja_cargar_contrario(self):
        """Reversión confirmada (cancelación del recibo): carga el movimiento contrario.

        Va con la fecha de la reversión. Depende del vínculo y no de la casilla: si la casilla se
        apagó después del cobro, el movimiento original existe igual y hay que compensarlo.
        """
        self.ensure_one()
        payment = self.reversed_entry_id.origin_payment_id.sudo()
        if not payment:
            return
        vinculo = self.env['yaguven.caja.movimiento'].sudo().search([('payment_id', '=', payment.id)], limit=1)
        if not vinculo or vinculo.st_line_reversa_id:
            return
        # Si alguien desapareó el movimiento a mano, la reversión se aparea con el cobro original y lo que
        # queda abierto es la línea del movimiento: el contrario va contra ésa.
        pendientes = self._yg_caja_pendientes(payment) or vinculo.st_line_id.move_id._yg_caja_pendientes(payment)
        vinculo.st_line_reversa_id = self._yg_caja_crear_linea(
            payment, pendientes, _('Cancelación de %s', self.reversed_entry_id.name))

    def _yg_caja_pendientes(self, payment):
        """Lo que este asiento tiene sin aparear en la cuenta pendiente del cobro o pago."""
        cuenta = payment.outstanding_account_id
        if not cuenta.reconcile or cuenta == payment.journal_id.default_account_id:
            return self.env['account.move.line'].sudo()
        return self.sudo().line_ids.filtered(lambda l: l.account_id == cuenta and not l.reconciled)

    def _yg_caja_crear_linea(self, payment, pendientes, referencia):
        """Crea el movimiento por lo que quedó en la cuenta pendiente y los aparea.

        El signo sale del asiento: un cobro la debita (entra plata), un pago la acredita (sale), y la
        reversión lo da vuelta sola. Importe cero: no hay movimiento.
        """
        self.ensure_one()
        cuenta = pendientes.account_id
        importe = self.company_currency_id.round(sum(pendientes.mapped('balance')))
        if self.company_currency_id.is_zero(importe):
            return self.env['account.bank.statement.line']
        vals = {
            'journal_id': payment.journal_id.id,
            'company_id': self.company_id.id,
            'date': self.date,
            'amount': importe,
            'partner_id': payment.partner_id.id,
            'payment_ref': ' · '.join(filter(None, [referencia, payment.memo])),
            'counterpart_account_id': cuenta.id,
        }
        moneda = pendientes.currency_id
        if len(moneda) == 1 and moneda != self.company_currency_id:
            vals.update({
                'foreign_currency_id': moneda.id,
                'amount_currency': moneda.round(sum(pendientes.mapped('amount_currency'))),
            })
        # Se llama desde la confirmación de otro asiento: su contexto no tiene que llegar al movimiento.
        st_line = self.env['account.bank.statement.line'].sudo().with_context(
            clean_context(self.env.context), no_retrieve_partner=True, is_payment=False, from_statement_view=False,
            move_reverse_cancel=False, skip_invoice_sync=False, include_business_fields=False,
        ).create(vals)
        (pendientes | st_line.move_id.line_ids.filtered(lambda l: l.account_id == cuenta)).reconcile()
        return st_line

    # ----------------------------------------------------- vuelta a borrador

    def _yg_caja_quitar_movimiento(self):
        """Al reabrir el asiento se quita el movimiento que generó; al confirmarlo se carga de nuevo."""
        Vinculo = self.env['yaguven.caja.movimiento'].sudo()
        confirmados = self.filtered(lambda m: m.state == 'posted')
        propios = Vinculo.search([('payment_id', 'in', confirmados.origin_payment_id.ids)]) \
            if confirmados.origin_payment_id else Vinculo
        for vinculo in propios:
            if vinculo.st_line_reversa_id:
                raise UserError(_(
                    '%s ya fue cancelado y tiene su movimiento de caja contrario. Cargá un comprobante nuevo.',
                    vinculo.payment_id.display_name))
        pagos_revertidos = confirmados.reversed_entry_id.origin_payment_id
        contrarios = Vinculo.search([
            ('payment_id', 'in', pagos_revertidos.ids), ('st_line_reversa_id', '!=', False),
        ]) if pagos_revertidos else Vinculo
        lineas = propios.st_line_id | contrarios.st_line_reversa_id
        for linea in lineas:
            if linea.statement_id:
                raise UserError(_(
                    'El movimiento de caja «%(mov)s» ya está en el arqueo «%(arqueo)s». Sacalo del arqueo '
                    'antes de volver el comprobante a borrador.',
                    mov=linea.payment_ref, arqueo=linea.statement_id.display_name))
        if lineas:
            lineas.unlink()
