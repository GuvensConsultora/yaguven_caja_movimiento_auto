from odoo import fields, models


class YaguvenCajaMovimiento(models.Model):
    """Vínculo entre un cobro o pago en efectivo y el movimiento de caja que generó.

    Vive en tabla propia para no agregar campos a los modelos nativos. Sólo lo escribe el módulo:
    los usuarios lo leen. Un movimiento cargado a mano no tiene vínculo y el módulo no lo toca.
    """
    _name = 'yaguven.caja.movimiento'
    _description = 'Movimiento de caja generado por un cobro o pago'
    _order = 'id desc'
    _rec_name = 'payment_id'

    payment_id = fields.Many2one(
        'account.payment', string='Cobro o pago', required=True, readonly=True, ondelete='cascade')
    # Si alguien borra el movimiento, el vínculo se va con él: no queda apuntando a la nada.
    st_line_id = fields.Many2one(
        'account.bank.statement.line', string='Movimiento de caja', required=True, readonly=True,
        index=True, ondelete='cascade')
    st_line_reversa_id = fields.Many2one(
        'account.bank.statement.line', string='Movimiento contrario', readonly=True,
        index='btree_not_null', ondelete='set null',
        help='Se carga al cancelar el recibo, con la fecha de la cancelación.')
    journal_id = fields.Many2one(related='st_line_id.journal_id', string='Caja')
    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True, readonly=True, index=True)

    _payment_uniq = models.Constraint(
        'unique (payment_id)',
        'Este cobro o pago ya tiene su movimiento de caja.',
    )
