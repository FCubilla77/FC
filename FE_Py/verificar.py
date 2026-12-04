#!/usr/bin/env python3
"""Verificador de FE_Py — detecta lo que py_compile no ve.

Comprueba, en este orden:
  1. Que todos los archivos de models/ carguen sin error (simula Odoo).
  2. Que los imports internos resuelvan de verdad.
  3. Que el XML esté bien formado.
  4. Que no queden patrones incompatibles con Odoo 19.
  5. Que TODO campo usado en una vista exista en su modelo, resolviendo
     la herencia de modelos abstractos.
  6. Que todo campo/método que use el reporte KuDE exista.
  7. Que el orden de carga de modelos respete las dependencias.
  8. Que ningún método use una variable que no existe.
  9. Que todo campo usado sobre un modelo propio esté declarado.
"""
import ast
import glob
import importlib.util
import os
import re
import sys
import types
import xml.dom.minidom

RAIZ = os.path.dirname(os.path.abspath(__file__))
os.chdir(RAIZ)

errores = []


def _stub_odoo():
    odoo = types.ModuleType('odoo')

    class E(Exception):
        pass

    class exc:
        UserError = E
        ValidationError = E

    class DF:
        def __init__(self, *a, **k):
            pass

    class DateLike(DF):
        @staticmethod
        def now(*a, **k):
            return None

        @staticmethod
        def today(*a, **k):
            return None

        @staticmethod
        def context_today(*a, **k):
            return None

    class FieldsMod:
        def __getattr__(self, n):
            return DF

    fields_mod = FieldsMod()
    fields_mod.Datetime = DateLike
    fields_mod.Date = DateLike

    class _Constraint:
        def __init__(self, *a, **k):
            pass

    class ModelsMod:
        class Model:
            pass

        class AbstractModel:
            pass

        class TransientModel:
            pass
        Constraint = _Constraint

    class ApiMod:
        @staticmethod
        def depends(*a, **k):
            return lambda f: f

        @staticmethod
        def onchange(*a, **k):
            return lambda f: f

        @staticmethod
        def constrains(*a, **k):
            return lambda f: f

        @staticmethod
        def model(f):
            return f

        @staticmethod
        def depends_context(*a, **k):
            return lambda f: f

        @staticmethod
        def model_create_multi(f):
            return f

        @staticmethod
        def autovacuum(f):
            return f

        @staticmethod
        def ondelete(*a, **k):
            return lambda f: f

    odoo.exceptions = exc
    odoo.fields = fields_mod
    odoo.models = ModelsMod
    odoo.api = ApiMod
    odoo.SUPERUSER_ID = 1

    # odoo._ : la función de traducción. En Odoo real acepta el texto y,
    # opcionalmente, los valores de formato — acá alcanza con devolver el
    # texto ya formateado, que es lo único que mira este verificador.
    def _traducir(texto, *args, **kwargs):
        try:
            if kwargs:
                return texto % kwargs
            if args:
                return texto % args
        except Exception:
            pass
        return texto

    odoo._ = _traducir
    sys.modules['odoo'] = odoo
    m = types.ModuleType('odoo.exceptions')
    m.UserError = E
    m.ValidationError = E
    sys.modules['odoo.exceptions'] = m

    # odoo.release y odoo.modules.module: los usa el control de licencia para
    # leer en vivo el número central de versión del manifest.
    rel = types.ModuleType('odoo.release')
    rel.major_version = '19.0'
    odoo.release = rel
    sys.modules['odoo.release'] = rel
    mods = types.ModuleType('odoo.modules')
    modmod = types.ModuleType('odoo.modules.module')

    def _get_manifest(nombre):
        try:
            src = open('__manifest__.py', encoding='utf-8').read()
            man = ast.literal_eval(src[src.index('{'):src.rindex('}') + 1])
        except Exception:
            return {}
        version = str(man.get('version') or '')
        if not version.startswith(rel.major_version + '.'):
            version = '%s.%s' % (rel.major_version, version)   # adapt_version
        man['version'] = version
        return man

    modmod.get_manifest = _get_manifest
    modmod.current_test = None
    mods.module = modmod
    odoo.modules = mods
    sys.modules['odoo.modules'] = mods
    sys.modules['odoo.modules.module'] = modmod


def orden_de_modelos():
    return [x.group(1) for l in open('models/__init__.py')
            for x in [re.match(r'from \. import (\w+)', l.strip())] if x]


def check_carga():
    _stub_odoo()
    pkg = types.ModuleType('models')
    pkg.__path__ = ['models']
    sys.modules['models'] = pkg
    for n in orden_de_modelos():
        try:
            spec = importlib.util.spec_from_file_location('models.' + n, f'models/{n}.py')
            mod = importlib.util.module_from_spec(spec)
            mod.__package__ = 'models'
            sys.modules['models.' + n] = mod
            spec.loader.exec_module(mod)
        except Exception as ex:
            errores.append(f"[carga] {n}.py -> {type(ex).__name__}: {ex}")
    for ruta in ['wizard/account_move_reversal.py', 'hooks.py']:
        try:
            spec = importlib.util.spec_from_file_location('x', ruta)
            mod = importlib.util.module_from_spec(spec)
            mod.__package__ = 'models'
            spec.loader.exec_module(mod)
        except Exception as ex:
            errores.append(f"[carga] {ruta} -> {type(ex).__name__}: {ex}")


def check_imports():
    for path in glob.glob('models/*.py') + glob.glob('wizard/*.py') + ['hooks.py']:
        src = open(path, encoding='utf-8').read()
        carpeta = os.path.dirname(path) or '.'
        for m in re.finditer(r'^from \.(\w+) import ([^\n(]+)$', src, re.M):
            destino = os.path.join(carpeta, m.group(1) + '.py')
            if not os.path.exists(destino):
                errores.append(f"[import] {path}: '{m.group(1)}' no existe")
                continue
            arbol = ast.parse(open(destino, encoding='utf-8').read())
            definidos = set()
            for nodo in arbol.body:
                if isinstance(nodo, (ast.ClassDef, ast.FunctionDef)):
                    definidos.add(nodo.name)
                elif isinstance(nodo, ast.Assign):
                    for t in nodo.targets:
                        if isinstance(t, ast.Name):
                            definidos.add(t.id)
            for nombre in [n.strip() for n in m.group(2).split(',')]:
                if nombre and nombre not in definidos:
                    errores.append(f"[import] {path}: '{nombre}' no está en {m.group(1)}")


def check_xml():
    for f in glob.glob('data/*.xml') + glob.glob('views/*.xml') + \
             glob.glob('report/*.xml') + ['static/description/index.html']:
        try:
            xml.dom.minidom.parse(f)
        except Exception as ex:
            errores.append(f"[xml] {f}: {ex}")


def check_odoo19():
    patron = re.compile(r'<tree|attrs=|states=|group expand=|\.mobile\b|_sql_constraints')
    for f in glob.glob('views/*.xml') + glob.glob('report/*.xml') + glob.glob('models/*.py'):
        for i, linea in enumerate(open(f, encoding='utf-8'), 1):
            if patron.search(linea):
                errores.append(f"[odoo19] {f}:{i} patrón incompatible: {linea.strip()[:70]}")


def relaciones_por_modelo():
    """Mapa modelo -> {campo relacional: modelo destino}, para poder
    validar los sub-listados embebidos contra el modelo correcto y no
    contra el del formulario que los contiene."""
    rel = {}
    for path in glob.glob('models/*.py'):
        src = open(path, encoding='utf-8').read()
        for cm in re.finditer(r"class \w+\([^)]*\):(.*?)(?=\nclass |\Z)", src, re.S):
            cuerpo = cm.group(1)
            mm = re.search(r"_(?:name|inherit)\s*=\s*'([^']+)'", cuerpo)
            if not mm:
                continue
            for fm in re.finditer(
                r"^\s{4}(\w+)\s*=\s*fields\.(?:One2many|Many2many|Many2one)\(\s*\n?\s*'([^']+)'",
                cuerpo, re.M,
            ):
                rel.setdefault(mm.group(1), {})[fm.group(1)] = fm.group(2)
            # related: el destino se deduce del último tramo
            for fm in re.finditer(
                r"^\s{4}(\w+)\s*=\s*fields\.\w+\([^)]*related='([\w.]+)'", cuerpo, re.M | re.S,
            ):
                rel.setdefault(mm.group(1), {})[fm.group(1)] = '__related__'
    return rel


def campos_por_modelo():
    """Campos definidos por FE_Py, resolviendo la herencia de modelos
    abstractos propios (los catálogos heredan de fe_py.catalogo.base)."""
    directos, hereda = {}, {}
    for path in glob.glob('models/*.py'):
        src = open(path, encoding='utf-8').read()
        for cm in re.finditer(r"class \w+\([^)]*\):(.*?)(?=\nclass |\Z)", src, re.S):
            cuerpo = cm.group(1)
            # El modelo es el _name, o el primer elemento del _inherit.
            # _inherit acepta las dos formas: una cadena suelta, o una
            # lista cuando además se suman mixins — por ejemplo
            # _inherit = ['account.move', 'fe_py.mixin.origen'].
            mm = (re.search(r"_name\s*=\s*'([^']+)'", cuerpo)
                  or re.search(r"_inherit\s*=\s*\[?\s*'([^']+)'", cuerpo))
            if not mm:
                continue
            modelo = mm.group(1)
            for fm in re.finditer(r"^\s{4}(\w+)\s*=\s*fields\.", cuerpo, re.M):
                directos.setdefault(modelo, set()).add(fm.group(1))
            base = re.search(r"_inherit\s*=\s*'(fe_py\.catalogo\.base)'", cuerpo)
            if base and re.search(r"_name\s*=\s*'([^']+)'", cuerpo):
                hereda[modelo] = base.group(1)
    for modelo, base in hereda.items():
        directos.setdefault(modelo, set()).update(directos.get(base, set()))
    # Delegación (_inherits): product.product accede a todos los campos de
    # product.template a través de product_tmpl_id, sin declararlos.
    DELEGACION = {'product.product': 'product.template'}
    for hijo, padre in DELEGACION.items():
        if padre in directos:
            directos.setdefault(hijo, set()).update(directos[padre])
    return directos


BASE_ODOO = {'display_name', 'id', 'create_date', 'write_date', 'create_uid',
             'write_uid', 'company_id', 'currency_id', 'active', 'sequence'}


def _validar_bloque(arch, modelo, propios, rel, path, errores):
    """Valida un bloque de vista contra su modelo, entrando en cada
    sub-listado embebido con el modelo que le corresponde."""
    # Sub-listados: <field name="x"> ... <list> ... </list> ... </field>
    for sub in re.finditer(
        r'<field name="(\w+)"[^>]*>\s*<list[^>]*>(.*?)</list>', arch, re.S
    ):
        campo, cuerpo = sub.group(1), sub.group(2)
        destino = rel.get(modelo, {}).get(campo)
        if destino and destino in propios:
            usados = set(re.findall(r'<field name="(\w+)"', cuerpo))
            falta = usados - propios[destino] - BASE_ODOO
            if falta:
                errores.append(
                    f"[vista] {os.path.basename(path)} [{modelo} > {campo} -> {destino}]: {sorted(falta)}"
                )
    # El resto del bloque, sin los sub-listados
    resto = re.sub(r'<field name="\w+"[^>]*>\s*<list[^>]*>.*?</list>\s*</field>', '',
                   arch, flags=re.S)
    resto = re.sub(r'<list[^>]*>.*?</list>', '', resto, flags=re.S)
    usados = set(re.findall(r'<field name="(\w+)"', resto))
    usados |= set(re.findall(r'invisible="[^"]*?\b(\w+)\s*(?:!=|==|not in| in )', resto))
    falta = usados - propios[modelo] - BASE_ODOO
    if falta:
        errores.append(f"[vista] {os.path.basename(path)} [{modelo}]: {sorted(falta)}")


def check_vistas():
    campos = campos_por_modelo()
    rel = relaciones_por_modelo()
    propios = {m: c for m, c in campos.items() if m.startswith('fe_py.')}
    for path in glob.glob('views/*.xml'):
        src = open(path, encoding='utf-8').read()
        for rec in re.finditer(r'<record id="[^"]+" model="ir\.ui\.view">(.*?)</record>', src, re.S):
            b = rec.group(1)
            mm = re.search(r'<field name="model">([^<]+)</field>', b)
            ar = re.search(r'<field name="arch" type="xml">(.*)</field>', b, re.S)
            if not (mm and ar) or mm.group(1) not in propios:
                continue
            _validar_bloque(ar.group(1), mm.group(1), propios, rel, path, errores)


def check_reportes():
    """Campos y métodos que usa el KuDE sobre fe_py.documento_electronico."""
    campos = campos_por_modelo()
    modelo = 'fe_py.documento_electronico'
    disponibles = set(campos.get(modelo, set()))
    for path in glob.glob('models/*.py'):
        src = open(path, encoding='utf-8').read()
        if f"_inherit = '{modelo}'" in src or f"_name = '{modelo}'" in src:
            disponibles |= set(re.findall(r'^\s{4}def (\w+)', src, re.M))
    base = {'move_id', 'partner_id', 'qr_image', 'qr_url', 'cdc', 'estado',
            'tipo_fiscal_id', 'kude_pdf', 'company_id', 'currency_id'}
    for path in glob.glob('report/*.xml'):
        src = open(path, encoding='utf-8').read()
        usados = set(re.findall(r'\bdoc\.(\w+)', src))
        falta = usados - disponibles - base
        if falta:
            errores.append(f"[reporte] {os.path.basename(path)}: {sorted(falta)}")


def check_orden():
    orden = orden_de_modelos()
    define, usa = {}, {}
    for a in orden:
        c = open(f'models/{a}.py', encoding='utf-8').read()
        for n in re.findall(r"_name\s*=\s*'([^']+)'", c):
            define[n] = a
        inh = re.findall(r"_inherit\s*=\s*'([^']+)'", c)
        if inh:
            usa[a] = inh
    for a, ms in usa.items():
        for m in ms:
            if m in define and orden.index(define[m]) > orden.index(a):
                errores.append(f"[orden] {a} hereda '{m}', definido después en {define[m]}")




def check_vistas_externas():
    """Vistas sobre modelos de Odoo/local_py: no conocemos sus campos
    nativos, pero SÍ los que agrega FE_Py. Se verifica que todo campo
    fe_py_* usado exista realmente en ese modelo."""
    campos = campos_por_modelo()
    rel = relaciones_por_modelo()
    for path in glob.glob('views/*.xml'):
        src = open(path, encoding='utf-8').read()
        for rec in re.finditer(r'<record id="[^"]+" model="ir\.ui\.view">(.*?)</record>', src, re.S):
            b = rec.group(1)
            mm = re.search(r'<field name="model">([^<]+)</field>', b)
            ar = re.search(r'<field name="arch" type="xml">(.*)</field>', b, re.S)
            if not (mm and ar) or mm.group(1).startswith('fe_py.'):
                continue
            modelo = mm.group(1)
            propios = campos.get(modelo, set())
            arch = ar.group(1)
            # sub-listados con su comodelo
            for sub in re.finditer(r'<field name="(\w+)"[^>]*>\s*<list[^>]*>(.*?)</list>', arch, re.S):
                destino = rel.get(modelo, {}).get(sub.group(1))
                if destino and destino in campos:
                    usados = {c for c in re.findall(r'<field name="(\w+)"', sub.group(2))
                              if c.startswith('fe_py_')}
                    falta = usados - campos[destino]
                    if falta:
                        errores.append(
                            f"[vista-ext] {os.path.basename(path)} "
                            f"[{modelo} > {sub.group(1)} -> {destino}]: {sorted(falta)}")
            resto = re.sub(r'<field name="\w+"[^>]*>\s*<list[^>]*>.*?</list>\s*</field>', '',
                           arch, flags=re.S)
            usados = {c for c in re.findall(r'<field name="(\w+)"', resto) if c.startswith('fe_py_')}
            usados |= {c for c in re.findall(r'invisible="[^"]*?\b(fe_py_\w+)', resto)}
            falta = usados - propios
            if falta:
                errores.append(f"[vista-ext] {os.path.basename(path)} [{modelo}]: {sorted(falta)}")


def check_botones():
    """Todo botón type=object debe tener su método en algún modelo."""
    metodos = set()
    for p in glob.glob('models/*.py') + glob.glob('wizard/*.py'):
        metodos |= set(re.findall(r'^\s+def (\w+)', open(p, encoding='utf-8').read(), re.M))
    for path in glob.glob('views/*.xml'):
        src = open(path, encoding='utf-8').read()
        for b in re.finditer(r'<button[^>]*name="(\w+)"[^>]*type="object"', src):
            if b.group(1) not in metodos:
                errores.append(f"[boton] {os.path.basename(path)}: método '{b.group(1)}' no existe")
        for b in re.finditer(r'<button[^>]*type="object"[^>]*name="(\w+)"', src):
            if b.group(1) not in metodos:
                errores.append(f"[boton] {os.path.basename(path)}: método '{b.group(1)}' no existe")


def check_datos():
    """Los archivos de datos no deben escribir campos inexistentes."""
    campos = campos_por_modelo()
    for path in glob.glob('data/*.xml'):
        src = open(path, encoding='utf-8').read()
        for rec in re.finditer(r'<record[^>]*model="([\w.]+)"[^>]*>(.*?)</record>', src, re.S):
            modelo, cuerpo = rec.group(1), rec.group(2)
            if modelo not in campos:
                continue
            usados = set(re.findall(r'<field name="(\w+)"', cuerpo))
            if not modelo.startswith('fe_py.'):
                # Modelo ajeno (Odoo/local_py): solo se pueden verificar los
                # campos que agrega FE_Py, los nativos no los conocemos.
                usados = {c for c in usados if c.startswith('fe_py_')}
            falta = usados - campos[modelo] - BASE_ODOO
            if falta:
                errores.append(f"[datos] {os.path.basename(path)} [{modelo}]: {sorted(falta)}")


def check_permisos():
    """Todo modelo propio debe tener permisos, y todo permiso referenciar
    un modelo que exista."""
    definidos = set()
    abstractos = set()
    for p in glob.glob('models/*.py'):
        src = open(p, encoding='utf-8').read()
        definidos |= set(re.findall(r"_name\s*=\s*'(fe_py\.[\w.]+)'", src))
        # Los AbstractModel no tienen tabla y no llevan ir.model.access.
        for bloque in re.split(r'\nclass ', src)[1:]:
            if 'models.AbstractModel' in bloque.split('\n')[0]:
                abstractos |= set(re.findall(r"_name\s*=\s*'(fe_py\.[\w.]+)'", bloque))
    definidos -= abstractos
    csv = open('security/ir.model.access.csv', encoding='utf-8').read()
    con_permiso = set(re.findall(r'model_(fe_py_[\w]+)', csv))
    for m in definidos:
        if m.replace('.', '_') not in con_permiso:
            errores.append(f"[permisos] el modelo '{m}' no tiene permisos definidos")
    for p in con_permiso:
        if p.replace('fe_py_', 'fe_py.', 1).replace('_', '.') not in \
           {m.replace('.', '_').replace('fe_py_', 'fe_py.', 1).replace('_', '.') for m in definidos}:
            esperado = {m.replace('.', '_') for m in definidos}
            if p not in esperado:
                errores.append(f"[permisos] permiso para 'model_{p}', que no corresponde a ningún modelo")


def check_referencias_internas():
    """compute=, related= e inverse_name deben apuntar a algo que exista."""
    campos = campos_por_modelo()
    for path in glob.glob('models/*.py'):
        src = open(path, encoding='utf-8').read()
        metodos = set(re.findall(r'^\s+def (\w+)', src, re.M))
        for cm in re.finditer(r"class \w+\([^)]*\):(.*?)(?=\nclass |\Z)", src, re.S):
            cuerpo = cm.group(1)
            mm = re.search(r"_(?:name|inherit)\s*=\s*'([^']+)'", cuerpo)
            if not mm:
                continue
            for c in re.findall(r"compute='(\w+)'", cuerpo):
                if c not in metodos:
                    errores.append(f"[compute] {os.path.basename(path)}: '{c}' no está definido")
            # related: el primer tramo debe existir en el mismo modelo
            for r in re.findall(r"related='([\w.]+)'", cuerpo):
                primero = r.split('.')[0]
                propios = campos.get(mm.group(1), set())
                if propios and primero not in propios and primero not in BASE_ODOO and \
                   not primero.startswith(('move', 'partner', 'invoice', 'journal', 'property',
                                           'l10n', 'local', 'product', 'uom', 'tax')):
                    errores.append(
                        f"[related] {os.path.basename(path)} [{mm.group(1)}]: "
                        f"'{r}' arranca por '{primero}', que no existe en el modelo")


def check_menus():
    """Todo menuitem con parent local debe apuntar a un menú definido antes."""
    definidos, orden_archivos = {}, []
    manifest = open('__manifest__.py', encoding='utf-8').read()
    for m in re.finditer(r'"(views/[\w.]+\.xml)"', manifest):
        orden_archivos.append(m.group(1))
    for idx, f in enumerate(orden_archivos):
        if not os.path.exists(f):
            errores.append(f"[manifest] '{f}' está en el manifest pero no existe")
            continue
        for m in re.finditer(r'<menuitem\s+id="(\w+)"', open(f, encoding='utf-8').read()):
            definidos.setdefault(m.group(1), idx)
    for idx, f in enumerate(orden_archivos):
        if not os.path.exists(f):
            continue
        src = open(f, encoding='utf-8').read()
        for m in re.finditer(r'<menuitem\s+id="(\w+)"[^>]*?parent="([\w.]+)"', src, re.S):
            padre = m.group(2)
            if '.' in padre:
                continue
            if padre not in definidos:
                errores.append(f"[menu] {f}: parent '{padre}' no está definido en el módulo")
            elif definidos[padre] > idx:
                errores.append(f"[menu] {f}: parent '{padre}' se carga después")


def _nombres_ligados(nodo):
    """Todos los nombres que quedan ligados en cualquier punto de `nodo`.

    Es una sobre-aproximación a propósito (no distingue el alcance de una
    comprensión del de su función): así el control nunca marca algo que
    en realidad existe, al precio de dejar pasar algún caso raro.
    """
    ligados = set()
    for n in ast.walk(nodo):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            ligados.add(n.id)
        elif isinstance(n, ast.arg):
            ligados.add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            ligados.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for alias in n.names:
                ligados.add((alias.asname or alias.name).split('.')[0])
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            ligados.update(n.names)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            ligados.add(n.name)
    return ligados


def check_nombres_no_definidos():
    """Ningún método puede usar una variable que no existe.

    Esto es lo que se le escapa a py_compile: `return tipo_fiscal.codigo`
    compila perfecto y revienta recién cuando un usuario emite una
    factura. Un renombre a medio terminar deja exactamente esa huella.
    """
    import builtins
    integrados = set(dir(builtins)) | {'__file__', '__name__', '__doc__'}
    for path in sorted(glob.glob('models/*.py') + glob.glob('wizard/*.py')
                       + ['hooks.py']):
        if not os.path.exists(path):
            continue
        arbol = ast.parse(open(path, encoding='utf-8').read(), filename=path)
        globales = _nombres_ligados(ast.Module(body=arbol.body, type_ignores=[]))
        for clase in [n for n in ast.walk(arbol) if isinstance(n, ast.ClassDef)]:
            del_cuerpo = _nombres_ligados(clase)
            for metodo in [n for n in clase.body
                           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                conocidos = integrados | globales | del_cuerpo | _nombres_ligados(metodo)
                vistos = set()
                for n in ast.walk(metodo):
                    if (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
                            and n.id not in conocidos
                            and (n.lineno, n.id) not in vistos):
                        vistos.add((n.lineno, n.id))
                        errores.append(
                            f"[nombre] {path}:{n.lineno}: '{n.id}' no está "
                            f"definido en {clase.name}.{metodo.name}()")


# Campos que Odoo pone solo en cualquier modelo propio, más los que
# aportan los mixins de mail que usa FE_Py.
CAMPOS_HEREDADOS_ODOO = BASE_ODOO | {
    'message_ids', 'message_follower_ids', 'message_partner_ids',
    'activity_ids', 'activity_state', 'activity_user_id', 'activity_date_deadline',
    'message_main_attachment_id', 'website_message_ids', 'message_has_error',
    'message_needaction', 'message_is_follower', 'message_attachment_count',
    'has_message', 'rating_ids', '_fields', '_name', '_table', '_description',
}


def check_campos_propios():
    """En un modelo que FE_Py define entero (fe_py.*), todo campo que el
    código use sobre `self` tiene que estar declarado en el módulo.

    Nadie más agrega campos a esos modelos, así que una referencia a un
    campo inexistente —el resto de un renombre, por ejemplo— solo puede
    ser un error. Se controlan los nombres con pinta de campo relacional
    (terminados en _id / _ids), que es donde caen los renombres, y además
    todo lo que se nombre en @api.depends y @api.constrains.
    """
    propios = campos_por_modelo()
    declarados = set()
    for campos in propios.values():
        declarados |= campos
    for path in sorted(glob.glob('models/*.py')):
        src = open(path, encoding='utf-8').read()
        arbol = ast.parse(src, filename=path)
        for clase in [n for n in ast.walk(arbol) if isinstance(n, ast.ClassDef)]:
            cuerpo = ast.get_source_segment(src, clase) or ''
            # Vale tanto la clase que define el modelo (_name) como la que
            # lo extiende desde otro archivo (_inherit): en ambos casos el
            # modelo es de FE_Py y nadie más le agrega campos.
            mm = (re.search(r"_name\s*=\s*'(fe_py\.[^']+)'", cuerpo)
                  or re.search(r"_inherit\s*=\s*'(fe_py\.[^']+)'", cuerpo))
            if not mm:
                continue
            modelo = mm.group(1)
            metodos = {n.name for n in ast.walk(clase)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
            validos = (propios.get(modelo, set()) | declarados | metodos
                       | CAMPOS_HEREDADOS_ODOO)
            # self.<campo_id> / self.<campo_ids>
            for n in ast.walk(clase):
                if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                        and n.value.id == 'self'
                        and re.fullmatch(r'\w+_ids?', n.attr)
                        and n.attr not in validos):
                    errores.append(
                        f"[campo] {path}:{n.lineno}: {modelo} no tiene el campo "
                        f"'{n.attr}' que usa self.{n.attr}")
            # @api.depends('x', 'y.z') y @api.constrains('x')
            for dec in re.finditer(r"@api\.(depends|constrains)\(([^)]*)\)", cuerpo, re.S):
                for campo in re.findall(r"'([\w.]+)'", dec.group(2)):
                    raiz = campo.split('.')[0]
                    if raiz not in validos:
                        errores.append(
                            f"[campo] {path}: {modelo} no tiene el campo '{raiz}' "
                            f"que nombra un @api.{dec.group(1)}")


def check_archivos_manifest():
    """Todo archivo del manifest debe existir, y todo XML debe estar listado."""
    manifest = open('__manifest__.py', encoding='utf-8').read()
    listados = set(re.findall(r'"((?:data|views|report|security)/[\w./]+)"', manifest))
    for f in listados:
        if not os.path.exists(f):
            errores.append(f"[manifest] listado pero no existe: {f}")
    for f in glob.glob('data/*.xml') + glob.glob('views/*.xml') + glob.glob('report/*.xml'):
        if f not in listados:
            errores.append(f"[manifest] existe pero NO está listado: {f}")


if __name__ == '__main__':
    for f in (check_carga, check_imports, check_xml, check_odoo19,
              check_vistas, check_vistas_externas, check_reportes, check_orden,
              check_botones, check_datos, check_permisos,
              check_referencias_internas, check_menus, check_archivos_manifest,
              check_nombres_no_definidos, check_campos_propios):
        f()
    if errores:
        print("PROBLEMAS ENCONTRADOS:\n")
        print('\n'.join('  ' + e for e in errores))
        sys.exit(1)
    print("OK: las 16 verificaciones pasaron sin errores")
