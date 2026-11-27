# -*- coding: utf-8 -*-
from odoo import fields, models
from odoo.exceptions import UserError


class PlanctapyCambiarGrupoWizard(models.TransientModel):
    """Asistente para cambiar el grupo de una cuenta contable.

    En Odoo el grupo de una cuenta no se asigna directamente: lo determina el
    código de la cuenta, según el rango de prefijos (código desde / hasta) de
    cada grupo. Por eso este asistente cambia el código de la cuenta por uno que
    pertenezca al grupo elegido, y verifica con el cálculo nativo de Odoo que la
    cuenta quede efectivamente en ese grupo."""
    _name = 'planctapy.cambiar_grupo.wizard'
    _description = 'Cambiar grupo de una cuenta'

    account_id = fields.Many2one('account.account', string='Cuenta', required=True, readonly=True)
    company_id = fields.Many2one('res.company', string='Compañía', required=True, readonly=True)
    codigo_actual = fields.Char(string='Código actual', readonly=True)
    grupo_actual_id = fields.Many2one('account.group', string='Grupo actual', readonly=True)
    nuevo_group_id = fields.Many2one('account.group', string='Nuevo grupo', required=True)
    prefijo_desde = fields.Char(related='nuevo_group_id.code_prefix_start', string='Prefijo desde')
    prefijo_hasta = fields.Char(related='nuevo_group_id.code_prefix_end', string='Prefijo hasta')
    codigo_nuevo = fields.Char(string='Código nuevo', required=True)

    def action_confirmar(self):
        self.ensure_one()
        cuenta = self.account_id.with_company(self.company_id)
        grupo = self.nuevo_group_id
        nuevo = (self.codigo_nuevo or '').strip()
        if not nuevo:
            raise UserError('Ingrese el código nuevo de la cuenta.')
        if nuevo == (cuenta.code or ''):
            raise UserError('El código nuevo es igual al código actual de la cuenta.')

        # El código debe caer dentro del rango de prefijos del grupo elegido
        # (misma comparación que usa Odoo para asignar el grupo).
        inicio = grupo.code_prefix_start or ''
        fin = grupo.code_prefix_end or inicio
        if not (inicio <= nuevo[:len(inicio)] and fin >= nuevo[:len(fin)]):
            raise UserError(
                'El código %(codigo)s no pertenece al rango del grupo %(grupo)s '
                '(de %(desde)s a %(hasta)s).' % {
                    'codigo': nuevo, 'grupo': grupo.display_name,
                    'desde': inicio, 'hasta': fin})

        # La unicidad del código y los permisos los valida Odoo al escribir.
        cuenta.write({'code': nuevo})

        # Comprobación final con el cálculo nativo: si por la jerarquía de grupos
        # la cuenta cae en otro grupo (por ejemplo, un subgrupo más específico),
        # se cancela todo el cambio.
        cuenta.invalidate_recordset(['code', 'group_id'])
        if cuenta.group_id != grupo:
            raise UserError(
                'Con el código %(codigo)s la cuenta quedaría en el grupo %(real)s y no en %(grupo)s. '
                'Use un código que pertenezca al rango de %(grupo)s y no de un subgrupo.' % {
                    'codigo': nuevo,
                    'real': cuenta.group_id.display_name or 'ninguno',
                    'grupo': grupo.display_name})

        return self.env['planctapy.plan_cuentas'].action_open_report()
