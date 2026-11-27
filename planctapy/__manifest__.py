# -*- coding: utf-8 -*-
{
    "name": "Plan de Cuenta PY",
    "version": "2026.19.001",
    "category": "Accounting/Accounting",
    "summary": "Grupos de Cuenta y listado del Plan de Cuentas en el menú Configuración",
    "description": """
        Plan de Cuenta PY
        =================
        Agrega al menú Configuración de Facturación / Contabilidad:

        * Grupos de Cuenta: alta, edición y consulta de los grupos de cuenta.
        * Plan de Cuentas LPy: listado jerárquico de Títulos (grupos) e
          Imputables (cuentas), con nivel, grupo raíz y acceso directo a la
          ficha de cada cuenta y asistente para cambiar el grupo de una cuenta.

        Compatible con Odoo 19 Community y Enterprise.
    """,
    "author": "-",
    "license": "LGPL-3",
    "depends": ["account"],
    "data": [
        "security/ir.model.access.csv",
        "security/planctapy_security.xml",
        "views/plan_cuentas_views.xml",
        "views/cambiar_grupo_wizard_views.xml",
        "views/account_group_menu.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
