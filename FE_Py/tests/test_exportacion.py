# -*- coding: utf-8 -*-
"""Pruebas del bloque de exportación (dInfoFisc, B006).

Lo que se verifica acá es la regla de negocio, no la conexión con SIFEN:

- El orden de los datos es EXACTAMENTE el de la Nota Técnica N° 007, que
  manda informarlos "en este orden". El KuDE usa esa misma lista, así que
  el papel y el XML no pueden divergir.
- El texto va en UNA SOLA LÍNEA: el Manual Técnico §7.2.4 prohíbe
  line-feed, carriage return y tabulaciones dentro de un campo.
- Las filas vacías no se informan en el XML, pero sí se imprimen en el
  KuDE (igual que el ejemplo oficial de la Guía de Pruebas).
- Los interruptores de Configuraciones Generales FEPy deciden qué datos
  se exigen al Confirmar. SIFEN no valida el contenido de dInfoFisc, así
  que la exigencia es nuestra, no suya.
"""
from odoo.tests import TransactionCase, tagged

from odoo.addons.FE_Py.models.account_move import (
    FE_PY_EXPORTACION,
    FE_PY_EXPORTACION_TIPO_OPERACION,
    FE_PY_INFO_FISCO_MAX,
)


@tagged('post_install', '-at_install')
class TestExportacion(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.b2f = cls.env['fe_py.tipo_operacion'].search(
            [('es_b2f', '=', True)], limit=1)
        cls.b2b = cls.env['fe_py.tipo_operacion'].search(
            [('codigo', '=', '1')], limit=1)
        cls.uruguay = cls.env.ref('base.uy')
        cls.cliente = cls.env['res.partner'].create({
            'name': 'TLG Uruguay SA',
            'country_id': cls.uruguay.id,
            'street': 'Avda Las Americas 8332',
        })
        cls.fletera = cls.env['res.partner'].create({'name': 'Transporte FARINA TALAVERA'})
        cls.agente = cls.env['res.partner'].create({'name': 'LIZ GARAY'})

    def _factura(self, **vals):
        move = self.env['account.move'].new(dict({
            'move_type': 'out_invoice',
            'partner_id': self.cliente.id,
            'fe_py_tipo_operacion_id': self.b2f.id,
        }, **vals))
        return move

    # -- Orden y contenido --------------------------------------------
    def test_orden_segun_nota_tecnica_007(self):
        """Las nueve filas salen en el orden que manda la NT 007."""
        esperado = [
            'Tipo de Operación',
            'Condición de Negociación',
            'País de Destino',
            'Empresa Fletera o Exportador Nacional',
            'Agente de Transporte',
            'Instrucción del Pago',
            'N° de Conocimientos de Embarque',
            'N° de Manifiesto Internacional de Carga',
            'Número de Barcaza o Remolcador',
        ]
        self.assertEqual([e for _c, e, _x in FE_PY_EXPORTACION], esperado)
        move = self._factura()
        self.assertEqual([f[0] for f in move._fe_py_datos_exportacion()], esperado)

    def test_tipo_operacion_es_fijo(self):
        """(a) no se carga: siempre dice "Exportación"."""
        filas = self._factura()._fe_py_datos_exportacion()
        self.assertEqual(filas[0], ('Tipo de Operación', FE_PY_EXPORTACION_TIPO_OPERACION))

    def test_kude_imprime_todas_las_filas(self):
        """Aunque estén vacías: así es el ejemplo de la Guía de Pruebas."""
        filas = self._factura()._fe_py_datos_exportacion()
        self.assertEqual(len(filas), 9)
        self.assertIn('', [valor for _etiqueta, valor in filas])

    def test_info_fisco_saltea_las_vacias(self):
        """El XML no informa etiquetas sin valor."""
        move = self._factura(fe_py_pais_destino_id=self.uruguay.id)
        texto = move._fe_py_info_fisco()
        self.assertIn('País de Destino: Uruguay', texto)
        self.assertNotIn('N° de Manifiesto', texto)

    def test_info_fisco_una_sola_linea(self):
        """MT §7.2.4: ni saltos de línea ni tabulaciones dentro del campo."""
        move = self._factura(
            fe_py_instrucciones_pago='Banco Itaú\n\tCuenta 123\r\nSWIFT ITAUPYPA',
        )
        texto = move._fe_py_info_fisco()
        for prohibido in ('\n', '\r', '\t'):
            self.assertNotIn(prohibido, texto)
        self.assertIn('Banco Itaú Cuenta 123 SWIFT ITAUPYPA', texto)

    def test_info_fisco_respeta_el_largo_maximo(self):
        """B006 es A 1-3000."""
        move = self._factura(fe_py_info_fisco='x' * 5000)
        self.assertLessEqual(len(move._fe_py_info_fisco()), FE_PY_INFO_FISCO_MAX)

    def test_sin_b2f_no_hay_bloque(self):
        """Una venta local no informa nada de exportación."""
        move = self._factura(fe_py_tipo_operacion_id=self.b2b.id)
        self.assertFalse(move._fe_py_info_fisco())
        self.assertEqual(move._fe_py_datos_exportacion()[0][0], 'Tipo de Operación')

    def test_texto_libre_sin_b2f(self):
        """dInfoFisc también sirve suelto: B006 es opcional y libre."""
        move = self._factura(
            fe_py_tipo_operacion_id=self.b2b.id,
            fe_py_info_fisco='Pedido interno 4412',
        )
        self.assertEqual(move._fe_py_info_fisco(), 'Pedido interno 4412')

    def test_texto_libre_se_agrega_al_final(self):
        move = self._factura(
            fe_py_pais_destino_id=self.uruguay.id,
            fe_py_info_fisco='Resolución AT 123/2026',
        )
        self.assertTrue(move._fe_py_info_fisco().endswith('Resolución AT 123/2026'))

    def test_many2one_se_informa_por_su_nombre(self):
        move = self._factura(
            fe_py_empresa_fletera_id=self.fletera.id,
            fe_py_agente_transporte_id=self.agente.id,
        )
        texto = move._fe_py_info_fisco()
        self.assertIn('Empresa Fletera o Exportador Nacional: Transporte FARINA TALAVERA', texto)
        self.assertIn('Agente de Transporte: LIZ GARAY', texto)

    def test_pais_destino_se_propone_del_cliente(self):
        move = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.cliente.id,
        })
        self.assertEqual(move.fe_py_pais_destino_id, self.uruguay)

    # -- Interruptores de exigencia -----------------------------------
    def test_interruptores_por_defecto(self):
        """c, d y e se exigen; f, g, h e i no."""
        config = self.env['fe_py.configuracion']._get_config(self.company)
        self.assertTrue(config.exigir_pais_destino)
        self.assertTrue(config.exigir_empresa_fletera)
        self.assertTrue(config.exigir_agente_transporte)
        self.assertFalse(config.exigir_instrucciones_pago)
        self.assertFalse(config.exigir_conocimiento_embarque)
        self.assertFalse(config.exigir_manifiesto_carga)
        self.assertFalse(config.exigir_barcaza_remolcador)

    def test_cada_interruptor_existe(self):
        """Ningún dato del Decreto quedó sin su interruptor."""
        config = self.env['fe_py.configuracion']._get_config(self.company)
        for _campo, etiqueta, exigir in FE_PY_EXPORTACION:
            if exigir is None:
                continue
            self.assertIn(exigir, config._fields,
                          'falta el interruptor de "%s"' % etiqueta)


@tagged('post_install', '-at_install')
class TestExportacionSinImpuestos(TransactionCase):
    """Una exportación no está gravada con IVA.

    El control mira que NO haya impuesto, no qué código de exención se
    usa: iAfecIVA admite "2 = Exonerado" y "3 = Exento", y el Manual v150
    no dice cuál corresponde a exportación. Esa elección queda en la
    Posición Fiscal.
    """
    MENSAJE = 'una exportación no está gravada'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['fe_py.configuracion']._get_config(cls.env.company)
        cls.b2f = cls.env['fe_py.tipo_operacion'].search(
            [('es_b2f', '=', True)], limit=1)
        cls.b2b = cls.env['fe_py.tipo_operacion'].search(
            [('codigo', '=', '1')], limit=1)
        cls.gravado = cls.env['fe_py.afectacion_iva'].search(
            [('codigo', '=', '1')], limit=1)
        cls.exento = cls.env['fe_py.afectacion_iva'].search(
            [('codigo', '=', '3')], limit=1)
        cls.iva10 = cls.env['account.tax'].create({
            'name': 'IVA 10% (prueba)',
            'amount': 10.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'fe_py_afectacion_iva_id': cls.gravado.id,
        })
        cls.exenta = cls.env['account.tax'].create({
            'name': 'Exento (prueba)',
            'amount': 0.0,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'fe_py_afectacion_iva_id': cls.exento.id,
        })
        cls.cliente = cls.env['res.partner'].create({
            'name': 'Cliente del exterior',
            'country_id': cls.env.ref('base.uy').id,
        })

    def _factura(self, impuesto, tipo_operacion):
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.cliente.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Monitores',
                'quantity': 5,
                'price_unit': 300,
                'tax_ids': [(6, 0, impuesto.ids)],
            })],
        })
        move.fe_py_tipo_operacion_id = tipo_operacion
        return move

    def _hay_aviso(self, move):
        return any(self.MENSAJE in f
                   for f in move._fe_py_validar_datos_electronicos())

    def test_b2f_con_iva_se_bloquea(self):
        self.assertTrue(self._hay_aviso(self._factura(self.iva10, self.b2f)))

    def test_b2f_exento_pasa(self):
        self.assertFalse(self._hay_aviso(self._factura(self.exenta, self.b2f)))

    def test_b2f_sin_impuesto_pasa(self):
        move = self._factura(self.env['account.tax'], self.b2f)
        self.assertFalse(self._hay_aviso(move))

    def test_venta_local_con_iva_no_se_toca(self):
        """El control es solo para exportación."""
        self.assertFalse(self._hay_aviso(self._factura(self.iva10, self.b2b)))

    def test_el_mensaje_nombra_la_linea(self):
        move = self._factura(self.iva10, self.b2f)
        aviso = [f for f in move._fe_py_validar_datos_electronicos()
                 if self.MENSAJE in f]
        self.assertTrue(aviso)
        self.assertIn('Monitores', aviso[0])
        self.assertIn('Posición Fiscal', aviso[0])


@tagged('post_install', '-at_install')
class TestCiudadSinDependencia(TransactionCase):
    """FE_Py no declara base_address_extended: lee la Ciudad si está."""

    def test_nombre_cae_en_el_campo_nativo(self):
        Mapeo = self.env['fe_py.mapeo']
        partner = self.env['res.partner'].create({
            'name': 'Sin ficha de Ciudad', 'city': 'Asunción'})
        if 'city_id' in partner._fields:
            partner.city_id = False
        self.assertEqual(Mapeo._nombre_ciudad(partner), 'Asunción')

    def test_sin_ciudad_no_rompe(self):
        Mapeo = self.env['fe_py.mapeo']
        partner = self.env['res.partner'].create({'name': 'Sin Ciudad'})
        self.assertFalse(Mapeo._nombre_ciudad(partner))
        self.assertFalse(Mapeo._codigo_ciudad(partner))
        self.assertEqual(Mapeo._distrito_de(partner), (False, False))

    def test_sin_registro_no_rompe(self):
        Mapeo = self.env['fe_py.mapeo']
        vacio = self.env['res.partner']
        self.assertFalse(Mapeo._nombre_ciudad(vacio))
        self.assertFalse(Mapeo._codigo_ciudad(vacio))
        self.assertEqual(Mapeo._distrito_de(vacio), (False, False))


@tagged('post_install', '-at_install')
class TestTipoDocumentoArchivado(TransactionCase):
    """Los códigos que SIFEN marca "(Futuro)" no se pueden elegir."""

    def test_codigos_futuros_vienen_archivados(self):
        Tipo = self.env['fe_py.tipo_documento']
        for codigo in ('2', '3', '8'):
            reg = Tipo.with_context(active_test=False).search(
                [('codigo', '=', codigo)], limit=1)
            self.assertTrue(reg, 'falta el código %s en el catálogo' % codigo)
            self.assertFalse(
                reg.active,
                'el código %s está habilitado y SIFEN lo rechaza' % codigo)

    def test_codigos_vigentes_estan_activos(self):
        Tipo = self.env['fe_py.tipo_documento']
        for codigo in ('1', '4', '5', '6', '7'):
            reg = Tipo.search([('codigo', '=', codigo)], limit=1)
            self.assertTrue(reg.active, 'el código %s debería estar activo' % codigo)
