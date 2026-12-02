# -*- coding: utf-8 -*-

from odoo import models, fields


class AccountPaymentTerm(models.Model):
    _inherit = 'account.payment.term'

    local_py_condicion = fields.Selection(
        [('contado', 'Contado'), ('credito', 'Crédito')],
        string='Condición (Paraguay)', required=True, default='contado',
        help='Clasifica este término de pago como Contado o Crédito, según '
             'la Tabla 2 de la Especificación Técnica de Marangatu (DNIT, '
             'RG 90/2021). Se usa para informar el "Código Condición de '
             'Venta/Compra" en los reportes Libro Ventas y Libro Compras.',
    )
    # El `default` no es cosmético: sin él, agregar este campo obligatorio sobre
    # `account.payment.term` deja en NULL los términos de pago que el módulo
    # `account` ya creó (Pago inmediato, 15/30/45 días, Fin del mes siguiente...).
    # Odoo no puede entonces aplicar el NOT NULL —lo informa en el log y sigue—, y
    # esos términos quedan sin Condición. El daño es silencioso: Marangatu y Tesaka
    # leen este campo para el «Código Condición de Venta/Compra» y, al estar vacío,
    # emiten el comprobante sin ese dato.
    #
    # El default solo resuelve que la columna quede completa; clasificar bien cada
    # término lo hace `_clasificar_condicion_terminos_pago()` en hooks.py (instalación
    # nueva) y `migrations/19.0.2026.19.027/pre-migrate.py` (bases ya instaladas).
    # Los dos tocan únicamente los que están sin valor: una Condición elegida a mano
    # nunca se pisa.
