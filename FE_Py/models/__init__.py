# -*- coding: utf-8 -*-
# ORDEN IMPORTANTE: los catálogos primero (otros modelos los referencian),
# y un archivo con _inherit siempre después del que define el _name.

# -- Licencia del producto: ANTES de todo lo que hereda sus mixins ------
from . import fe_py_licencia
from . import fe_py_licencia_mixin

# -- Contrato con el origen del Documento Electrónico ------------------
# Antes de account_move y de fe_py_documento_electronico, que lo heredan.
from . import fe_py_mixin_origen

# -- Catálogos y configuración propios de FE_Py ------------------------
from . import fe_py_catalogos
from . import fe_py_configuracion

# -- Campos que FE_Py agrega a modelos nativos de Odoo -----------------
from . import account_tax
from . import res_currency
from . import account_payment_term
from . import product_template
from . import uom_uom
from . import res_partner

# -- Mapeo de Datos: de dónde salen los datos que no son de FE_Py ------
from . import fe_py_mapeo

# -- Documento Electrónico -------------------------------------------
from . import fe_py_documento_anulado
from . import fe_py_cuota
from . import fe_py_documento_electronico_log
from . import fe_py_documento_electronico
from . import fe_py_documento_electronico_xml
from . import fe_py_documento_electronico_signing
from . import fe_py_documento_electronico_envio
from . import fe_py_documento_electronico_kude
from . import fe_py_documento_electronico_email
from . import fe_py_documento_electronico_final

# -- Eventos SIFEN y reintento automático -----------------------------
from . import fe_py_evento
from . import fe_py_evento_procesamiento
from . import fe_py_cron

# -- Campos que FE_Py agrega a los modelos contables de Odoo -----------
from . import res_company
from . import account_journal
from . import account_move
from . import res_config_settings
