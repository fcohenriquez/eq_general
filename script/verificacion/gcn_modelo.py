"""
Traductor de archivos .gcn (modelos estaticos de gEcon) a un sistema de ecuaciones.

Lee el mismo archivo que usa gEcon y, sin recurrir a gEcon ni a R:
  1. expande los conjuntos (indexsets), los bloques indexados y los operadores SUM y PROD;
  2. en los bloques con optimizacion, arma el lagrangiano y deriva las condiciones de
     primer orden respecto de los controles;
  3. resuelve el sistema con Newton, jacobiano analitico y matrices dispersas.

Los nombres siguen la convencion de gEcon en R: X<'prod_Agri','Act_Agri'>[] es
X__prod_Agri__Act_Agri. Los multiplicadores se denominan lam1, lam2, ...

Alcance: modelos estaticos (variables con []), con las secciones controls, objective,
constraints, identities y calibration. No cubre variables con rezagos, expectativas ni
choques estocasticos.
"""
import re

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla
import symengine as se

SECCIONES = ("controls", "objective", "constraints", "identities", "calibration")
FUNCIONES = {"log", "exp", "sqrt"}


class ErrorConvergencia(RuntimeError):
    pass


def _entre_llaves(texto, inicio):
    """Contenido entre la llave que abre en 'inicio' y la que la cierra, y posicion final."""
    nivel = 0
    for k in range(inicio, len(texto)):
        nivel += (texto[k] == "{") - (texto[k] == "}")
        if nivel == 0:
            return texto[inicio + 1:k], k + 1
    raise ValueError("Llaves sin cerrar en el .gcn")


def _cierre_parentesis(texto, inicio):
    nivel = 0
    for k in range(inicio, len(texto)):
        nivel += (texto[k] == "(") - (texto[k] == ")")
        if nivel == 0:
            return k
    raise ValueError("Parentesis sin cerrar: " + texto[inicio:inicio + 80])


class ModeloGcn:
    def __init__(self, ruta):
        with open(ruta, encoding="utf-8") as f:
            texto = re.sub(r"#.*", "", f.read())
        if re.search(r"\w\s*\[\s*-?\d+\s*\]", texto):
            raise NotImplementedError("El .gcn tiene variables con rezagos: solo se admiten modelos estaticos")
        # gEcon rechaza SUM inmediatamente despues de * o / (exige parentesis o incluir el
        # factor dentro de la suma); PROD si se admite en esa posicion.
        m = re.search(r"[*/]\s*SUM\s*<", texto)
        if m:
            # El texto conserva los saltos de linea: el numero coincide con el del .gcn
            raise SyntaxError(f"Linea {texto.count(chr(10), 0, m.end()) + 1}: gEcon no admite SUM "
                              "inmediatamente despues de * o /")
        self.conjuntos, self.variables, self.parametros = {}, set(), set()
        self.ecuaciones = []            # (bloque, expresion = 0)
        self.calibracion = []           # (parametro, expresion = 0)
        self.n_multiplicadores = 0

        cuerpo, fin = _entre_llaves(texto, texto.index("{", texto.index("indexsets")))
        for m in re.finditer(r"(\w+)\s*=\s*\{([^}]*)\}", cuerpo):
            self.conjuntos[m[1]] = re.findall(r"'([^']+)'", m[2])
        resto = texto[fin:]
        for m in re.finditer(r"block\s+(?:<\s*(\w+)\s*::\s*(\w+)\s*>\s*)?(\w+)\s*\{", resto):
            indice, conjunto, nombre = m.groups()
            contenido, _ = _entre_llaves(resto, m.end() - 1)
            for elem in (self.conjuntos[conjunto] if indice else [None]):
                self._bloque(nombre, contenido, {indice: elem} if indice else {})
        self._preparar()

    # ------------------------------------------------------------------ lectura
    def _expandir(self, sentencia, ind):
        """Sentencias con prefijo <i::Conjunto>: una copia por elemento."""
        m = re.match(r"<\s*(\w+)\s*::\s*(\w+)\s*>\s*(.*)", sentencia, re.S)
        if not m:
            return [(sentencia, ind)]
        if m[1] in ind:
            raise ValueError(f"Indice repetido '{m[1]}' en: {sentencia[:80]}")
        return [x for e in self.conjuntos[m[2]] for x in self._expandir(m[3], {**ind, m[1]: e})]

    def _expresion(self, texto, ind):
        # SUM<i::C>( ... ) y PROD<i::C>( ... ), del exterior al interior
        while True:
            m = re.search(r"\b(SUM|PROD)\s*<\s*(\w+)\s*::\s*(\w+)\s*>\s*\(", texto)
            if not m:
                break
            if m[2] in ind:
                raise ValueError(f"Indice repetido '{m[2]}' en: {texto[:80]}")
            fin = _cierre_parentesis(texto, m.end() - 1)
            interior = texto[m.end():fin]
            patron = r"(?<=[<,\s])" + m[2] + r"(?=\s*[,>])"
            partes = ["(" + re.sub(patron, f"'{e}'", interior) + ")" for e in self.conjuntos[m[3]]]
            op = " + " if m[1] == "SUM" else " * "
            texto = texto[:m.start()] + "(" + op.join(partes) + ")" + texto[fin + 1:]

        def nombre_completo(m):
            nombre, indices, es_variable = m.groups()
            if nombre in FUNCIONES and not indices and not es_variable:
                return nombre
            if indices:
                elems = [a.strip() for a in indices[1:-1].split(",")]
                nombre += "".join("__" + (a[1:-1] if a[0] == "'" else ind[a]) for a in elems)
            (self.variables if es_variable else self.parametros).add(nombre)
            return nombre

        texto = re.sub(r"\b([A-Za-z]\w*)(<[^<>=]*>)?(\[\s*\])?", nombre_completo, texto)
        return se.sympify(texto.replace("^", "**").replace("\n", " "))

    def _igualdad(self, sentencia, ind):
        izq, der = sentencia.split("=")
        return self._expresion(izq, ind), self._expresion(der, ind)

    def _bloque(self, nombre, contenido, ind):
        sec = {}
        for m in re.finditer(r"\b(" + "|".join(SECCIONES) + r")\s*\{", contenido):
            sec[m[1]] = [x.strip() for x in _entre_llaves(contenido, m.end() - 1)[0].split(";") if x.strip()]

        if "objective" in sec:
            valor, objetivo = self._igualdad(sec["objective"][0], ind)
            self.ecuaciones.append((nombre, valor - objetivo))
            lagrangiano = objetivo
            for s in sec.get("constraints", []):
                for sent, i2 in self._expandir(s, ind):
                    self.n_multiplicadores += 1
                    lam = f"lam{self.n_multiplicadores}"
                    self.variables.add(lam)
                    izq, der = self._igualdad(sent, i2)
                    self.ecuaciones.append((nombre, izq - der))
                    lagrangiano += se.Symbol(lam) * (der - izq)
            for c in re.split(r",(?![^<]*>)", sec["controls"][0]):
                for sent, i2 in self._expandir(c.strip(), ind):
                    control = self._expresion(sent, i2)
                    self.ecuaciones.append((f"{nombre} (CPO {control})", se.diff(lagrangiano, control)))

        for s in sec.get("identities", []):
            for sent, i2 in self._expandir(s, ind):
                izq, der = self._igualdad(sent, i2)
                self.ecuaciones.append((nombre, izq - der))

        # 'ecuacion -> parametro'. Las asignaciones directas (p. ej. sw_joh = 0) son valores
        # por defecto que la calibracion reemplaza y no se usan aqui.
        for s in sec.get("calibration", []):
            if "->" in s:
                for sent, i2 in self._expandir(s, ind):
                    igualdad, par = sent.split("->")
                    izq, der = self._igualdad(igualdad, i2)
                    self.calibracion.append((str(self._expresion(par, i2)), izq - der))

    # ------------------------------------------------------------------ solucion
    def _preparar(self):
        self.nombres_var = sorted(self.variables)
        self.nombres_par = sorted(self.parametros)
        if len(self.nombres_var) != len(self.ecuaciones):
            raise ValueError(f"Sistema no cuadrado: {len(self.ecuaciones)} ecuaciones y "
                             f"{len(self.nombres_var)} variables")
        pos = {v: i for i, v in enumerate(self.nombres_var)}
        filas, cols, derivadas = [], [], []
        for i, (_, ec) in enumerate(self.ecuaciones):
            for simbolo in ec.free_symbols:
                j = pos.get(str(simbolo))
                if j is not None:
                    filas.append(i)
                    cols.append(j)
                    derivadas.append(se.diff(ec, simbolo))
        args = [se.Symbol(x) for x in self.nombres_var + self.nombres_par]
        self._filas, self._cols = np.array(filas), np.array(cols)
        self._f = se.Lambdify(args, [ec for _, ec in self.ecuaciones], cse=True)
        self._j = se.Lambdify(args, derivadas, cse=True)
        self._c = se.Lambdify(args, [ec for _, ec in self.calibracion], cse=True) if self.calibracion else None

    def _vector(self, valores, nombres, tipo):
        faltan = [k for k in nombres if k not in valores]
        if faltan:
            raise KeyError(f"{tipo} sin valor ({len(faltan)}): {faltan[:8]}")
        return np.array([valores[k] for k in nombres], dtype=float)

    def residuos(self, par, var):
        x = np.r_[self._vector(var, self.nombres_var, "Variables"),
                  self._vector(par, self.nombres_par, "Parametros")]
        return np.asarray(self._f(x), dtype=float).ravel()

    def residuos_calibracion(self, par, var):
        """Residuos de las ecuaciones 'ec -> parametro' del .gcn, por parametro."""
        x = np.r_[self._vector(var, self.nombres_var, "Variables"),
                  self._vector(par, self.nombres_par, "Parametros")]
        return dict(zip([p for p, _ in self.calibracion], np.asarray(self._c(x), dtype=float).ravel()))

    def resolver(self, par, inicial, tol=1e-9, max_iter=60, detalle=False):
        """Newton amortiguado. 'tol' es el maximo residuo absoluto admitido."""
        p = self._vector(par, self.nombres_par, "Parametros")
        x = self._vector(inicial, self.nombres_var, "Variables")
        f = lambda v: np.asarray(self._f(np.r_[v, p]), dtype=float).ravel()
        n, fx = len(x), f(x)
        for k in range(max_iter):
            if np.abs(fx).max() < tol:
                break
            jac = sp.csc_matrix((np.asarray(self._j(np.r_[x, p]), dtype=float).ravel(),
                                 (self._filas, self._cols)), shape=(n, n))
            # Escalamiento por filas y columnas: las variables van de 1e-6 a 1e5
            ef = 1 / np.maximum(abs(jac).max(axis=1).toarray().ravel(), 1e-300)
            ec = np.maximum(np.abs(x), 1e-3)
            paso = ec * spla.spsolve((sp.diags(ef) @ jac @ sp.diags(ec)).tocsc(), -ef * fx)
            a = 1.0
            while True:
                x_n = x + a * paso
                f_n = f(x_n)
                if np.all(np.isfinite(f_n)) and np.linalg.norm(ef * f_n) <= 1.0001 * np.linalg.norm(ef * fx):
                    break
                a /= 2
                if a < 1e-6:
                    raise ErrorConvergencia(f"Newton no reduce el residuo (iteracion {k})")
            avance = np.abs(a * paso / ec).max()
            x, fx = x_n, f_n
            if detalle:
                print(f"   iteracion {k + 1}: max |residuo| = {np.abs(fx).max():.2e}")
            if avance < 1e-13:
                break
        self.max_residuo = float(np.abs(fx).max())
        # La tolerancia absoluta puede quedar bajo la precision de maquina en flujos de 1e5
        if self.max_residuo > max(tol, 1e-6):
            raise ErrorConvergencia(f"Sin convergencia: max |residuo| = {self.max_residuo:.2e}")
        return dict(zip(self.nombres_var, x))
