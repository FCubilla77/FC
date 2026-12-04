# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    """Expone la licencia del producto en Ajustes > Configuración FE_Py.

    Esta pantalla queda SIEMPRE disponible, con o sin licencia válida: es la única
    forma de cargar o renovar el código. Por eso la licencia vive en res.company y
    no en fe_py.configuracion, que tiene la edición bloqueada sin licencia.

    La configuración funcional de Facturación Electrónica (emisor, certificado, CSC,
    automatización, catálogos DNIT y servicios de SIFEN) NO está acá: vive en
    Localización Paraguay > Facturación Electrónica Py > Configuraciones Generales
    FEPy, con sus propias pestañas."""
    _inherit = 'res.config.settings'

    fe_py_licencia_uuid = fields.Char(
        related='company_id.fe_py_licencia_uuid', readonly=True)
    fe_py_licencia_codigo = fields.Text(
        related='company_id.fe_py_licencia_codigo', readonly=False)
    fe_py_licencia_cliente = fields.Char(
        related='company_id.fe_py_licencia_cliente', readonly=True)
    fe_py_licencia_vencimiento = fields.Date(
        related='company_id.fe_py_licencia_vencimiento', readonly=True)
    fe_py_licencia_estado = fields.Selection(
        related='company_id.fe_py_licencia_estado', readonly=True)

    # ------------------------------------------------------------------
    # Funcionalidades opcionales
    #
    # Un campo module_<nombre> es el mecanismo estándar de Odoo: al
    # tildarlo y guardar, instala ese módulo. FE_Py solo nombra al módulo
    # como texto, así que NO se crea ninguna dependencia — el módulo
    # sigue dependiendo únicamente de account.
    # ------------------------------------------------------------------
    module_fe_py_remision = fields.Boolean(
        string='Remisión Electrónica',
        help='Habilita la emisión de Notas de Remisión Electrónicas '
             '(iTiDE 7) desde las Entregas y los Traslados Internos.\n\n'
             'IMPORTANTE:\n'
             '• Si la base no tiene Inventario instalado, al activar esta '
             'opción Odoo lo instala, porque la remisión sale de las '
             'operaciones de Inventario y sin ellas no hay nada que '
             'remitir.\n'
             '• Desactivar esta opción DESINSTALA el módulo y borra sus '
             'datos: remisiones emitidas, vehículos y la tipificación de '
             'transporte de los Contactos. No hacerlo sin respaldo.\n'
             '• El módulo fe_py_remision tiene que estar en el servidor. '
             'Si no está, activar la opción da error.',
    )
