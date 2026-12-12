from odoo import models


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    def action_post(self):
        res = super().action_post()
        # El nativo confirma el asiento y recién después escribe el estado «pagado»: pisa el «conciliado»
        # al que el pago había pasado cuando se apareó con su movimiento. Se vuelve a calcular.
        con_movimiento = self.env['yaguven.caja.movimiento'].sudo().search([
            ('payment_id', 'in', self.ids)]).payment_id
        if con_movimiento:
            self.env.add_to_compute(self._fields['state'], con_movimiento)
        return res
