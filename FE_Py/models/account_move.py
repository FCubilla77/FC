# -*- coding: utf-8 -*-
import logging

from odoo import api, exceptions, fields, models

from .fe_py_licencia import fe_py_licencia_verificar


_logger = logging.getLogger(__name__)


# Datos del exportador que exige el Decreto N° 10797/2013 art. 20 num. 15,
# EN EL ORDEN en que la Nota Técnica N° 007 manda informarlos dentro de
# dInfoFisc. El mismo orden se usa en el KuDE, para que el papel y el
# archivo no puedan decir cosas distintas.
#
#   campo    : campo de account.move, o None si el dato no necesita uno
#   etiqueta : texto que encabeza el dato, tanto en dInfoFisc como en el KuDE
#   exigir   : interruptor de fe_py.configuracion que lo vuelve obligatorio
#              al Confirmar; None = se exige siempre en una exportación
FE_PY_EXPORTACION = (
    (None, 'Tipo de Operación', None),                                  # (a)
    ('invoice_incoterm_id', 'Condición de Negociación', None),          # (b)
    ('fe_py_pais_destino_id', 'País de Destino',
     'exigir_pais_destino'),                                            # (c)
    ('fe_py_empresa_fletera_id', 'Empresa Fletera o Exportador Nacional',
     'exigir_empresa_fletera'),                                         # (d)
    ('fe_py_agente_transporte_id', 'Agente de Transporte',
     'exigir_agente_transporte'),                                       # (e)
    ('fe_py_instrucciones_pago', 'Instrucción del Pago',
     'exigir_instrucciones_pago'),                                      # (f)
    ('fe_py_conocimiento_embarque', 'N° de Conocimientos de Embarque',
     'exigir_conocimiento_embarque'),                                   # (g)
    ('fe_py_manifiesto_carga', 'N° de Manifiesto Internacional de Carga',
     'exigir_manifiesto_carga'),                                        # (h)
    ('fe_py_barcaza_remolcador', 'Número de Barcaza o Remolcador',
     'exigir_barcaza_remolcador'),                                      # (i)
)

# (a) es fijo: no hay nada que cargar ni que elegir.
FE_PY_EXPORTACION_TIPO_OPERACION = 'Exportación'

# Largo máximo de dInfoFisc (B006, A 1-3000).
FE_PY_INFO_FISCO_MAX = 3000


class AccountMove(models.Model):
    _inherit = ['account.move', 'fe_py.mixin.origen']

    # ------------------------------------------------------------------
    # Puntero directo al Documento Electrónico (se completa una sola vez,
    # al crearlo en _post — evita tener que buscarlo cada vez que se abre
    # la factura).
    # ------------------------------------------------------------------
    fe_py_documento_id = fields.Many2one(
        'fe_py.documento_electronico', string='Documento Electrónico', copy=False, readonly=True,
    )
    fe_py_es_electronico = fields.Boolean(
        related='journal_id.fe_py_es_electronico', string='Es Electrónico',
    )
    fe_py_es_nc_nd = fields.Boolean(
        string='Es Nota de Crédito/Débito Electrónica', compute='_compute_fe_py_es_nc_nd',
    )
    fe_py_cdc_comprobante_asociado = fields.Char(
        string='CDC del Comprobante Asociado', compute='_compute_fe_py_cdc_comprobante_asociado',
        help='CDC de la Factura Electrónica original que esta Nota de '
             'Crédito referencia (gCamDEAsoc). Vacío si la factura '
             'original todavía no tiene su propio CDC generado.',
    )

    @api.depends('reversed_entry_id', 'reversed_entry_id.fe_py_documento_id.cdc')
    def _compute_fe_py_cdc_comprobante_asociado(self):
        for move in self:
            move.fe_py_cdc_comprobante_asociado = (
                move.reversed_entry_id.fe_py_documento_id.cdc if move.reversed_entry_id else False
            )

    @api.depends('journal_id', 'journal_id.fe_py_tipo_documento_id')
    def _compute_fe_py_es_nc_nd(self):
        # 5 = Nota de crédito electrónica, 6 = Nota de débito electrónica
        for move in self:
            move.fe_py_es_nc_nd = (
                move.journal_id.fe_py_tipo_documento_id.codigo in ('5', '6')
            )

    # -- Campos related, para poder mostrar todo embebido en la pestaña
    #    (Factura/NC/ND de Cliente) sin tener que navegar a otra pantalla.
    fe_py_estado = fields.Selection(related='fe_py_documento_id.estado', string='Estado FE')
    fe_py_cdc = fields.Char(related='fe_py_documento_id.cdc', string='CDC')
    fe_py_xml_generado = fields.Text(related='fe_py_documento_id.xml_generado', string='XML Generado')
    fe_py_xml_firmado = fields.Text(related='fe_py_documento_id.xml_firmado', string='XML Firmado')
    fe_py_codigo_respuesta = fields.Char(related='fe_py_documento_id.codigo_respuesta', string='Código de Respuesta')
    fe_py_mensaje_respuesta = fields.Text(related='fe_py_documento_id.mensaje_respuesta', string='Mensaje de Respuesta')
    fe_py_fecha_envio = fields.Datetime(related='fe_py_documento_id.fecha_envio', string='Fecha de Envío')
    fe_py_fecha_respuesta = fields.Datetime(related='fe_py_documento_id.fecha_respuesta', string='Fecha de Respuesta')
    fe_py_intentos = fields.Integer(related='fe_py_documento_id.intentos', string='Intentos de Envío')
    fe_py_simulado = fields.Boolean(related='fe_py_documento_id.simulado', string='Simulado')
    fe_py_email_enviado = fields.Boolean(related='fe_py_documento_id.email_enviado', string='Email Enviado')
    fe_py_kude_pdf = fields.Binary(related='fe_py_documento_id.kude_pdf', string='KuDE (PDF)')
    fe_py_kude_pdf_filename = fields.Char(related='fe_py_documento_id.kude_pdf_filename')
    fe_py_log_ids = fields.One2many(related='fe_py_documento_id.log_ids', string='Historial de Operaciones')
    fe_py_xml_final = fields.Text(related='fe_py_documento_id.xml_final', string='XML Final (documento fiscal)')
    fe_py_respuesta_sifen_raw = fields.Text(related='fe_py_documento_id.respuesta_sifen_raw', string='Respuesta SIFEN')
    fe_py_protocolo_autorizacion = fields.Char(related='fe_py_documento_id.protocolo_autorizacion', string='Protocolo de Autorización')
    fe_py_simular_resultado = fields.Selection(related='fe_py_documento_id.simular_resultado', string='Resultado a Simular', readonly=False)
    fe_py_simular_codigo_rechazo = fields.Char(related='fe_py_documento_id.simular_codigo_rechazo', string='Código a Simular (Rechazo)', readonly=False)
    fe_py_simular_mensaje_rechazo = fields.Char(related='fe_py_documento_id.simular_mensaje_rechazo', string='Mensaje a Simular (Rechazo)', readonly=False)

    # -- Ambiente y Automatización de la Compañía, para condicionar la
    #    visibilidad de botones y del bloque del Simulador en la pestaña.
    # Se leen directamente de la Configuración FEPy, no a través de la
    # Compañía: en res.company estos campos son un espejo no almacenado, y
    # encadenar dos saltos sobre campos no almacenados es frágil y lento.
    fe_py_configuracion_id = fields.Many2one(
        'fe_py.configuracion', compute='_compute_fe_py_configuracion')
    fe_py_ambiente = fields.Selection(
        related='fe_py_configuracion_id.ambiente', string='Ambiente FE')
    fe_py_envio_automatico = fields.Boolean(
        related='fe_py_configuracion_id.envio_automatico')
    fe_py_kude_automatico = fields.Boolean(
        related='fe_py_configuracion_id.kude_automatico')
    fe_py_email_automatico = fields.Boolean(
        related='fe_py_configuracion_id.email_automatico')

    @api.depends('company_id')
    def _compute_fe_py_configuracion(self):
        Config = self.env['fe_py.configuracion'].sudo()
        cache = {}
        for move in self:
            cid = move.company_id.id
            if cid not in cache:
                cache[cid] = Config.search([('company_id', '=', cid)], limit=1)
            move.fe_py_configuracion_id = cache[cid]

    # ------------------------------------------------------------------
    # Datos de la operación exigidos por SIFEN — viven en el comprobante
    # (no en el Documento Electrónico) porque tienen que poder cargarse
    # ANTES de Confirmar, momento en el que el DE todavía no existe.
    # ------------------------------------------------------------------
    fe_py_tipo_operacion_id = fields.Many2one(
        'fe_py.tipo_operacion', string='FEPy Tipo de Operación',
        compute='_compute_fe_py_tipo_operacion', store=True, readonly=False, copy=False,
        help='Se informa como iTiOpe. B2B = a empresa; B2C = a consumidor '
             'final; B2G = a Organismo del Estado; B2F = al exterior.\n\n'
             'Se propone automáticamente según el Cliente, pero queda '
             'editable. Atención: si el receptor es un Organismo del Estado '
             'registrado en SIFEN, el tipo DEBE ser B2G (Nota Técnica N° 20).',
    )
    fe_py_tipo_transaccion_id = fields.Many2one(
        'fe_py.tipo_transaccion', string='FEPy Tipo de Transacción',
        compute='_compute_fe_py_tipo_transaccion', store=True, readonly=False, copy=False,
        help='Se informa como iTipTra. Se propone según la composición de la '
             'operación (solo bienes, solo servicios o mixta), y queda '
             'editable para los demás casos de la tabla: venta de activo '
             'fijo, donación, anticipo, muestras médicas, etc.',
    )
    fe_py_indicador_presencia_id = fields.Many2one(
        'fe_py.indicador_presencia', string='FEPy Indicador de Presencia',
        compute='_compute_fe_py_datos_del_cliente', store=True, readonly=False, copy=False,
        help='Se informa como iIndPres. Se precarga desde la ficha del '
             'Cliente y queda editable por operación.',
    )
    fe_py_tipo_impuesto_id = fields.Many2one(
        'fe_py.tipo_impuesto', string='FEPy Tipo de Impuesto Afectado',
        compute='_compute_fe_py_datos_del_cliente', store=True, readonly=False, copy=False,
        help='Se informa como iTImp. Se precarga desde la ficha del Cliente.',
    )

    # -- Compras Públicas (gCompPub, E020-E029) — solo B2G ---------------
    fe_py_es_b2g = fields.Boolean(
        related='fe_py_tipo_operacion_id.es_b2g', string='Es B2G',
        help='Auxiliar para mostrar u ocultar el bloque de Compras Públicas.',
    )
    fe_py_venta_directa = fields.Boolean(
        string='FEPy Venta Directa (sin licitación)', copy=False,
        help='Tildar cuando la venta al Organismo del Estado NO pasó por un '
             'proceso de licitación. En ese caso los datos de Compras '
             'Públicas dejan de ser obligatorios.\n\n'
             'El Tipo de Operación sigue siendo B2G igual: SIFEN lo exige '
             'para todo receptor que sea un Organismo del Estado.',
    )
    fe_py_dmodcont = fields.Char(string='FEPy Modalidad del Contrato', copy=False)
    fe_py_dentcont = fields.Integer(string='FEPy Entidad Contratante', copy=False)
    fe_py_danocont = fields.Integer(string='FEPy Año del Contrato', copy=False)
    fe_py_dseccont = fields.Char(string='FEPy Secuencia / N° de Contrato', copy=False)
    fe_py_dfecodcont = fields.Date(string='FEPy Fecha del Código de Contratación', copy=False)
    fe_py_dcodcondncp = fields.Char(
        string='FEPy Código de Contratación DNCP', copy=False,
        help='Opcional (Nota Técnica N° 20). Código proveído por la DNCP.',
    )

    # -- Exportación (dInfoFisc, B006) — solo B2F ------------------------
    #
    # SIFEN todavía NO habilitó la Factura Electrónica de Exportación: el
    # Manual Técnico v150 marca iTiDE=2 como "(Futuro)" y eliminó de su
    # cuerpo el grupo E2 que la describía. Según la Nota Técnica N° 007
    # (01/02/2022), hasta que se defina ese documento la exportación se
    # emite como Factura Electrónica común (iTiDE=1) y los datos del
    # exportador van en dInfoFisc, "en este orden", conforme al Decreto
    # N° 10797/2013 art. 20 num. 15.
    #
    # Dos de los diez datos del Decreto no necesitan campo propio:
    #   (a) Tipo de Operación -> siempre "Exportación"
    #   (b) Condición de Negociación -> invoice_incoterm_id, nativo de Odoo
    # --------------------------------------------------------------------
    fe_py_es_b2f = fields.Boolean(
        related='fe_py_tipo_operacion_id.es_b2f', string='Es B2F',
        help='Auxiliar para mostrar u ocultar el bloque de Exportación.',
    )
    fe_py_pais_destino_id = fields.Many2one(
        'res.country', string='FEPy País de Destino', copy=False,
        compute='_compute_fe_py_pais_destino', store=True, readonly=False,
        help='País al que se envía la mercadería. Se propone el País del '
             'Cliente y queda editable: la mercadería puede ir a un país '
             'distinto del domicilio del comprador.',
    )
    fe_py_empresa_fletera_id = fields.Many2one(
        'res.partner', string='FEPy Empresa Fletera o Exportador Nacional',
        copy=False, ondelete='restrict',
    )
    fe_py_agente_transporte_id = fields.Many2one(
        'res.partner', string='FEPy Agente de Transporte',
        copy=False, ondelete='restrict',
    )
    fe_py_instrucciones_pago = fields.Text(
        string='FEPy Instrucciones de Pago', copy=False,
        help='Beneficiario, Banco, N° de cuenta, Código SWIFT, Cartas de '
             'Crédito u otro.',
    )
    fe_py_conocimiento_embarque = fields.Char(
        string='FEPy N° de Conocimiento de Embarque', copy=False,
        help='Si son varios, separarlos con coma.',
    )
    fe_py_manifiesto_carga = fields.Char(
        string='FEPy N° de Manifiesto Internacional de Carga', copy=False,
        help='Si son varios, separarlos con coma.',
    )
    fe_py_barcaza_remolcador = fields.Text(
        string='FEPy N° de Barcaza o Remolcador', copy=False,
        help='Solo en flete internacional: número de la barcaza o '
             'remolcador, más descripción y cantidad del bien transportado.',
    )
    fe_py_info_fisco = fields.Text(
        string='FEPy Información de Interés del Fisco', copy=False,
        help='Texto libre que se informa como dInfoFisc (B006) y se imprime '
             'en el KuDE.\n\n'
             'En una exportación se agrega al final del bloque que FE_Py '
             'arma solo, y cubre el punto (j) del Decreto ("las demás '
             'informaciones que sean fijadas por la Administración '
             'Tributaria").',
    )

    @api.depends('partner_id', 'partner_id.country_id')
    def _compute_fe_py_pais_destino(self):
        for move in self:
            if not move.fe_py_pais_destino_id:
                move.fe_py_pais_destino_id = move.partner_id.country_id or False

    # -- Crédito por cuotas (gCuotas, E650-E659) -------------------------
    fe_py_condicion_credito = fields.Selection(
        related='invoice_payment_term_id.fe_py_condicion_credito',
        string='FEPy Condición del Crédito', readonly=True,
        help='Viene del Término de Pago. "Plazo" informa dPlazoCre; "Cuota" '
             'exige cargar el detalle de cada cuota.',
    )
    fe_py_cuota_ids = fields.One2many(
        'fe_py.cuota', 'move_id', string='FEPy Cuotas', copy=False,
    )

    @api.depends('partner_id', 'partner_id.fe_py_es_estado',
                 'partner_id.fe_py_es_exterior', 'partner_id.is_company')
    def _compute_fe_py_tipo_operacion(self):
        Tipo = self.env['fe_py.tipo_operacion']
        b2g = Tipo.search([('es_b2g', '=', True)], limit=1)
        b2f = Tipo.search([('es_b2f', '=', True)], limit=1)
        b2b = Tipo.search([('codigo', '=', '1')], limit=1)
        b2c = Tipo.search([('codigo', '=', '2')], limit=1)
        for move in self:
            partner = move.partner_id
            if not partner:
                continue
            if partner.fe_py_es_estado:
                move.fe_py_tipo_operacion_id = b2g
            elif partner.fe_py_es_exterior:
                move.fe_py_tipo_operacion_id = b2f
            elif partner.is_company:
                move.fe_py_tipo_operacion_id = b2b
            else:
                move.fe_py_tipo_operacion_id = b2c

    @api.depends('invoice_line_ids.product_id')
    def _compute_fe_py_tipo_transaccion(self):
        """Propone el Tipo de Transacción según la composición de la
        operación. El catálogo indica qué registro corresponde a cada
        composición, así que si la DNIT cambia los códigos, se ajusta en
        el catálogo y no acá."""
        Tipo = self.env['fe_py.tipo_transaccion']
        por_composicion = {
            comp: Tipo.search([('tipo_producto', '=', comp)], limit=1)
            for comp in ('bienes', 'servicios', 'mixto')
        }
        for move in self:
            lineas = move.invoice_line_ids.filtered(
                lambda l: l.display_type not in ('line_section', 'line_note')
            )
            tipos = set(lineas.mapped('product_id.type'))
            if tipos and tipos <= {'service'}:
                comp = 'servicios'
            elif tipos and 'service' not in tipos:
                comp = 'bienes'
            else:
                comp = 'mixto'
            move.fe_py_tipo_transaccion_id = por_composicion.get(comp)

    @api.depends('partner_id', 'partner_id.fe_py_indicador_presencia_id',
                 'partner_id.fe_py_tipo_impuesto_id')
    def _compute_fe_py_datos_del_cliente(self):
        for move in self:
            partner = move.partner_id
            move.fe_py_indicador_presencia_id = partner.fe_py_indicador_presencia_id if partner else False
            move.fe_py_tipo_impuesto_id = partner.fe_py_tipo_impuesto_id if partner else False

    fe_py_motivo_emision_id = fields.Many2one(
        'fe_py.motivo_emision', string='FEPy Motivo de Emisión', copy=False,
        help='Se informa como iMotEmi. Obligatorio en Nota de Crédito y Nota '
             'de Débito Electrónica — se exige al Confirmar.',
    )

    @api.model
    def _get_suitable_journal_ids(self, move_type, company=False):
        """Agrega a los Diarios que ofrece Odoo los que emiten Notas de
        Crédito y Débito electrónicas, que de otro modo quedarían fuera.
        Se decide por el Tipo de Documento Electrónico propio de FE_Py
        (iTiDE 6 = Nota de débito, 5 = Nota de crédito), sin leer el
        catálogo de ninguna localización.

        Y además SACA los que no corresponden. Odoo ofrece todos los
        Diarios de venta, así que sin este filtro un Diario de Nota de
        Remisión —que es de tipo venta porque lleva su propio timbrado y
        su propia numeración— aparecería para elegir en una factura de
        cliente, y el XML saldría con el iTiDE equivocado.

        Los Diarios sin Tipo de Documento Electrónico, y los marcados
        como "No aplica" (sin código), no se tocan: son los de timbrado
        físico, que administra la localización."""
        journals = super()._get_suitable_journal_ids(move_type, company)
        if move_type in ('out_invoice', 'out_refund'):
            # Factura y Nota de Débito comparten move_type en Odoo; la
            # Nota de Crédito va por out_refund.
            validos = ('1', '6') if move_type == 'out_invoice' else ('5',)
            company_id = (company or self.env.company).id
            extra = self.env['account.journal'].search([
                ('company_id', '=', company_id),
                ('type', '=', 'sale'),
                ('fe_py_tipo_documento_id.codigo', 'in', validos),
            ])
            journals |= extra
            journals = journals.filtered(
                lambda j: not j.fe_py_tipo_documento_id
                or not j.fe_py_tipo_documento_id.codigo
                or j.fe_py_tipo_documento_id.codigo in validos
            )
        return journals

    # ------------------------------------------------------------------
    # Contrato con el Documento Electrónico (fe_py.mixin.origen)
    # ------------------------------------------------------------------
    def _fe_py_datos_de(self):
        """Datos que el Documento Electrónico copia de la factura."""
        self.ensure_one()
        return {
            'company': self.company_id,
            'partner': self.partner_id,
            'journal': self.journal_id,
            'tipo_operacion': self.fe_py_tipo_operacion_id,
            'numero': self.fe_py_nro_documento or self.name or '',
            'etiqueta': self.name or '',
        }

    # ------------------------------------------------------------------
    # dInfoFisc (B006) y el bloque de exportación
    #
    # _fe_py_texto_una_linea() vive en fe_py.mixin.origen, porque la
    # regla del §7.2.4 vale para cualquier documento, no solo la factura.
    # ------------------------------------------------------------------
    def _fe_py_datos_exportacion(self):
        """[(etiqueta, valor)] con los datos del exportador, en el orden
        de la Nota Técnica N° 007.

        Devuelve SIEMPRE las nueve filas, con el valor vacío en las que no
        estén cargadas: el KuDE las imprime todas (igual que el ejemplo de
        la Guía de Pruebas de la DNIT) y dInfoFisc saltea las vacías.
        """
        self.ensure_one()
        filas = []
        for campo, etiqueta, _exigir in FE_PY_EXPORTACION:
            if campo is None:
                valor = FE_PY_EXPORTACION_TIPO_OPERACION
            else:
                dato = self[campo]
                # Many2one (País, Fletera, Agente) -> su nombre; el resto,
                # su texto, siempre en una sola línea.
                valor = dato.display_name if hasattr(dato, '_name') else dato
            filas.append((etiqueta, self._fe_py_texto_una_linea(valor)))
        return filas

    def _fe_py_info_fisco(self):
        """Contenido de dInfoFisc (B006), o False si no hay nada que informar.

        En una exportación arma el bloque del Decreto y le concatena el
        texto libre del usuario; en cualquier otro documento informa solo
        ese texto libre. B006 es opcional (0-1), así que sin contenido el
        elemento no se emite.
        """
        self.ensure_one()
        partes = []
        if self.fe_py_tipo_operacion_id.es_b2f:
            partes = ['%s: %s' % (etiqueta, valor)
                      for etiqueta, valor in self._fe_py_datos_exportacion()
                      if valor]
        libre = self._fe_py_texto_una_linea(self.fe_py_info_fisco)
        if libre:
            partes.append(libre)
        if not partes:
            return False
        return ' | '.join(partes)[:FE_PY_INFO_FISCO_MAX]

    def _fe_py_validar_datos_electronicos(self):
        """Devuelve la lista de datos y configuraciones que faltan para
        poder generar el Documento Electrónico de este comprobante.

        Se ejecuta al CONFIRMAR: si falta algo, la operación queda en
        Borrador y el mensaje indica exactamente qué completar y dónde.
        También se reutiliza al Generar/Regenerar XML, por si algo cambió
        después de confirmar — una sola fuente de verdad, para que
        validación y generación no puedan divergir.
        """
        self.ensure_one()
        company = self.company_id
        partner = self.partner_id
        journal = self.journal_id
        faltantes = []

        Config = self.env['fe_py.configuracion'].sudo()
        config = Config.search([('company_id', '=', company.id)], limit=1)
        if not config:
            return ['Configuración FEPy de la Compañía "%s" (Localización '
                    'Paraguay > Facturación Electrónica Py > Configuraciones '
                    'Generales FEPy)' % company.name]

        # -- Configuración general -------------------------------------
        if not config.cert_path:
            faltantes.append('Certificado digital sin generar (Configuraciones Generales FEPy)')
        if not (config.idcsc and config.csc):
            faltantes.append('IdCSC / CSC (Configuraciones Generales FEPy)')
        if not config.tipo_regimen_id:
            faltantes.append('FEPy Tipo de Régimen (Configuraciones Generales FEPy)')
        if not config.actividad_economica_ids:
            faltantes.append('FEPy Actividades Económicas (Configuraciones Generales FEPy)')
        if not config.sistema_facturacion_id:
            faltantes.append('FEPy Sistema de Facturación (Configuraciones Generales FEPy)')
        if not config.tipo_emision_id:
            faltantes.append('FEPy Tipo de Emisión por Defecto (Configuraciones Generales FEPy)')

        # -- Emisor ----------------------------------------------------
        if not company.vat:
            faltantes.append('RUC de la Compañía (Ajustes > Empresas)')
        for campo, etiqueta in (('street', 'Dirección'), ('state_id', 'Departamento')):
            if not company[campo]:
                faltantes.append('%s de la Compañía (Ajustes > Empresas)' % etiqueta)

        # -- Mapeo de Datos --------------------------------------------
        Mapeo = self.env['fe_py.mapeo']

        # Ciudad: el código (cCiuEmi, D115) es obligatorio y no es nativo
        # de Odoo, así que se exige el dato final —resuelto por el
        # Mapeo— y no el campo de un módulo que FE_Py no declara.
        if not Mapeo._nombre_ciudad(company):
            faltantes.append('Ciudad de la Compañía (Ajustes > Empresas)')
        elif not Mapeo._codigo_ciudad(company):
            faltantes.append(
                'Código SIFEN de la Ciudad "%s" de la Compañía — se toma del '
                'campo indicado en Doc. Electrónicos Py > Mapeo de Datos'
                % Mapeo._nombre_ciudad(company)
            )
        for etiqueta in Mapeo._faltantes():
            faltantes.append(
                'Mapeo de Datos: falta indicar de qué campo sale "%s" '
                '(Doc. Electrónicos Py > Mapeo de Datos)' % etiqueta
            )

        # -- Diario y Timbrado -----------------------------------------
        mapa = Mapeo._mapa()
        if not Mapeo._leer(journal, 'journal_timbrado', mapa):
            faltantes.append('Timbrado (Diario "%s")' % journal.name)
        if not Mapeo._leer(journal, 'journal_inicio_vigencia', mapa):
            faltantes.append('Inicio de Vigencia del Timbrado (Diario "%s")' % journal.name)
        if not Mapeo._leer(self, 'move_nro_documento', mapa):
            faltantes.append('Nro. Documento del comprobante')
        tipo_documento = journal.fe_py_tipo_documento_id
        if not tipo_documento:
            faltantes.append(
                'Tipo de Documento Electrónico del Diario "%s"' % journal.name)
        elif not tipo_documento.codigo:
            faltantes.append(
                'Código SIFEN del Tipo de Documento Electrónico "%s" '
                '(Configuraciones Generales FEPy > Tipos de Documento '
                'Electrónico)' % tipo_documento.name
            )

        # -- Receptor --------------------------------------------------
        tipo_ident = partner.fe_py_tipo_identificacion_id
        if not tipo_ident:
            faltantes.append(
                'Tipo de Identificación SIFEN del Cliente "%s"' % partner.display_name)
        if not partner.vat:
            faltantes.append('RUT / Número de Identificación del Cliente "%s"' % partner.display_name)
        if tipo_ident and not partner.fe_py_es_contribuyente:
            if not tipo_ident.codigo:
                faltantes.append(
                    'Código SIFEN del Tipo de Identificación '
                    '"%s" (Configuraciones Generales FEPy > Tipos de '
                    'Identificación del Receptor)'
                    % tipo_ident.name
                )
            elif tipo_ident.fe_py_itipidrec == '9' and not partner.fe_py_identificacion_texto:
                faltantes.append(
                    'FEPy Descripción de la Identificación del Cliente "%s" '
                    '(obligatoria cuando el tipo se informa como "Otro")' % partner.display_name
                )
        if partner.fe_py_es_contribuyente and not partner.fe_py_tipo_contribuyente_id:
            faltantes.append('FEPy Tipo de Contribuyente del Cliente "%s"' % partner.display_name)
        if not partner.country_id:
            faltantes.append('País del Cliente "%s"' % partner.display_name)
        if not partner.street:
            faltantes.append('Dirección del Cliente "%s"' % partner.display_name)
        # Departamento/Distrito/Ciudad no se informan en operaciones con el
        # exterior (regla D219, confirmada contra XML reales), así que
        # tampoco se exigen en ese caso.
        if not (self.fe_py_tipo_operacion_id and self.fe_py_tipo_operacion_id.es_b2f):
            if not partner.state_id:
                faltantes.append('Departamento del Cliente "%s"' % partner.display_name)
            if not Mapeo._nombre_ciudad(partner):
                faltantes.append('Ciudad del Cliente "%s"' % partner.display_name)
            elif not Mapeo._codigo_ciudad(partner):
                faltantes.append(
                    'Código SIFEN de la Ciudad "%s" del Cliente "%s" — se toma '
                    'del campo indicado en Doc. Electrónicos Py > Mapeo de Datos'
                    % (Mapeo._nombre_ciudad(partner), partner.display_name)
                )

        # -- Datos de la operación -------------------------------------
        if not self.fe_py_tipo_operacion_id:
            faltantes.append('FEPy Tipo de Operación')
        if not self.fe_py_tipo_transaccion_id:
            faltantes.append('FEPy Tipo de Transacción')
        if not self.fe_py_tipo_impuesto_id:
            faltantes.append('FEPy Tipo de Impuesto Afectado')
        if not self.fe_py_indicador_presencia_id:
            faltantes.append('FEPy Indicador de Presencia')

        # -- Moneda ----------------------------------------------------
        if not self.currency_id.fe_py_descripcion:
            faltantes.append(
                'FEPy Descripción de Moneda en "%s" (Contabilidad > Monedas)'
                % self.currency_id.name
            )
        if self.currency_id != company.currency_id and not config.condicion_tipo_cambio_id:
            faltantes.append('FEPy Condición del Tipo de Cambio (Configuraciones Generales FEPy)')

        # -- Condición de la operación ---------------------------------
        term = self.invoice_payment_term_id
        if not term:
            faltantes.append('Términos de Pago (define si la operación es Contado o Crédito)')
        elif term._fe_py_es_credito():
            if term.fe_py_condicion_credito == '2' and not self.fe_py_cuota_ids:
                faltantes.append(
                    'FEPy Cuotas: el Término de Pago "%s" es por Cuota, hay que '
                    'cargar el detalle de cada una' % term.name
                )

        # -- Líneas ----------------------------------------------------
        lineas = self.invoice_line_ids.filtered(
            lambda l: l.display_type not in ('line_section', 'line_note')
        )
        if not lineas:
            faltantes.append('Al menos una línea de producto o servicio')
        impuestos_sin_codigo, productos_sin_unidad = set(), set()
        for line in lineas:
            for tax in line.tax_ids:
                if not tax.fe_py_afectacion_iva_id:
                    impuestos_sin_codigo.add(tax.name)
            if line.product_id:
                if not line.product_id.fe_py_unidad_medida_id:
                    productos_sin_unidad.add(line.product_id.display_name)
            elif not config.unidad_medida_id:
                faltantes.append(
                    'FEPy Unidad de Medida por Defecto (Configuraciones Generales '
                    'FEPy): hay líneas sin producto y no hay unidad de respaldo'
                )
        for nombre in sorted(impuestos_sin_codigo):
            faltantes.append(
                'FEPy Afectación IVA en el impuesto "%s" (Contabilidad > Impuestos)' % nombre
            )
        for nombre in sorted(productos_sin_unidad):
            faltantes.append('FEPy Unidad de Medida en el producto "%s"' % nombre)

        # -- Nota de Crédito / Débito ----------------------------------
        if self.fe_py_es_nc_nd:
            if not self.fe_py_motivo_emision_id:
                faltantes.append('FEPy Motivo de Emisión')
            if not config.tipo_documento_asociado_id:
                faltantes.append(
                    'FEPy Tipo de Documento Asociado (Configuraciones Generales FEPy)'
                )
        if self.move_type == 'out_refund':
            if not self.reversed_entry_id:
                faltantes.append('Comprobante Asociado (factura que se está revirtiendo)')
            else:
                doc = self.reversed_entry_id.fe_py_documento_id
                if not doc or not doc.cdc:
                    faltantes.append(
                        'CDC de la Factura Electrónica asociada: la factura "%s" '
                        'todavía no generó su Documento Electrónico'
                        % self.reversed_entry_id.display_name
                    )

        # -- Número inutilizado ----------------------------------------
        # Un número que ya se inutilizó ante SIFEN no se puede volver a
        # emitir: SIFEN lo rechazaría. Se avisa acá, al confirmar, y con el
        # siguiente número disponible ya calculado, en vez de dejar que el
        # rechazo aparezca recién al enviar.
        numero = self.fe_py_nro_documento
        if numero and self.env['fe_py.documento_anulado'].sudo().search_count([
                ('journal_id', '=', self.journal_id.id), ('numero', '=', numero)]):
            disponible = self.journal_id.fe_py_siguiente_numero_disponible()
            faltantes.append(
                'El número %s fue inutilizado ante SIFEN y no se puede volver '
                'a emitir.%s' % (
                    numero,
                    (' El siguiente disponible para este Diario es %s.' % disponible)
                    if disponible else '')
            )

        # -- Compras Públicas (B2G) ------------------------------------
        if (self.fe_py_tipo_operacion_id and self.fe_py_tipo_operacion_id.es_b2g
                and not self.fe_py_venta_directa):
            for campo, etiqueta in (
                ('fe_py_dmodcont', 'Modalidad del Contrato'),
                ('fe_py_dentcont', 'Entidad Contratante'),
                ('fe_py_danocont', 'Año del Contrato'),
                ('fe_py_dseccont', 'Secuencia / N° de Contrato'),
                ('fe_py_dfecodcont', 'Fecha del Código de Contratación'),
            ):
                if not self[campo]:
                    faltantes.append(
                        'FEPy %s — Compras Públicas es obligatorio en B2G; si no '
                        'hubo licitación, tildar "Venta Directa"' % etiqueta
                    )

        # -- Exportación (B2F) -----------------------------------------
        #
        # SIFEN no valida el contenido de dInfoFisc: B006 es texto libre y
        # no tiene ni una regla en el capítulo 12 del Manual. Nunca va a
        # rechazar la factura porque falte uno de estos datos. La
        # exigencia es legal (Decreto N° 10797/2013), se controla en
        # fiscalización, y por eso cada dato tiene su propio interruptor
        # en Configuraciones Generales FEPy.
        if self.fe_py_tipo_operacion_id and self.fe_py_tipo_operacion_id.es_b2f:
            # Una exportación no está gravada con IVA. Si alguna línea
            # trae impuesto, lo que falta es la Posición Fiscal del
            # Cliente del exterior, que debería dejar todo en exento.
            #
            # Se controla que NO haya impuesto, no qué código de exención
            # se usa: la tabla iAfecIVA (E731) admite "2 = Exonerado
            # (Art. 83 - Ley 125/91)" y "3 = Exento", y el Manual v150 no
            # dice cuál corresponde a exportación porque eliminó todo su
            # contenido sobre el tema. Esa elección queda en la Posición
            # Fiscal, donde el contador la puede ajustar.
            gravadas = self.invoice_line_ids.filtered(
                lambda l: l.display_type not in ('line_section', 'line_note')
                and any(
                    t.fe_py_afectacion_iva_id.proporcion_gravada or t.amount
                    for t in l.tax_ids
                )
            )
            if gravadas:
                nombres = ', '.join('"%s"' % (l.name or '(sin descripción)')
                                    for l in gravadas[:5])
                if len(gravadas) > 5:
                    nombres += ' y %s más' % (len(gravadas) - 5)
                faltantes.append(
                    'El Cliente es del exterior (B2F) y hay líneas con IVA '
                    '(%s): una exportación no está gravada. Asignarle al '
                    'Cliente una Posición Fiscal que deje los impuestos en '
                    'exento, o quitar el impuesto de esas líneas.' % nombres
                )

            for campo, etiqueta, exigir in FE_PY_EXPORTACION:
                if campo is None:
                    continue
                if exigir is not None and not config[exigir]:
                    continue
                if not self[campo]:
                    faltantes.append(
                        '%s — dato del exportador exigido por el Decreto '
                        'N° 10797/2013 (pestaña Facturación Electrónica > '
                        'Exportación)%s' % (
                            etiqueta,
                            '' if exigir is None else
                            '. Se puede dejar de exigir en Configuraciones '
                            'Generales FEPy > Exportación',
                        )
                    )

        return faltantes

    def _post(self, soft=True):
        """Al confirmar Factura/Nota de Crédito/Nota de Débito de Cliente
        con un Tipo Fiscal electrónico, crea automáticamente su Documento
        Electrónico (en Borrador) y lo enlaza directo en fe_py_documento_id.
        No genera nada para comprobantes no electrónicos ni para los que ya
        tengan uno creado.

        Antes de confirmar, valida TODOS los datos necesarios para
        Facturación Electrónica (RUC/dirección de Compañía y Cliente,
        Timbrado del Diario, Motivo de Emisión en NC/ND, etc.) — si falta
        algo, bloquea la Confirmación completa (no llega a postearse nada),
        en vez de dejar que la factura se confirme y recién explote más
        adelante al Generar el XML.

        Si la Compañía tiene "Generar, Firmar y Enviar Automáticamente"
        activo, además encadena esos 3 pasos (y opcionalmente KuDE/email)
        acá mismo — pero un fallo en esa cadena NUNCA hace fallar la
        Confirmación de la factura en sí: el Documento Electrónico
        simplemente queda en el estado que corresponda, listo para
        reintentar a mano."""
        a_validar = self.filtered(
            lambda m: m.move_type in ('out_invoice', 'out_refund') and m.fe_py_es_electronico
        )

        # Sin licencia válida de FE_Py no se emiten Documentos Electrónicos: el
        # comprobante queda en Borrador, igual que cuando faltan datos. Se
        # verifica ANTES de postear para no consumir un número del timbrado
        # electrónico en un comprobante que nunca podría llegar a SIFEN.
        # La facturación por Diarios NO electrónicos no entra en este filtro y
        # por lo tanto no está afectada por la licencia.
        for company in a_validar.mapped('company_id'):
            fe_py_licencia_verificar(self.env, company)

        errores = []
        for move in a_validar:
            faltantes = move._fe_py_validar_datos_electronicos()
            if faltantes:
                errores.append('%s:\n  - %s' % (move.display_name, '\n  - '.join(faltantes)))
        if errores:
            raise exceptions.UserError(
                'No se puede Confirmar: faltan datos o configuraciones de '
                'Facturación Electrónica.\n\nLa operación queda en Borrador. '
                'Completá lo siguiente y volvé a Confirmar:\n\n'
                + '\n\n'.join(errores)
            )

        posted = super()._post(soft=soft)
        electronicos = posted.filtered(
            lambda m: m.move_type in ('out_invoice', 'out_refund')
            and m.journal_id.fe_py_es_electronico
            and not m.fe_py_documento_id
        )
        for move in electronicos:
            doc = self.env['fe_py.documento_electronico'].sudo().search(
                [('move_id', '=', move.id)], limit=1
            ) or self.env['fe_py.documento_electronico'].sudo().create({
                'move_id': move.id,
                'motivo_emision_id': move.fe_py_motivo_emision_id.id,
            })
            move.fe_py_documento_id = doc
            if move.fe_py_configuracion_id.envio_automatico:
                move._fe_py_procesar_automatico(doc)
        return posted

    def _fe_py_procesar_automatico(self, doc):
        """Encadena Generar XML -> Firmar -> Enviar (y opcionalmente KuDE
        y email, según los interruptores de la Compañía), absorbiendo
        cualquier error para no afectar la Confirmación de la factura. Los
        propios action_* ya dejan registro en el Log de Operaciones de
        cada paso — acá solo hace falta no dejar que una excepción se
        propague hacia _post()."""
        self.ensure_one()
        config = self.fe_py_configuracion_id
        try:
            doc.action_generar_xml()
            doc.action_firmar()
            doc.action_enviar()
        except Exception:
            _logger.warning(
                "FE_Py: envío automático interrumpido para %s (comprobante "
                "confirmado igual; revisar el Log de Operaciones para el "
                "detalle del error).", self.display_name, exc_info=True,
            )
            return

        if doc.estado not in ('aprobado', 'aprobado_observacion'):
            return

        if config.kude_automatico:
            try:
                doc.action_generar_kude()
            except Exception:
                _logger.warning(
                    "FE_Py: generación automática de KuDE falló para %s.",
                    self.display_name, exc_info=True,
                )
                return

        if config.email_automatico:
            try:
                doc.action_enviar_email_cliente()
            except Exception:
                _logger.warning(
                    "FE_Py: envío automático de email falló para %s.",
                    self.display_name, exc_info=True,
                )


    # ------------------------------------------------------------------
    # Acciones de la pestaña "Facturación Electrónica" — delegan siempre
    # en el Documento Electrónico real, esto es solo un atajo para no
    # tener que salir de la Factura/NC/ND.
    # ------------------------------------------------------------------
    def _fe_py_get_documento(self):
        self.ensure_one()
        if not self.fe_py_documento_id:
            # Auto-reparación: si el comprobante ya está Confirmado y es
            # electrónico, pero por algún motivo (ej. el Tipo Fiscal se
            # marcó como electrónico DESPUÉS de que este comprobante ya
            # estaba confirmado) nunca se creó el Documento Electrónico,
            # se crea recién ahora en vez de bloquear al usuario pidiendo
            # algo que no puede deshacer (no tiene sentido exigir
            # "restablecer a Borrador y volver a Confirmar" solo para que
            # se dispare la creación).
            if self.state == 'posted' and self.move_type in ('out_invoice', 'out_refund') and self.fe_py_es_electronico:
                doc = self.env['fe_py.documento_electronico'].sudo().search(
                    [('move_id', '=', self.id)], limit=1
                ) or self.env['fe_py.documento_electronico'].sudo().create({'move_id': self.id})
                self.fe_py_documento_id = doc
            else:
                raise exceptions.UserError(
                    'Este comprobante todavía no tiene un Documento Electrónico '
                    'asociado (se genera automáticamente al Confirmar).'
                )
        return self.fe_py_documento_id

    def fe_py_action_generar_xml(self):
        return self._fe_py_get_documento().action_generar_xml()

    def fe_py_action_firmar(self):
        return self._fe_py_get_documento().action_firmar()

    def fe_py_action_enviar(self):
        return self._fe_py_get_documento().action_enviar()

    def fe_py_action_reenviar(self):
        """Reenvío individual "de un clic": regenera el XML (por si se
        corrigió un dato tras un Rechazo), firma y envía, encadenado — es
        lo que el requerimiento original pedía como "reescribir XML y
        reenviar de forma individual"."""
        doc = self._fe_py_get_documento()
        doc.action_generar_xml()
        doc.action_firmar()
        doc.action_enviar()
        return True

    def fe_py_action_generar_kude(self):
        return self._fe_py_get_documento().action_generar_kude()

    def fe_py_action_enviar_email(self):
        return self._fe_py_get_documento().action_enviar_email_cliente()


    # ==================================================================
    # Accesos a los datos que FE_Py no produce
    #
    # Son campos calculados y NO almacenados: no guardan nada, solo leen
    # por el Mapeo de Datos del campo que tenga la localización instalada.
    # Existen para que el XML, el KuDE y los Eventos no tengan que
    # resolver el mapeo cada uno por su cuenta.
    # ==================================================================
    fe_py_nro_documento = fields.Char(
        string='FEPy Nro. Documento', compute='_compute_fe_py_datos_mapeados',
        help='Número fiscal del comprobante, leído del campo indicado en el '
             'Mapeo de Datos. En los Diarios electrónicos lo asigna FE_Py; '
             'en los demás, la localización.',
    )
    fe_py_timbrado = fields.Integer(
        string='FEPy Timbrado', compute='_compute_fe_py_datos_mapeados')
    fe_py_inicio_vigencia = fields.Date(
        string='FEPy Inicio de Vigencia del Timbrado',
        compute='_compute_fe_py_datos_mapeados')

    @api.depends('journal_id')
    def _compute_fe_py_datos_mapeados(self):
        Mapeo = self.env['fe_py.mapeo']
        mapa = Mapeo._mapa()
        for move in self:
            move.fe_py_nro_documento = Mapeo._leer(move, 'move_nro_documento', mapa) or False
            timbrado = Mapeo._leer(move.journal_id, 'journal_timbrado', mapa)
            move.fe_py_timbrado = int(timbrado) if timbrado else 0
            move.fe_py_inicio_vigencia = Mapeo._leer(
                move.journal_id, 'journal_inicio_vigencia', mapa) or False

    # ==================================================================
    # Numeración de los comprobantes electrónicos
    #
    # FE_Py numera SOLO los Diarios que emiten Documentos Electrónicos, y
    # escribe el resultado en el mismo campo que usa la localización — el
    # que indica el Mapeo de Datos. Así hay un único número por
    # comprobante, y los informes de la localización (Marangatu, Libro IVA)
    # siguen leyendo lo mismo de siempre.
    #
    # La localización tiene que dejar de numerar los Diarios electrónicos.
    # Si igual lo hace, acá se detecta y se avisa en vez de pisar en
    # silencio: dos módulos numerando el mismo comprobante es un error de
    # configuración, no algo que convenga resolver por orden de ejecución.
    # ==================================================================
    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        moves._fe_py_asignar_numero(avisar_conflicto=True)
        return moves

    def write(self, vals):
        """Al cambiar de Diario en un borrador ya guardado hay que volver a
        numerar: la localización limpia el número cuando el Diario nuevo es
        electrónico (no es suyo), y si FE_Py solo numerara en create(), ese
        comprobante quedaría sin número para siempre y no se podría
        confirmar."""
        res = super().write(vals)
        if 'journal_id' in vals and not self.env.context.get('fe_py_asignando_numero'):
            self.filtered(lambda m: m.state == 'draft')._fe_py_asignar_numero()
        return res

    def _fe_py_asignar_numero(self, avisar_conflicto=False):
        # Durante la instalación o actualización del módulo el registro
        # todavía no está listo y el Mapeo puede no existir: no es momento
        # de numerar nada.
        if not self.env.registry.ready:
            return
        Mapeo = self.env['fe_py.mapeo']
        campo = Mapeo._mapa().get('move_nro_documento')
        if not campo:
            return
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund'):
                continue
            if not move.journal_id.fe_py_es_electronico:
                continue
            if campo not in move._fields:
                continue
            actual = move[campo]
            if actual:
                # Otro módulo ya numeró este comprobante electrónico. Solo se
                # avisa al crearlo: en un write posterior el número ya
                # asignado es el correcto y volver a compararlo daría un
                # falso positivo.
                esperado = (move.journal_id.fe_py_siguiente_numero_disponible()
                            if avisar_conflicto else False)
                if esperado and actual != esperado:
                    _logger.warning(
                        "FE_Py: el comprobante del Diario '%s' ya tenía el número %s "
                        "asignado por otro módulo; FE_Py habría asignado %s. "
                        "Revise que la localización no numere los Diarios "
                        "electrónicos.", move.journal_id.name, actual, esperado)
                    move.message_post(body=(
                        'Atención: este comprobante electrónico ya tenía el número '
                        '<b>%s</b> asignado por otro módulo. FE_Py habría asignado '
                        '<b>%s</b>. Dos módulos numerando el mismo Diario es un '
                        'error de configuración: la localización no debería numerar '
                        'los Diarios electrónicos.' % (actual, esperado)))
                continue
            numero = move.journal_id.fe_py_siguiente_numero_disponible()
            if numero:
                # El contexto evita que este write vuelva a entrar acá.
                move.with_context(fe_py_asignando_numero=True)[campo] = numero

    # ==================================================================
    # Montos por tasa de IVA
    # ==================================================================
    def _fe_py_montos_por_tasa(self):
        """Totales del comprobante agrupados por tasa de IVA.

        Devuelve {'10': x, '5': y, 'exento': z}, con los importes CON
        impuesto incluido. Clasifica por el Código de Afectación IVA del
        impuesto —que es un dato propio de FE_Py— y, si la línea no lo
        tiene cargado, cae en la tasa del impuesto. Usa solo campos
        nativos de Odoo: no depende de ninguna localización.
        """
        self.ensure_one()
        montos = {'10': 0.0, '5': 0.0, 'exento': 0.0}
        for linea in self.invoice_line_ids:
            if linea.display_type in ('line_section', 'line_note'):
                continue
            impuesto = linea.tax_ids[:1]
            afectacion = impuesto.fe_py_afectacion_iva_id if impuesto else False
            # Exento / Exonerado: proporción gravada 0, o sin impuesto.
            if not impuesto or (afectacion and not afectacion.proporcion_gravada):
                montos['exento'] += linea.price_total
                continue
            tasa = impuesto.amount or 0.0
            if tasa >= 9.5:
                montos['10'] += linea.price_total
            elif tasa >= 4.5:
                montos['5'] += linea.price_total
            else:
                montos['exento'] += linea.price_total
        return montos
