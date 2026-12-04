# -*- coding: utf-8 -*-
"""El Documento Electrónico ya no está casado con la factura.

Hasta la 018, `move_id` era obligatorio y Compañía, Cliente, Diario y
Tipo de Operación salían de la factura por `related`. La Nota de Remisión
rompe ese supuesto: el Manual le prohíbe informar precios, totales, IVA y
moneda, y un documento sin importes no puede ser un asiento contable.

Estas pruebas fijan el contrato nuevo, para que un refactor futuro no lo
vuelva a atar sin que nos enteremos.
"""
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestOrigenDocumentoElectronico(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['fe_py.configuracion']._get_config(cls.env.company)
        cls.cliente = cls.env['res.partner'].create({'name': 'Cliente de prueba'})

    def _factura(self):
        return self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.cliente.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Servicio', 'quantity': 1, 'price_unit': 100,
            })],
        })

    def test_move_id_ya_no_es_obligatorio(self):
        campo = self.env['fe_py.documento_electronico']._fields['move_id']
        self.assertFalse(campo.required)

    def test_campos_dejaron_de_ser_related(self):
        """Si vuelven a ser related, la remisión no puede existir."""
        Doc = self.env['fe_py.documento_electronico']
        for nombre in ('company_id', 'partner_id', 'journal_id', 'tipo_operacion_id'):
            campo = Doc._fields[nombre]
            self.assertFalse(
                campo.related,
                '%s volvió a ser related: ata el documento a la factura' % nombre)
            self.assertTrue(campo.store, '%s tiene que almacenarse' % nombre)

    def test_datos_copiados_del_origen(self):
        move = self._factura()
        doc = self.env['fe_py.documento_electronico'].create({'move_id': move.id})
        self.assertEqual(doc.company_id, move.company_id)
        self.assertEqual(doc.partner_id, move.partner_id)
        self.assertEqual(doc.journal_id, move.journal_id)
        self.assertEqual(doc._fe_py_origen(), move)

    def test_contrato_del_mixin(self):
        """account.move implementa fe_py.mixin.origen."""
        move = self._factura()
        datos = move._fe_py_datos_de()
        for clave in ('company', 'partner', 'journal', 'tipo_operacion',
                      'numero', 'etiqueta'):
            self.assertIn(clave, datos)
        self.assertEqual(datos['company'], move.company_id)

    def test_texto_una_linea_esta_en_el_mixin(self):
        """La regla del §7.2.4 vale para cualquier documento."""
        mixin = self.env['fe_py.mixin.origen']
        self.assertEqual(mixin._fe_py_texto_una_linea('a\n\tb  c'), 'a b c')
        self.assertEqual(
            self.env['account.move']._fe_py_texto_una_linea('x\r\ny'), 'x y')

    def test_info_fisco_por_defecto_vacia(self):
        self.assertFalse(self.env['fe_py.mixin.origen']._fe_py_info_fisco())


@tagged('post_install', '-at_install')
class TestDiariosPorTipoDeDocumento(TransactionCase):
    """Un Diario de Remisión no puede aparecer al facturar."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Tipo = cls.env['fe_py.tipo_documento'].with_context(active_test=False)
        cls.tipos = {c: Tipo.search([('codigo', '=', c)], limit=1)
                     for c in ('1', '5', '6', '7')}
        cls.diarios = {}
        for codigo, nombre in (('1', 'FE'), ('5', 'NCE'), ('6', 'NDE'), ('7', 'NRE')):
            cls.diarios[codigo] = cls.env['account.journal'].create({
                'name': 'Prueba %s' % nombre,
                'code': 'P%s' % nombre,
                'type': 'sale',
                'fe_py_tipo_documento_id': cls.tipos[codigo].id,
            })

    def test_remision_no_aparece_en_factura(self):
        ofrecidos = self.env['account.move']._get_suitable_journal_ids('out_invoice')
        self.assertNotIn(self.diarios['7'], ofrecidos)

    def test_remision_no_aparece_en_nota_de_credito(self):
        ofrecidos = self.env['account.move']._get_suitable_journal_ids('out_refund')
        self.assertNotIn(self.diarios['7'], ofrecidos)

    def test_factura_y_nota_de_debito_en_out_invoice(self):
        ofrecidos = self.env['account.move']._get_suitable_journal_ids('out_invoice')
        self.assertIn(self.diarios['1'], ofrecidos)
        self.assertIn(self.diarios['6'], ofrecidos)
        self.assertNotIn(self.diarios['5'], ofrecidos)

    def test_nota_de_credito_en_out_refund(self):
        ofrecidos = self.env['account.move']._get_suitable_journal_ids('out_refund')
        self.assertIn(self.diarios['5'], ofrecidos)
        self.assertNotIn(self.diarios['1'], ofrecidos)

    def test_diario_sin_tipo_no_se_toca(self):
        """Los de timbrado físico los administra la localización."""
        fisico = self.env['account.journal'].create({
            'name': 'Prueba Físico', 'code': 'PFIS', 'type': 'sale'})
        self.assertIn(
            fisico, self.env['account.move']._get_suitable_journal_ids('out_invoice'))


@tagged('post_install', '-at_install')
class TestNumeracionGeneralizada(TransactionCase):

    def test_modelo_numerado_por_defecto(self):
        diario = self.env['account.journal'].search([('type', '=', 'sale')], limit=1)
        modelo, campo = diario._fe_py_modelo_numerado()
        self.assertEqual(modelo, 'account.move')
        self.assertEqual(
            campo, self.env['fe_py.mapeo']._mapa().get('move_nro_documento'))

    def test_maximo_usado_no_rompe_con_modelo_desconocido(self):
        """Si un módulo devuelve un modelo que no existe, no revienta."""
        diario = self.env['account.journal'].search([('type', '=', 'sale')], limit=1)
        original = type(diario)._fe_py_modelo_numerado
        type(diario)._fe_py_modelo_numerado = lambda self: ('no.existe', 'numero')
        try:
            self.assertIsNone(diario._fe_py_correlativo_maximo_usado())
        finally:
            type(diario)._fe_py_modelo_numerado = original


@tagged('post_install', '-at_install')
class TestInterruptorRemision(TransactionCase):

    def test_existe_el_interruptor(self):
        self.assertIn(
            'module_fe_py_remision',
            self.env['res.config.settings']._fields,
        )
