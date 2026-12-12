{
    "name": "Movimiento de caja automático",
    "version": "20.0.1.0.0",
    "summary": "Cada cobro o pago en efectivo genera solo su movimiento de caja, apareado con el recibo",
    "description": """
En las cajas donde se marca la casilla, al confirmar un cobro o un pago en efectivo se carga el
movimiento de caja y queda apareado con él. Así el cobro aparece en «Transacciones» y el balance de
esa pantalla coincide con el del tablero.

- Se activa caja por caja; apagado por defecto.
- Al cancelar un recibo (asiento de reversión) se carga el movimiento contrario: no se borra nada.
- El efectivo del punto de venta no cambia: Odoo lo registra directo como movimiento de caja, sin
  pasar por un pago, y este módulo sólo actúa sobre pagos.

Hereda sólo de nativos (account): account.journal por la casilla y account.move porque los recibos
confirman el asiento del pago y no el pago. El vínculo pago ↔ movimiento vive en una tabla propia.
""",
    "author": "Yagüven C.G.",
    "website": "https://yaguven.com",
    "category": "Accounting",
    "license": "LGPL-3",
    "depends": ["account"],
    "data": [
        "security/ir.access.csv",
        "views/account_journal_views.xml",
    ],
    "installable": True,
    "application": False,
}
