# -*- coding: utf-8 -*-
"""Configuraciones Generales FEPy — una por Compañía.

Reemplaza a la sección de Facturación Electrónica que antes vivía en
Ajustes > Empresas. En la Compañía queda únicamente lo nativo de Odoo.

Una sola pantalla con todo lo configurable del módulo, en pestañas:
un registro por Compañía, con pestañas por tema.
"""
import base64
import logging
import os
import re

from odoo import api, exceptions, fields, models

_logger = logging.getLogger(__name__)

try:
    from cryptography.hazmat.primitives.serialization import (
        Encoding, NoEncryption, PrivateFormat, PublicFormat, pkcs12,
    )
except Exception:  # pragma: no cover
    pkcs12 = None
    _logger.warning(
        "FE_Py: no se encontró la librería 'cryptography' en el servidor — "
        "el botón 'Generar Certificados' no va a funcionar hasta instalarla."
    )

# Valores genéricos publicados por la DNIT para el Ambiente de Test.
IDCSC_GENERICO = '0001'
CSC_GENERICO = 'ABCD0000000000000000000000000000'

URLS_POR_DEFECTO = {
    'ws_recibe_test': 'https://sifen-test.set.gov.py/de/ws/sync/recibe.wsdl',
    'ws_recibe_prod': 'https://sifen.set.gov.py/de/ws/sync/recibe.wsdl',
    'ws_evento_test': 'https://sifen-test.set.gov.py/de/ws/eventos/evento.wsdl',
    'ws_evento_prod': 'https://sifen.set.gov.py/de/ws/eventos/evento.wsdl',
    'qr_test': 'https://ekuatia.set.gov.py/consultas-test/qr?',
    'qr_prod': 'https://ekuatia.set.gov.py/consultas/qr?',
    'consulta_test': 'https://ekuatia.set.gov.py/consultas-test',
    'consulta_prod': 'https://ekuatia.set.gov.py/consultas',
}


class FePyConfiguracion(models.Model):
    _name = 'fe_py.configuracion'
    _inherit = ['fe_py.mixin.licencia', 'fe_py.mixin.licencia.edicion']
    _description = 'Configuraciones Generales FEPy'
    _rec_name = 'company_id'

    company_id = fields.Many2one(
        'res.company', string='Compañía', required=True,
        default=lambda self: self.env.company, ondelete='cascade', index=True,
    )

    # ------------------------------------------------------------------
    # Habilitación y ambiente
    # ------------------------------------------------------------------
    habilitado = fields.Boolean(
        string='Facturador Electrónico',
        help='Activa el circuito de Facturación Electrónica (SIFEN) para esta '
             'Compañía. No se puede activar sin el Certificado generado y el '
             'IdCSC/CSC completos.',
    )
    ambiente = fields.Selection(
        string='Ambiente FE',
        selection=[
            ('simulado', 'Simulado (sin conexión — pruebas internas)'),
            ('test', 'Test (SIFEN — Ambiente de Pruebas DNIT)'),
            ('produccion', 'Producción (SIFEN)'),
        ],
        default='simulado', required=True,
        help='"Simulado": ninguna conexión sale a la red. "Test"/"Producción": '
             'se conecta de verdad al SIFEN.',
    )

    # ------------------------------------------------------------------
    # Datos del Emisor (van al grupo gEmis del XML)
    # ------------------------------------------------------------------
    tipo_contribuyente = fields.Selection(
        string='FEPy Tipo de Contribuyente',
        selection=[('1', 'Persona Física'), ('2', 'Persona Jurídica')],
        default='2',
        help='Se informa como iTipCont. Es un dato de la empresa emisora.',
    )
    tipo_regimen_id = fields.Many2one(
        'fe_py.tipo_regimen', string='FEPy Tipo de Régimen',
        help='Se informa como cTipReg. Distinto de la Imputación Tributaria '
             'de la localización: acá van los 8 regímenes de la Tabla 1 del Manual '
             '(Turismo, Importador, Exportador, Maquila, Ley 60/90, etc.).',
    )
    actividad_economica_ids = fields.Many2many(
        'fe_py.actividad_economica', string='FEPy Actividades Económicas',
        help='Actividades tal como están registradas ante la DNIT. Se informan '
             'todas en el XML (el grupo admite varias).',
    )

    # ------------------------------------------------------------------
    # Certificado digital
    # ------------------------------------------------------------------
    certificado_file = fields.Binary(string='Certificado (.p12 / .pfx)', attachment=True)
    certificado_filename = fields.Char(string='Nombre del Archivo')
    certificado_password = fields.Char(string='Contraseña del Certificado')
    cert_path = fields.Char(string='Ruta Certificado', readonly=True)
    private_key_path = fields.Char(string='Ruta Clave Privada', readonly=True)
    public_key_path = fields.Char(string='Ruta Clave Pública', readonly=True)
    certificado_vencimiento = fields.Date(string='Vencimiento del Certificado', readonly=True)

    # ------------------------------------------------------------------
    # Código de Seguridad del Contribuyente
    # ------------------------------------------------------------------
    idcsc = fields.Char(string='IdCSC', default=IDCSC_GENERICO)
    csc = fields.Char(string='CSC', default=CSC_GENERICO)

    # ------------------------------------------------------------------
    # Automatización
    # ------------------------------------------------------------------
    envio_automatico = fields.Boolean(
        string='Generar, Firmar y Enviar Automáticamente al Confirmar')
    kude_automatico = fields.Boolean(
        string='Generar KuDE Automáticamente al Aprobarse')
    email_automatico = fields.Boolean(
        string='Enviar Email al Cliente Automáticamente al Aprobarse')
    reintento_automatico = fields.Boolean(
        string='Reintentar Automáticamente Rechazados / Error de Comunicación')

    # ------------------------------------------------------------------
    # Exportación — qué datos del exportador se exigen al Confirmar
    #
    # SIFEN no valida el contenido de dInfoFisc (B006 es texto libre, sin
    # una sola regla en el capítulo 12 del Manual): nunca va a rechazar
    # una factura porque falte uno de estos datos. La exigencia es legal
    # (Decreto N° 10797/2013 art. 20 num. 15) y se controla en
    # fiscalización, así que cada empresa decide cuáles le pide al
    # usuario según su operativa.
    #
    # Tipo de Operación y Condición de Negociación no tienen interruptor:
    # el primero es fijo ("Exportación") y el segundo no puede faltar en
    # una exportación.
    # ------------------------------------------------------------------
    exigir_pais_destino = fields.Boolean(
        string='Exigir País de Destino', default=True)
    exigir_empresa_fletera = fields.Boolean(
        string='Exigir Empresa Fletera o Exportador Nacional', default=True)
    exigir_agente_transporte = fields.Boolean(
        string='Exigir Agente de Transporte', default=True)
    exigir_instrucciones_pago = fields.Boolean(
        string='Exigir Instrucción del Pago', default=False)
    exigir_conocimiento_embarque = fields.Boolean(
        string='Exigir N° de Conocimiento de Embarque', default=False)
    exigir_manifiesto_carga = fields.Boolean(
        string='Exigir N° de Manifiesto Internacional de Carga', default=False)
    exigir_barcaza_remolcador = fields.Boolean(
        string='Exigir N° de Barcaza o Remolcador', default=False)

    # ------------------------------------------------------------------
    # URLs de los servicios de SIFEN
    # ------------------------------------------------------------------
    ws_recibe_test = fields.Char(
        string='WS Recepción DE (Test)', default=URLS_POR_DEFECTO['ws_recibe_test'])
    ws_recibe_prod = fields.Char(
        string='WS Recepción DE (Producción)', default=URLS_POR_DEFECTO['ws_recibe_prod'])
    ws_evento_test = fields.Char(
        string='WS Eventos (Test)', default=URLS_POR_DEFECTO['ws_evento_test'])
    ws_evento_prod = fields.Char(
        string='WS Eventos (Producción)', default=URLS_POR_DEFECTO['ws_evento_prod'])
    qr_test = fields.Char(
        string='URL base del QR (Test)', default=URLS_POR_DEFECTO['qr_test'])
    qr_prod = fields.Char(
        string='URL base del QR (Producción)', default=URLS_POR_DEFECTO['qr_prod'])
    consulta_test = fields.Char(
        string='URL de consulta del KuDE (Test)', default=URLS_POR_DEFECTO['consulta_test'])
    consulta_prod = fields.Char(
        string='URL de consulta del KuDE (Producción)', default=URLS_POR_DEFECTO['consulta_prod'])
    timeout = fields.Integer(string='Tiempo de espera (segundos)', default=30)

    # ------------------------------------------------------------------
    # Valores por defecto del XML
    # ------------------------------------------------------------------
    sistema_facturacion_id = fields.Many2one(
        'fe_py.sistema_facturacion', string='FEPy Sistema de Facturación',
        help='Se informa como dSisFact en todos los documentos.')
    condicion_tipo_cambio_id = fields.Many2one(
        'fe_py.condicion_tipo_cambio', string='FEPy Condición del Tipo de Cambio',
        help='Se informa como dCondTiCam cuando la operación no es en Guaraníes.')
    unidad_medida_id = fields.Many2one(
        'fe_py.unidad_medida', string='FEPy Unidad de Medida por Defecto',
        help='Se usa en las líneas de factura que no tienen producto '
             '(cargadas a mano), donde no hay de dónde tomar la unidad.')
    tipo_documento_asociado_id = fields.Many2one(
        'fe_py.tipo_documento_asociado', string='FEPy Tipo de Documento Asociado',
        help='Se informa como iTipDocAso al referenciar la factura original '
             'desde una Nota de Crédito/Débito.')
    tipo_emision_id = fields.Many2one(
        'fe_py.tipo_emision', string='FEPy Tipo de Emisión por Defecto',
        help='Se informa como iTipEmi. Normalmente "Normal".')


    # ------------------------------------------------------------------
    # Catálogos SIFEN embebidos como pestañas
    #
    # Los catálogos son datos GLOBALES (no dependen de la Compañía), pero
    # se muestran acá para tener toda la parametrización de Facturación
    # Electrónica en una sola pantalla.
    #
    # Se implementan como campos calculados que devuelven todos los
    # registros del catálogo, con un inverso que permite crear, editar y
    # eliminar desde la propia pestaña. No es el patrón habitual de Odoo
    # (lo normal sería un menú por catálogo), pero es lo que permite
    # mantenerlos agrupados sin duplicar los datos por Compañía.
    # ------------------------------------------------------------------
    sistema_facturacion_ids = fields.Many2many(
        'fe_py.sistema_facturacion', string='Sistemas de Facturación',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_emision_ids = fields.Many2many(
        'fe_py.tipo_emision', string='Tipos de Emisión',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_regimen_ids = fields.Many2many(
        'fe_py.tipo_regimen', string='Tipos de Régimen',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_operacion_ids = fields.Many2many(
        'fe_py.tipo_operacion', string='Tipos de Operación',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_transaccion_ids = fields.Many2many(
        'fe_py.tipo_transaccion', string='Tipos de Transacción',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_impuesto_ids = fields.Many2many(
        'fe_py.tipo_impuesto', string='Tipos de Impuesto Afectado',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    indicador_presencia_ids = fields.Many2many(
        'fe_py.indicador_presencia', string='Indicadores de Presencia',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    motivo_emision_ids = fields.Many2many(
        'fe_py.motivo_emision', string='Motivos de Emisión (NC/ND)',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_documento_asociado_ids = fields.Many2many(
        'fe_py.tipo_documento_asociado', string='Tipos de Documento Asociado',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_contribuyente_ids = fields.Many2many(
        'fe_py.tipo_contribuyente_receptor', string='Tipos de Contribuyente (Receptor)',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    condicion_tipo_cambio_ids = fields.Many2many(
        'fe_py.condicion_tipo_cambio', string='Condiciones del Tipo de Cambio',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    afectacion_iva_ids = fields.Many2many(
        'fe_py.afectacion_iva', string='Códigos de Afectación IVA',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    unidad_medida_ids = fields.Many2many(
        'fe_py.unidad_medida', string='Unidades de Medida',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_documento_ids = fields.Many2many(
        'fe_py.tipo_documento', string='Tipos de Documento Electrónico',
        compute='_compute_catalogos', inverse='_inverse_catalogos')
    tipo_identificacion_ids = fields.Many2many(
        'fe_py.tipo_identificacion', string='Tipos de Identificación del Receptor',
        compute='_compute_catalogos', inverse='_inverse_catalogos')

    # Campo del catálogo -> modelo que muestra
    _CATALOGOS_EN_PESTANAS = {
        'sistema_facturacion_ids': 'fe_py.sistema_facturacion',
        'tipo_emision_ids': 'fe_py.tipo_emision',
        'tipo_regimen_ids': 'fe_py.tipo_regimen',
        'tipo_operacion_ids': 'fe_py.tipo_operacion',
        'tipo_transaccion_ids': 'fe_py.tipo_transaccion',
        'tipo_impuesto_ids': 'fe_py.tipo_impuesto',
        'indicador_presencia_ids': 'fe_py.indicador_presencia',
        'motivo_emision_ids': 'fe_py.motivo_emision',
        'tipo_documento_asociado_ids': 'fe_py.tipo_documento_asociado',
        'tipo_contribuyente_ids': 'fe_py.tipo_contribuyente_receptor',
        'condicion_tipo_cambio_ids': 'fe_py.condicion_tipo_cambio',
        'afectacion_iva_ids': 'fe_py.afectacion_iva',
        'unidad_medida_ids': 'fe_py.unidad_medida',
        'tipo_documento_ids': 'fe_py.tipo_documento',
        'tipo_identificacion_ids': 'fe_py.tipo_identificacion',
    }

    @api.depends('company_id')
    def _compute_catalogos(self):
        """Cada pestaña muestra el catálogo completo, incluidos los
        registros archivados, para que se puedan reactivar desde acá."""
        for config in self:
            for campo, modelo in self._CATALOGOS_EN_PESTANAS.items():
                config[campo] = self.env[modelo].with_context(
                    active_test=False).search([])

    def _inverse_catalogos(self):
        """Permite crear, editar y eliminar registros del catálogo desde la
        pestaña. Al quitar una fila, se elimina el registro del catálogo:
        como el campo muestra siempre TODOS los registros, sacar uno de la
        lista solo puede significar que se lo quiere borrar."""
        for config in self:
            for campo, modelo in self._CATALOGOS_EN_PESTANAS.items():
                actuales = self.env[modelo].with_context(active_test=False).search([])
                quitados = actuales - config[campo]
                if quitados:
                    quitados.unlink()

    _company_uniq = models.Constraint(
        'unique(company_id)',
        'Ya existe una Configuración FEPy para esta Compañía.',
    )

    # ------------------------------------------------------------------
    # Acceso desde el resto del módulo
    # ------------------------------------------------------------------
    @api.model
    def _get_config(self, company):
        """Configuración de la Compañía. Si todavía no existe, la crea
        vacía con los valores por defecto de los catálogos.

        Se crea en vez de fallar porque una Compañía nueva (dada de alta
        después de instalar el módulo) no tendría configuración, y un
        error acá cortaría el proceso sin explicar qué falta. Creándola,
        la validación al Confirmar sí puede listar con detalle los datos
        que hay que completar."""
        config = self.sudo().search([('company_id', '=', company.id)], limit=1)
        if not config:
            config = self.sudo()._crear_para_compania(company)
        return config

    @api.model
    def _crear_para_compania(self, company):
        """Crea la configuración de una Compañía con los valores por
        defecto que se pueden deducir de los catálogos ya cargados."""
        vals = {'company_id': company.id}
        for campo, modelo, codigo in (
            ('sistema_facturacion_id', 'fe_py.sistema_facturacion', '1'),
            ('tipo_emision_id', 'fe_py.tipo_emision', '1'),
            ('condicion_tipo_cambio_id', 'fe_py.condicion_tipo_cambio', '1'),
            ('tipo_documento_asociado_id', 'fe_py.tipo_documento_asociado', '1'),
            ('unidad_medida_id', 'fe_py.unidad_medida', '77'),
            ('tipo_regimen_id', 'fe_py.tipo_regimen', '8'),
        ):
            registro = self.env[modelo].sudo().search([('codigo', '=', codigo)], limit=1)
            if registro:
                vals[campo] = registro.id
        _logger.info(
            "FE_Py: Configuración Generales FEPy creada automáticamente para "
            "la Compañía '%s'.", company.name,
        )
        return self.sudo().create(vals)

    def fe_py_get_url(self, servicio):
        """URL del servicio pedido según el ambiente activo. En Simulado se
        devuelven las de Test: no se usan para conectarse (el Simulador no
        sale a la red), pero sí para armar el link del QR del KuDE."""
        self.ensure_one()
        es_prod = self.ambiente == 'produccion'
        mapa = {
            'recibe': self.ws_recibe_prod if es_prod else self.ws_recibe_test,
            'evento': self.ws_evento_prod if es_prod else self.ws_evento_test,
            'qr': self.qr_prod if es_prod else self.qr_test,
            'consulta': self.consulta_prod if es_prod else self.consulta_test,
        }
        return mapa.get(servicio)

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------
    @api.constrains('habilitado', 'cert_path', 'idcsc', 'csc')
    def _check_habilitado(self):
        for config in self:
            if config.habilitado and not (
                config.cert_path and config.idcsc and config.csc
            ):
                raise exceptions.ValidationError(
                    'Para activar "Facturador Electrónico" hay que generar el '
                    'Certificado y completar IdCSC y CSC.'
                )

    @api.onchange('ambiente')
    def _onchange_fe_py_ambiente(self):
        """Pasar a Producción propone activar la Automatización, sin forzarla."""
        if self.ambiente == 'produccion' and not (
            self.envio_automatico or self.kude_automatico
            or self.email_automatico
        ):
            self.envio_automatico = True
            self.kude_automatico = True
            self.email_automatico = True
            return {
                'warning': {
                    'title': 'Ambiente de Producción',
                    'message': (
                        'Se activó automáticamente "Generar, Firmar y Enviar", '
                        '"Generar KuDE" y "Enviar Email" — es una sugerencia '
                        'inicial, podés apagarlos si preferís empezar en manual.'
                    ),
                }
            }

    # ------------------------------------------------------------------
    # Certificado
    # ------------------------------------------------------------------
    def fe_py_generar_certificados(self):
        """Descompone el .p12/.pfx en Certificado y Clave Privada (.pem) y
        los deja escritos en el filesystem del servidor. La Clave Privada
        nunca queda guardada en la base de datos."""
        if pkcs12 is None:
            raise exceptions.UserError(
                'Falta instalar la librería "cryptography" en el servidor '
                'para poder generar los certificados.'
            )
        for config in self:
            if not (config.certificado_file and config.certificado_password):
                raise exceptions.UserError(
                    'Cargue el archivo del Certificado (.p12/.pfx) y su '
                    'Contraseña antes de generar los certificados.'
                )
            try:
                file_data = base64.b64decode(config.certificado_file)
                password = config.certificado_password.encode()
                private_key, certificate, _extra = pkcs12.load_key_and_certificates(
                    file_data, password
                )
                if private_key is None or certificate is None:
                    raise exceptions.UserError(
                        'El archivo no contiene clave privada y/o certificado.'
                    )
            except exceptions.UserError:
                raise
            except Exception as ex:
                raise exceptions.UserError(
                    'No se pudo leer el Certificado: verifique el archivo y la '
                    'Contraseña. Detalle técnico: %s' % ex
                )

            company = config.company_id
            home_directory = os.path.expanduser('~')
            clean_name = re.sub(r'[^a-zA-Z0-9]+', '_', company.name or 'compania').strip('_').lower()
            target_dir = os.path.join(
                home_directory, 'fe_py_certificados', '%s_%s' % (company.id, clean_name)
            )
            os.makedirs(target_dir, exist_ok=True)

            pk_pem = private_key.private_bytes(
                encoding=Encoding.PEM,
                format=PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=NoEncryption(),
            )
            private_key_path = os.path.join(target_dir, 'private_key.pem')
            with open(private_key_path, 'wb') as f:
                f.write(pk_pem)
            os.chmod(private_key_path, 0o600)

            cert_path = os.path.join(target_dir, 'cert.pem')
            with open(cert_path, 'wb') as f:
                f.write(certificate.public_bytes(Encoding.PEM))

            public_key_path = os.path.join(target_dir, 'public_key.pem')
            with open(public_key_path, 'wb') as f:
                f.write(certificate.public_key().public_bytes(
                    encoding=Encoding.PEM, format=PublicFormat.SubjectPublicKeyInfo,
                ))

            vencimiento_dt = getattr(certificate, 'not_valid_after_utc', None) or certificate.not_valid_after
            config.write({
                'cert_path': cert_path,
                'private_key_path': private_key_path,
                'public_key_path': public_key_path,
                'certificado_vencimiento': vencimiento_dt.date(),
            })
        return True


class FePyTipoRegimen(models.Model):
    """cTipReg (D102) — Tabla 1 del Manual Técnico (8 regímenes)."""
    _name = 'fe_py.tipo_regimen'
    _inherit = 'fe_py.catalogo.base'
    _description = 'FEPy Tipo de Régimen'
