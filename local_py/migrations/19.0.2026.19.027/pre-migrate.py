# -*- coding: utf-8 -*-
"""Completa la Condición (Contado/Crédito) de los términos de pago que quedaron sin
valor en las bases instaladas con una versión anterior a 2026.19.027.

Por qué hace falta y por qué es PRE-migración:

Hasta 2026.19.026, `account.payment.term.local_py_condicion` era obligatorio pero no
tenía `default`. Al instalar local_py sobre una base donde el módulo `account` ya
había creado sus términos de pago (Pago inmediato, 15/30/45 días, Fin del mes
siguiente...), la columna nueva quedaba en NULL, Odoo no podía aplicarle el NOT NULL
—lo informaba en el log y seguía— y esos términos quedaban sin Condición. Marangatu y
Tesaka leen ese campo para el «Código Condición de Venta/Compra», así que los
comprobantes salían sin ese dato, en silencio.

Odoo ejecuta los scripts `pre-migrate` ANTES de actualizar el esquema. Eso es
justamente lo que se necesita acá: si los NULL se completan ahora, cuando Odoo haga
su `_auto_init` ya no encuentra ninguno y el NOT NULL se aplica en esta misma
actualización. Hacerlo en `post-migrate` llegaría tarde: para entonces el `default`
del campo ya habría puesto «Contado» en todos, incluidos los que son a crédito, y
—peor— sería imposible distinguir esos de los que el usuario eligió a mano.

Solo toca filas con la Condición en NULL: una elegida a mano nunca se pisa.
"""
import logging

_logger = logging.getLogger(__name__)

# El nombre del campo de días de account.payment.term.line cambió entre versiones de
# Odoo; se busca cuál existe en lugar de darlo por sentado.
CAMPOS_DIAS = ('nb_days', 'days')


def _columnas(cr, tabla):
    cr.execute("""
        SELECT column_name FROM information_schema.columns
         WHERE table_name = %s
    """, (tabla,))
    return {fila[0] for fila in cr.fetchall()}


def migrate(cr, version):
    if not version:
        return

    columnas_termino = _columnas(cr, 'account_payment_term')
    if 'local_py_condicion' not in columnas_termino:
        return  # la versión anterior no tenía el campo: no hay nada que completar

    cr.execute("""
        SELECT COUNT(*) FROM account_payment_term WHERE local_py_condicion IS NULL
    """)
    # int() explícito: el COUNT llega como entero con psycopg, pero no se depende de
    # eso — con un '0' en texto, `not pendientes` sería falso y el script seguiría.
    pendientes = int(cr.fetchone()[0] or 0)
    if not pendientes:
        return

    columnas_linea = _columnas(cr, 'account_payment_term_line')
    campo_dias = next((c for c in CAMPOS_DIAS if c in columnas_linea), None)

    if campo_dias and 'payment_id' in columnas_linea:
        # «Fin del mes siguiente» vence a 0 días y NO es contado: lo delata el tipo
        # de plazo. Si esta versión de Odoo no lo tiene, se usan solo los días.
        condicion_credito = 'COALESCE(l.%s, 0) > 0' % campo_dias
        if 'delay_type' in columnas_linea:
            condicion_credito += " OR l.delay_type <> 'days_after'"
        cr.execute("""
            UPDATE account_payment_term t
               SET local_py_condicion = 'credito'
             WHERE t.local_py_condicion IS NULL
               AND EXISTS (SELECT 1 FROM account_payment_term_line l
                            WHERE l.payment_id = t.id AND (%s))
        """ % condicion_credito)
        a_credito = cr.rowcount
    else:
        # Sin el campo de días no se adivina: quedan todos en Contado y se avisa.
        a_credito = 0
        _logger.warning(
            "local_py: no se encontró el campo de días en account_payment_term_line "
            "(se buscó: %s). Los %s término(s) de pago sin Condición quedaron como "
            "«Contado»; revise los que sean a crédito en Facturación > Configuración "
            "> Términos de pago.", ', '.join(CAMPOS_DIAS), pendientes,
        )

    cr.execute("""
        UPDATE account_payment_term
           SET local_py_condicion = 'contado'
         WHERE local_py_condicion IS NULL
    """)
    a_contado = cr.rowcount

    _logger.info(
        "local_py: se completó la Condición de %s término(s) de pago que estaban sin "
        "valor (%s como «Crédito», %s como «Contado»). Revíselos en Facturación > "
        "Configuración > Términos de pago.", pendientes, a_credito, a_contado,
    )
