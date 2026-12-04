# -*- coding: utf-8 -*-

from odoo import api, fields, models, exceptions


class FePyDocumentoElectronico(models.Model):
    _name = 'fe_py.documento_electronico'
    _description = 'Documento Electrónico (SIFEN)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    # display_name no se almacena, así que estos depends solo gobiernan
    # cuándo se recalcula en caché. Un módulo que agregue otro origen los
    # vuelve a declarar incluyendo los suyos.
    @api.depends('move_id', 'move_id.name', 'partner_id')
    def _compute_display_name(self):
        for doc in self:
            datos = doc._fe_py_datos_origen()
            nro = datos.get('numero') or str(doc.id)
            cliente = doc.partner_id.name or ''
            etiqueta = datos.get('etiqueta') or ''
            doc.display_name = '%s - %s (%s)' % (nro, cliente, etiqueta)

    # ------------------------------------------------------------------
    # El registro que origina el Documento Electrónico
    #
    # Hasta la 018 era siempre una factura. Con la Nota de Remisión deja
    # de serlo: el Manual le prohíbe informar precios, totales, IVA y
    # moneda (las cuatro reglas dicen "No informar si C002 = 7"), así que
    # un documento sin importes no puede ser un asiento contable.
    #
    # Por eso move_id pasa a opcional y los datos que antes venían por
    # `related` ahora los pide el mixin fe_py.mixin.origen a quien sea el
    # origen. Un módulo que agregue otro tipo de documento extiende
    # _fe_py_origen() y vuelve a declarar _compute_fe_py_datos_origen con
    # los @api.depends completos — ver fe_py_mixin_origen.py.
    #
    # La constraint unique(move_id) sigue valiendo: PostgreSQL permite
    # varios NULL en un índice único, así que los documentos de otro
    # origen no chocan entre sí.
    # ------------------------------------------------------------------
    move_id = fields.Many2one(
        'account.move', string='Comprobante',
        ondelete='cascade', copy=False, index=True,
    )

    def _fe_py_origen(self):
        """Registro que origina este Documento Electrónico."""
        self.ensure_one()
        return self.move_id

    def _fe_py_datos_origen(self):
        """Datos del origen, o un diccionario vacío si todavía no tiene."""
        self.ensure_one()
        origen = self._fe_py_origen()
        if not origen:
            return {}
        return origen._fe_py_datos_de()

    company_id = fields.Many2one(
        'res.company', string='Compañía', index=True,
        compute='_compute_fe_py_datos_origen', store=True, readonly=True,
    )
    partner_id = fields.Many2one(
        'res.partner', string='Cliente', index=True,
        compute='_compute_fe_py_datos_origen', store=True, readonly=True,
    )
    journal_id = fields.Many2one(
        'account.journal', string='Diario', index=True,
        compute='_compute_fe_py_datos_origen', store=True, readonly=True,
    )
    tipo_operacion_id = fields.Many2one(
        'fe_py.tipo_operacion', string='Tipo de Operación',
        compute='_compute_fe_py_datos_origen', store=True, readonly=True,
        help='Se informa como iTiOpe. Vive en el origen, porque tiene que '
             'poder cargarse antes de Confirmar.',
    )
    tipo_documento_id = fields.Many2one(
        related='journal_id.fe_py_tipo_documento_id',
        string='Tipo de Documento Electrónico', store=True, readonly=True,
    )
    ambiente = fields.Selection(
        related='company_id.fe_py_configuracion_id.ambiente',
        string='Ambiente FE',
    )

    @api.depends('move_id')
    def _compute_fe_py_datos_origen(self):
        for doc in self:
            datos = doc._fe_py_datos_origen()
            doc.company_id = datos.get('company') or False
            doc.partner_id = datos.get('partner') or False
            doc.journal_id = datos.get('journal') or False
            doc.tipo_operacion_id = datos.get('tipo_operacion') or False

    # ------------------------------------------------------------------
    # Estado del ciclo de vida SIFEN. El paso a cada estado lo controla la
    # lógica de negocio de las fases siguientes (generación, firma,
    # envío) — acá solo se define el campo y sus valores posibles.
    # ------------------------------------------------------------------
    estado = fields.Selection(
        string='Estado SIFEN',
        selection=[
            ('borrador', 'Borrador'),
            ('xml_generado', 'XML Generado'),
            ('firmado', 'Firmado'),
            ('enviado', 'Enviado'),
            ('aprobado', 'Aprobado'),
            ('aprobado_observacion', 'Aprobado con Observación'),
            ('rechazado', 'Rechazado'),
            ('error_comunicacion', 'Error de Comunicación'),
            ('cancelado', 'Cancelado'),
            ('inutilizado', 'Inutilizado'),
        ],
        default='borrador', copy=False, index=True, tracking=True,
    )

    # -- Identificación del Documento Electrónico ------------------------
    cdc = fields.Char(string='CDC', size=44, copy=False, index=True)
    codigo_seguridad = fields.Char(string='Código de Seguridad', size=9, copy=False)
    digito_verificador_cdc = fields.Char(string='DV del CDC', size=1, copy=False)
    tipo_emision_id = fields.Many2one(
        'fe_py.tipo_emision', string='Tipo de Emisión', copy=False,
        help='Se informa como iTipEmi. Se toma del valor por defecto de la '
             'Configuración FEPy al crear el documento.',
    )
    version_formato = fields.Char(string='Versión de Formato', default='150', copy=False)

    motivo_emision_id = fields.Many2one(
        'fe_py.motivo_emision', string='Motivo de Emisión', copy=False,
        help='Se informa como iMotEmi. Obligatorio en Nota de Crédito/Débito.',
    )

    # -- Simulador SIFEN (Ambiente = Simulado) ---------------------------
    simular_resultado = fields.Selection(
        string='Resultado a Simular',
        selection=[
            ('aprobado', 'Aprobado'),
            ('aprobado_observacion', 'Aprobado con Observación'),
            ('rechazado', 'Rechazado'),
            ('error_comunicacion', 'Error de Comunicación'),
        ],
        default='aprobado',
        help='Solo tiene efecto cuando la Compañía tiene Ambiente = '
             'Simulado. Define qué respuesta va a generar el Simulador '
             'SIFEN interno la próxima vez que se use "Enviar" sobre este '
             'documento — permite probar todos los estados sin conexión real.',
    )
    simular_codigo_rechazo = fields.Char(
        string='Código a Simular (Rechazo)', default='0160',
        help='Solo se usa si "Resultado a Simular" = Rechazado.',
    )
    simular_mensaje_rechazo = fields.Char(
        string='Mensaje a Simular (Rechazo)', default='XML malformado',
        help='Solo se usa si "Resultado a Simular" = Rechazado.',
    )

    # -- Contenido: XML y respuesta de SIFEN ------------------------------
    xml_generado = fields.Text(string='XML Generado', copy=False)
    xml_firmado = fields.Text(string='XML Firmado', copy=False)
    xml_respuesta = fields.Text(string='XML de Respuesta SIFEN', copy=False)
    codigo_respuesta = fields.Char(string='Código de Respuesta', copy=False)
    mensaje_respuesta = fields.Text(string='Mensaje de Respuesta', copy=False)

    # -- KuDE (representación gráfica) ------------------------------------
    kude_pdf = fields.Binary(string='KuDE (PDF)', copy=False, attachment=True)
    kude_pdf_filename = fields.Char(string='Nombre archivo KuDE', copy=False)
    qr_url = fields.Char(string='URL del QR', copy=False)

    # -- Trazabilidad de fechas e intentos ---------------------------------
    fecha_generacion = fields.Datetime(string='Fecha de Generación', copy=False)
    fecha_envio = fields.Datetime(string='Fecha de Envío', copy=False)
    fecha_respuesta = fields.Datetime(string='Fecha de Respuesta', copy=False)
    intentos = fields.Integer(string='Intentos de Envío', default=0, copy=False)
    simulado = fields.Boolean(
        string='Generado en Modo Simulado',
        help='Indica si el último envío se procesó con el Simulador SIFEN '
             '(Ambiente = Simulado) en vez de una respuesta real de la DNIT.',
    )

    log_ids = fields.One2many(
        'fe_py.documento_electronico.log', 'documento_id', string='Historial de Operaciones',
    )
    evento_ids = fields.One2many(
        'fe_py.evento', 'documento_id', string='Eventos',
    )

    _move_uniq = models.Constraint(
        'unique(move_id)',
        'Ya existe un Documento Electrónico para este comprobante.',
    )

    @api.constrains('move_id')
    def _check_fe_py_tiene_origen(self):
        """Un Documento Electrónico sin origen no tiene de dónde sacar
        Compañía, Cliente ni Diario, y no se puede armar.

        Reemplaza al required del move_id, que se quitó para que la Nota
        de Remisión pueda existir. Un módulo que agregue otro origen
        vuelve a declarar este control con sus propios campos.
        """
        for doc in self:
            if not doc._fe_py_origen():
                raise exceptions.ValidationError(
                    'Un Documento Electrónico necesita el registro que lo '
                    'origina (el Comprobante, o el documento del módulo que '
                    'corresponda).'
                )

    def unlink(self):
        raise exceptions.UserError(
            'Un Documento Electrónico no puede eliminarse: es un registro de '
            'auditoría fiscal. Si el comprobante contable se anula/revierte, '
            'el Documento Electrónico debe pasar por el evento correspondiente '
            '(Cancelación/Inutilización), no borrarse.'
        )
