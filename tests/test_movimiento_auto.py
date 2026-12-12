import json

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestMovimientoAuto(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cuentas = cls.env['account.account']
        cls.cta_cobros = cuentas.create({
            'name': 'Cobros pendientes prueba', 'code': 'YGCOB1', 'account_type': 'asset_current', 'reconcile': True})
        cls.cta_pagos = cuentas.create({
            'name': 'Pagos pendientes prueba', 'code': 'YGPAG1', 'account_type': 'asset_current', 'reconcile': True})
        cls.caja = cls._crear_caja('Caja con casilla', 'YGC1')
        cls.caja.yg_movimiento_auto = True
        cls.caja_comun = cls._crear_caja('Caja sin casilla', 'YGC2')

    @classmethod
    def _crear_caja(cls, nombre, codigo):
        caja = cls.env['account.journal'].create({'name': nombre, 'code': codigo, 'type': 'cash'})
        caja.inbound_payment_method_line_ids.payment_account_id = cls.cta_cobros
        caja.outbound_payment_method_line_ids.payment_account_id = cls.cta_pagos
        return caja

    # ------------------------------------------------------------ ayudas

    def _pago(self, importe=100.0, tipo='inbound', caja=None, confirmar=True):
        pago = self.env['account.payment'].create({
            'payment_type': tipo,
            'partner_type': 'customer' if tipo == 'inbound' else 'supplier',
            'partner_id': self.partner_a.id,
            'amount': importe,
            'journal_id': (caja or self.caja).id,
            'memo': 'prueba',
        })
        if confirmar:
            pago.action_post()
        return pago

    def _vinculo(self, pago):
        return self.env['yaguven.caja.movimiento'].search([('payment_id', '=', pago.id)])

    def _movimientos(self, caja=None):
        return self.env['account.bank.statement.line'].search([('journal_id', '=', (caja or self.caja).id)])

    def _pendiente(self, pago):
        return pago.move_id.line_ids.filtered(lambda l: l.account_id == pago.outstanding_account_id)

    def _saldo_caja(self, caja=None):
        """Saldo contable de la cuenta de la caja: es el «Balance» del tablero."""
        cuenta = (caja or self.caja).default_account_id
        return sum(self.env['account.move.line'].search([
            ('account_id', '=', cuenta.id), ('parent_state', '=', 'posted')]).mapped('balance'))

    def _cancelar_como_recibo(self, pago, fecha=None):
        """Igual que la cancelación de un recibo: asiento de reversión y pago cancelado."""
        pago.move_id._reverse_moves([{'date': fecha or fields.Date.context_today(pago)}], cancel=True)
        pago.state = 'canceled'

    def _assert_balances_iguales(self, esperado):
        self.assertAlmostEqual(self._saldo_caja(), esperado)
        self.assertAlmostEqual(sum(self._movimientos().mapped('amount')), esperado)

    # ------------------------------------------------------------- carga

    def test_cobro(self):
        pago = self._pago(100.0)
        linea = self._vinculo(pago).st_line_id
        self.assertEqual(linea.amount, 100.0)
        self.assertEqual(linea.date, pago.date)
        self.assertEqual(linea.partner_id, self.partner_a)
        self.assertTrue(linea.is_reconciled)
        self.assertTrue(self._pendiente(pago).reconciled)
        self.assertEqual(pago.state, 'reconciled')
        self._assert_balances_iguales(100.0)

    def test_pago(self):
        pago = self._pago(40.0, 'outbound')
        self.assertEqual(self._vinculo(pago).st_line_id.amount, -40.0)
        self.assertTrue(self._pendiente(pago).reconciled)
        self._assert_balances_iguales(-40.0)

    def test_confirmado_por_el_asiento(self):
        """Los recibos confirman el asiento y no el pago."""
        pago = self._pago(70.0, confirmar=False)
        if not pago.move_id:
            pago._generate_journal_entry()
        pago.move_id.action_post()
        self.assertEqual(self._vinculo(pago).st_line_id.amount, 70.0)
        self._assert_balances_iguales(70.0)

    def test_cobro_de_factura(self):
        factura = self.init_invoice('out_invoice', partner=self.partner_a, amounts=[200.0], post=True)
        pago = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=factura.ids,
        ).create({'journal_id': self.caja.id})._create_payments()
        self.assertEqual(self._vinculo(pago).st_line_id.amount, factura.amount_total)
        self.assertEqual(factura.amount_residual, 0.0)
        self.assertEqual(factura.payment_state, 'paid')
        self.assertEqual(pago.state, 'reconciled')
        self._assert_balances_iguales(factura.amount_total)

    def test_usuario_de_facturacion(self):
        """El que carga los recibos no tiene permiso para crear movimientos de caja a mano."""
        usuario = self.env['res.users'].create({
            'name': 'Cajero', 'login': 'yg_cajero', 'company_id': self.env.company.id,
            'company_ids': [(6, 0, self.env.company.ids)],
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id, self.env.ref('account.group_account_invoice').id])],
        })
        pago = self._pago(80.0, confirmar=False)
        pago.with_user(usuario).action_post()
        self._assert_balances_iguales(80.0)
        self._cancelar_como_recibo(pago.with_user(usuario))
        self._assert_balances_iguales(0.0)

    def test_importe_cero(self):
        pago = self._pago(0.0)
        self.assertFalse(self._vinculo(pago))
        self.assertFalse(self._movimientos())

    def test_caja_sin_casilla(self):
        pago = self._pago(100.0, caja=self.caja_comun)
        self.assertFalse(self._vinculo(pago))
        self.assertFalse(self._movimientos(self.caja_comun))
        self.assertFalse(self._pendiente(pago).reconciled)

    def test_movimiento_manual_no_se_toca(self):
        manual = self.env['account.bank.statement.line'].create({
            'journal_id': self.caja.id, 'amount': 15.0, 'payment_ref': 'a mano'})
        pago = self._pago(100.0)
        pago.action_draft()
        self.assertTrue(manual.exists())
        self._assert_balances_iguales(15.0)

    # ------------------------------------------------------- cancelación

    def test_cancelar_recibo(self):
        pago = self._pago(100.0)
        self._cancelar_como_recibo(pago, '2035-01-15')
        vinculo = self._vinculo(pago)
        self.assertEqual(vinculo.st_line_id.amount, 100.0)
        self.assertEqual(vinculo.st_line_reversa_id.amount, -100.0)
        self.assertEqual(vinculo.st_line_reversa_id.date, fields.Date.to_date('2035-01-15'))
        self.assertTrue(vinculo.st_line_reversa_id.is_reconciled)
        reversa = pago.move_id.reversal_move_ids
        self.assertTrue(all((pago.move_id | reversa).line_ids.filtered(
            lambda l: l.account_id == self.cta_cobros).mapped('reconciled')))
        self._assert_balances_iguales(0.0)

    def test_cancelar_pago(self):
        pago = self._pago(40.0, 'outbound')
        self._cancelar_como_recibo(pago)
        self.assertEqual(self._vinculo(pago).st_line_reversa_id.amount, 40.0)
        self._assert_balances_iguales(0.0)

    def test_cancelar_con_casilla_apagada(self):
        pago = self._pago(100.0)
        self.caja.yg_movimiento_auto = False
        self._cancelar_como_recibo(pago)
        self._assert_balances_iguales(0.0)

    def test_cancelar_desapareado_a_mano(self):
        pago = self._pago(100.0)
        self._pendiente(pago).remove_move_reconcile()
        self._cancelar_como_recibo(pago)
        self.assertEqual(self._vinculo(pago).st_line_reversa_id.amount, -100.0)
        self._assert_balances_iguales(0.0)

    # -------------------------------------------------- vuelta a borrador

    def test_borrador_y_confirmar_de_nuevo(self):
        pago = self._pago(100.0)
        linea = self._vinculo(pago).st_line_id
        pago.action_draft()
        self.assertFalse(linea.exists())
        self.assertFalse(self._vinculo(pago))
        self._assert_balances_iguales(0.0)
        pago.action_post()
        self.assertEqual(len(self._vinculo(pago)), 1)
        self._assert_balances_iguales(100.0)

    def test_borrador_bloqueado_por_arqueo(self):
        pago = self._pago(100.0)
        linea = self._vinculo(pago).st_line_id
        self.env['account.bank.statement'].create({'name': 'Arqueo', 'line_ids': [(6, 0, linea.ids)]})
        with self.assertRaises(UserError):
            pago.action_draft()

    def test_borrador_bloqueado_si_fue_cancelado(self):
        pago = self._pago(100.0)
        self._cancelar_como_recibo(pago)
        with self.assertRaises(UserError):
            pago.move_id.button_draft()

    # ------------------------------------------------------ configuración

    def test_casilla_solo_en_efectivo(self):
        with self.assertRaises(ValidationError):
            self.company_data['default_journal_bank'].yg_movimiento_auto = True

    def test_casilla_rechaza_metodo_directo(self):
        self.caja_comun.inbound_payment_method_line_ids.payment_account_id = self.caja_comun.default_account_id
        with self.assertRaises(ValidationError):
            self.caja_comun.yg_movimiento_auto = True

    # ----------------------------------------------------------- tablero

    def test_tablero_coincide_con_transacciones(self):
        self._pago(100.0)
        self._pago(30.0, 'outbound')
        self._cancelar_como_recibo(self._pago(55.0))
        self.env.flush_all()
        self.caja.invalidate_recordset(['kanban_dashboard'])
        tablero = json.loads(self.caja.kanban_dashboard)
        self.assertEqual(tablero['account_balance'], self.caja.company_id.currency_id.format(70.0))
        ultima = self.env['account.bank.statement.line'].search([('journal_id', '=', self.caja.id)], limit=1)
        self.assertAlmostEqual(ultima.running_balance, 70.0)
        self._assert_balances_iguales(70.0)
