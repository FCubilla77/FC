# -*- coding: utf-8 -*-
"""El listado de paquetes fiscales funciona aunque l10n_py no esté instalado.

Regresión (2026.19.022): Odoo evalúa `_get_py_template_data` de cada módulo de plan contable,
instalado o no (ir.module.module._compute_account_templates), pasándole el modelo
`account.chart.template` del registro, que en una base nueva no tiene los métodos ni los
campos de l10n_py. La función no puede depender de ellos."""
from types import SimpleNamespace

from odoo.tests import tagged
from odoo.tests.common import TransactionCase

from odoo.addons.l10n_py.models import template_py


@tagged('post_install', '-at_install')
class TestPlantillaSinInstalarL10nPy(TransactionCase):

    def test_01_datos_base_sin_metodos_ni_campos_del_modulo(self):
        """Simula el modelo de una base sin l10n_py: solo `env`, sin métodos del módulo
        y sin los campos de res.company."""
        env = self.env

        class FalsoEnv:
            company = env.company

            def __getitem__(self, nombre):
                if nombre == 'res.company':
                    # modelo sin los campos l10n_py_*
                    return SimpleNamespace(_fields={})
                return env[nombre]

        modelo = SimpleNamespace(env=FalsoEnv())
        datos = template_py.AccountChartTemplate._get_py_template_data(modelo)
        self.assertEqual(datos['name'], 'Paraguay - Plan de Cuentas')
        self.assertEqual(datos['code_digits'], '13')
        self.assertTrue(datos['property_account_receivable_id'])
        self.assertTrue(datos['property_account_payable_id'])

    def test_02_listado_de_paquetes_incluye_py(self):
        self.env['ir.module.module'].invalidate_model(['account_templates'])
        mapa = self.env['account.chart.template']._get_chart_template_mapping(get_all=True)
        self.assertIn('py', mapa)
