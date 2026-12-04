# -*- coding: utf-8 -*-
"""Contrato entre un Documento Electrónico y el registro que lo origina.

Hasta la 018 el Documento Electrónico estaba casado con la factura:
`move_id` era obligatorio y Compañía, Cliente y Diario salían de ella por
`related`. Eso alcanzaba mientras los únicos documentos eran Factura,
Nota de Crédito y Nota de Débito, que son todas `account.move`.

La Nota de Remisión Electrónica rompe ese supuesto. El Manual Técnico le
prohíbe informar precios (`gValorItem`), totales (`gTotSub`), IVA
(`gCamIVA`) y hasta la moneda (`gOpeCom`) — las cuatro reglas dicen "No
informar si C002 = 7". Un documento sin un solo importe no puede ser un
asiento contable: sería un `account.move` en cero ensuciando el Libro IVA
y el mayor.

Este mixin es lo que permite que el Documento Electrónico acepte otros
orígenes sin saber cuáles son. Un módulo que agregue un tipo de documento
hace tres cosas:

  1. Su modelo hereda `fe_py.mixin.origen` e implementa `_fe_py_datos_de()`.
  2. Agrega su propio Many2one al Documento Electrónico.
  3. Extiende `_fe_py_origen()` para devolverlo, y vuelve a declarar
     `_compute_fe_py_datos_origen` con los @api.depends completos
     (los suyos MÁS 'move_id'), porque Odoo toma los depends de la
     última definición del método, no la suma de todas.
"""

from odoo import api, models


class FePyMixinOrigen(models.AbstractModel):
    _name = 'fe_py.mixin.origen'
    _description = 'Origen de un Documento Electrónico'

    def _fe_py_datos_de(self):
        """Datos que el Documento Electrónico copia de este origen.

        Devuelve un diccionario con las claves 'company', 'partner',
        'journal' y 'tipo_operacion' (recordsets o False), más 'numero'
        y 'etiqueta', que son los textos con los que se nombra al
        documento en pantalla.
        """
        self.ensure_one()
        return {
            'company': False,
            'partner': False,
            'journal': False,
            'tipo_operacion': False,
            'numero': '',
            'etiqueta': '',
        }

    def _fe_py_info_fisco(self):
        """Contenido de dInfoFisc (B006), o False.

        B006 es texto libre y opcional (0-1) en general, pero el Manual
        lo vuelve OBLIGATORIO en la Nota de Remisión: hay que informar el
        mensaje del Art. 3 Inc. 7 de la Resolución General N° 41/2014.
        Cada origen decide qué pone.
        """
        self.ensure_one()
        return False

    @api.model
    def _fe_py_texto_una_linea(self, valor):
        """Texto apto para un campo del XML.

        El Manual Técnico §7.2.4 prohíbe expresamente line-feed, carriage
        return y tabulaciones dentro del contenido de los campos, así que
        todo salto se convierte en un espacio y los espacios repetidos se
        colapsan.
        """
        return ' '.join(str(valor or '').split())
