import json
import math
import os
import re
import tkinter as tk
import unicodedata
from collections import namedtuple
from tkinter import filedialog, messagebox, ttk

TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<num>\d+(?:\.\d+)?)
      | (?P<op>[+\-*/%^(),])
      | (?P<name>[A-Za-z_áéíóúñÁÉÍÓÚÑ][A-Za-z0-9_áéíóúñÁÉÍÓÚÑ]*)
      | (?P<unknown>\S)
    )
    """,
    re.VERBOSE,
)

FUNCS = {
    "abs": abs,
    "sqrt": math.sqrt,
    "raiz": math.sqrt,
    "sin": math.sin,
    "sen": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "log": math.log10,
    "ln": math.log,
    "exp": math.exp,
    "floor": math.floor,
    "ceil": math.ceil,
    "round": round,
}

CONSTS = {
    "pi": math.pi,
    "e": math.e,
}

NAME_RE = r"[A-Za-z_áéíóúñÁÉÍÓÚÑ][A-Za-z0-9_áéíóúñÁÉÍÓÚÑ]*"

Formula = namedtuple("Formula", ["kind", "params", "body"])


class UserFunction:
    def __init__(self, name, params, body):
        self.name = name
        self.params = params
        self.body = body
        self.env = None

    def bind(self, env):
        self.env = env
        return self

    def __call__(self, *args):
        if self.env is None:
            raise NameError(f"Error: la función '{self.name}' no está definida")
        if len(args) != len(self.params):
            raise ValueError(
                f"Error: '{self.name}' espera {len(self.params)} argumento(s), recibió {len(args)}"
            )
        local_env = dict(self.env)
        local_env.update(zip(self.params, args))
        return eval_formula(self.body, local_env)


class Parser:
    def __init__(self, tokens, env):
        self.tokens = tokens
        self.env = env
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def next(self):
        tok = self.peek()
        self.pos += 1
        return tok

    def parse(self):
        value = self.expr()
        if self.peek() is not None:
            raise ValueError(f"Error: token inesperado '{self.peek()['text']}'")
        return value

    def expr(self):
        value = self.term()
        while True:
            op = self.peek()
            if op and op["kind"] == "op" and op["text"] in "+-":
                self.next()
                right = self.term()
                value = value + right if op["text"] == "+" else value - right
            else:
                return value

    def term(self):
        value = self.factor()
        while True:
            op = self.peek()
            if op and op["kind"] == "op" and op["text"] in "*/%":
                self.next()
                right = self.factor()
                if op["text"] == "*":
                    value = value * right
                elif op["text"] == "/":
                    if right == 0:
                        raise ZeroDivisionError("Error: división entre cero")
                    value = value / right
                else:
                    value = value % right
            else:
                return value

    def factor(self):
        tok = self.peek()
        if tok is None:
            raise ValueError("Error: expresión incompleta")
        if tok["kind"] == "op" and tok["text"] == "-":
            self.next()
            return -self.factor()
        base = self.power()
        if self.peek() and self.peek()["kind"] == "op" and self.peek()["text"] == "%" and not self.peek()["space_before"]:
            self.next()
            base = base / 100
        return base

    def power(self):
        base = self.unary()
        op = self.peek()
        if op and op["kind"] == "op" and op["text"] == "^":
            self.next()
            return base ** self.power()
        return base

    def unary(self):
        tok = self.next()
        if tok is None:
            raise ValueError("Error: expresión incompleta")
        if tok["kind"] == "num":
            return float(tok["text"])
        if tok["kind"] == "op" and tok["text"] == "(":
            value = self.expr()
            closing = self.next()
            if not closing or closing["kind"] != "op" or closing["text"] != ")":
                raise ValueError("Error: falta paréntesis de cierre ')'")
            return value
        if tok["kind"] == "name":
            text = tok["text"]
            if text in self.env:
                value = self.env[text]
                if self.peek() and self.peek()["kind"] == "op" and self.peek()["text"] == "(":
                    if isinstance(value, UserFunction):
                        self.next()
                        return value(*self.parse_args(text))
                    raise ValueError(f"Error: '{text}' no es una función")
                return value
            if text in CONSTS:
                return CONSTS[text]
            if text in FUNCS:
                opening = self.next()
                if not opening or opening["kind"] != "op" or opening["text"] != "(":
                    raise ValueError(f"Error: falta '(' después de '{text}'")
                args = self.parse_args(text)
                try:
                    return FUNCS[text](*args)
                except TypeError:
                    raise ValueError(f"Error: número de argumentos inválido para '{text}'")
            raise NameError(f"Error: variable '{text}' no definida")
        raise ValueError(f"Error: token inesperado '{tok['text']}'")

    def parse_args(self, name):
        args = []
        if self.peek() and not (
            self.peek()["kind"] == "op" and self.peek()["text"] == ")"
        ):
            args.append(self.expr())
            while self.peek() and self.peek()["kind"] == "op" and self.peek()["text"] == ",":
                self.next()
                args.append(self.expr())
        closing = self.next()
        if not closing or closing["kind"] != "op" or closing["text"] != ")":
            raise ValueError(f"Error: falta ')' en la función '{name}'")
        return args


def tokenize(text):
    tokens = []
    for match in TOKEN_RE.finditer(text):
        if match.group("unknown"):
            raise ValueError(f"Error: carácter inválido '{match.group('unknown')}'")
        if match.group("num"):
            kind, value = "num", match.group("num")
        elif match.group("op"):
            kind, value = "op", match.group("op")
        else:
            kind, value = "name", match.group("name")
        space_before = bool(match.group(0) and match.group(0)[0].isspace())
        tokens.append({"kind": kind, "text": value, "space_before": space_before})
    return tokens


def parse_formula(line):
    line = line.strip()
    if not line:
        return None
    if "=" not in line:
        raise ValueError("Error: falta '=' en la definición")
    name, _, rhs = line.partition("=")
    name = name.strip()
    if not re.fullmatch(NAME_RE, name):
        raise ValueError(f"Error: nombre inválido '{name}'")
    if name in FUNCS or name in CONSTS:
        raise ValueError(f"Error: '{name}' es un nombre reservado")
    rhs = rhs.strip()
    if not rhs:
        raise ValueError(f"Error: falta la fórmula de '{name}'")
    if re.match(r"lambda(?:\s|:|$)", rhs, re.IGNORECASE):
        rest = rhs[len("lambda"):].strip()
        if ":" not in rest:
            raise ValueError(f"Error: falta ':' en el lambda de '{name}'")
        params_str, _, body = rest.partition(":")
        body = body.strip()
        if not body:
            raise ValueError(f"Error: falta la fórmula de '{name}'")
        params = [p.strip() for p in params_str.split(",") if p.strip()]
        for param in params:
            if not re.fullmatch(NAME_RE, param):
                raise ValueError(f"Error: parámetro inválido '{param}'")
        if len(set(params)) != len(params):
            raise ValueError(f"Error: parámetros duplicados en '{name}'")
        return name, Formula("func", params, body)
    return name, Formula("var", [], rhs)


def find_dependencies(body):
    deps = set()
    for match in re.finditer(NAME_RE, body):
        name = match.group(0)
        if name not in FUNCS and name not in CONSTS:
            deps.add(name)
    return deps


def name_is_called(body, name):
    return re.search(r"\b" + re.escape(name) + r"\s*\(", body) is not None


def find_implicit_params(body):
    params = []
    for match in re.finditer(NAME_RE, body):
        name = match.group(0)
        if name in FUNCS or name in CONSTS or name_is_called(body, name):
            continue
        if name not in params:
            params.append(name)
    return params


def eval_formula(body, env):
    tokens = tokenize(body)
    return Parser(tokens, env).parse()


def formula_params_deps(formula):
    """Determina parámetros y dependencias de una fórmula.

    En un lambda los parámetros son explícitos. En una fórmula normal, los
    nombres referenciados que no se usan como llamada a función (ej. salario
    en `salario * 9%`) se convierten en parámetros implícitos (función); los
    que se llaman (ej. iva en `iva(110000)`) son dependencias. Devuelve
    (params, deps).
    """
    deps_raw = find_dependencies(formula.body)
    if formula.kind == "func":
        params = set(formula.params)
        return params, deps_raw - params
    params = find_implicit_params(formula.body)
    return params, deps_raw - set(params)


def order_definitions(defs):
    remaining = list(defs.items())
    ordered = []
    while remaining:
        progress = False
        next_remaining = []
        known = {n for n, _ in ordered}
        for name, formula in remaining:
            _params, deps = formula_params_deps(formula)
            if all(dep in known for dep in deps):
                ordered.append((name, formula))
                progress = True
            else:
                next_remaining.append((name, formula))
        if not progress:
            return ordered, next_remaining
        remaining = next_remaining
    return ordered, []


def compute_all(defs):
    """Resuelve las fórmulas definidas.

    Devuelve (env, missing) donde env tiene los valores calculables y
    missing mapea los nombres no resueltos a la lista de dependencias
    que faltan por definir (vacía si es una dependencia circular).
    """
    ordered, pending = order_definitions(defs)
    env = {}
    for name, formula in ordered:
        params, _deps = formula_params_deps(formula)
        if formula.kind == "func" or params:
            if formula.kind == "func":
                param_list = list(formula.params)
            else:
                param_list = list(params)
            env[name] = UserFunction(name, param_list, formula.body).bind(env)
        else:
            env[name] = eval_formula(formula.body, env)
    missing = {}
    pending_names = {n for n, _ in pending}
    for name, formula in pending:
        _params, deps = formula_params_deps(formula)
        undef = {d for d in deps if d not in env and d not in pending_names}
        missing[name] = sorted(undef)
    return env, missing


def format_number(value, decimals=2):
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{value:,.{decimals}f}"
    return "?"


def display_formula(name, formula):
    if formula.kind == "func":
        params = ", ".join(formula.params)
        lambda_part = "lambda: " if not formula.params else f"lambda {params}: "
        return f"{name} = {lambda_part}{formula.body}"
    return f"{name} = {formula.body}"


BG_COLOR = "#f1f5f9"
SURFACE = "#ffffff"
ACCENT = "#4f46e5"
ACCENT_DARK = "#4338ca"
ACCENT_SOFT = "#eef2ff"
BORDER = "#e2e8f0"
FG = "#0f172a"
MUTED = "#64748b"
DANGER = "#b91c1c"
DANGER_SOFT = "#fef2f2"
SUCCESS = "#15803d"

PALETTES = {
    "Índigo": {
        "bg": BG_COLOR,
        "surface": SURFACE,
        "accent": ACCENT,
        "accent_dark": ACCENT_DARK,
        "accent_soft": ACCENT_SOFT,
        "border": BORDER,
        "fg": FG,
        "muted": MUTED,
        "header_sub": "#e0e7ff",
        "status_bg": "#eef2f7",
        "odd": "#f8fafc",
        "even": SURFACE,
    },
    "Verde": {
        "bg": "#f0fdf4",
        "surface": "#ffffff",
        "accent": "#15803d",
        "accent_dark": "#166534",
        "accent_soft": "#dcfce7",
        "border": "#bbf7d0",
        "fg": "#14532d",
        "muted": "#4d7c5b",
        "header_sub": "#dcfce7",
        "status_bg": "#ecfdf5",
        "odd": "#f0fdf4",
        "even": "#ffffff",
    },
    "Azul": {
        "bg": "#eff6ff",
        "surface": "#ffffff",
        "accent": "#2563eb",
        "accent_dark": "#1d4ed8",
        "accent_soft": "#dbeafe",
        "border": "#bfdbfe",
        "fg": "#172554",
        "muted": "#526b9b",
        "header_sub": "#dbeafe",
        "status_bg": "#eff6ff",
        "odd": "#f8fbff",
        "even": "#ffffff",
    },
    "Ámbar": {
        "bg": "#fffbeb",
        "surface": "#ffffff",
        "accent": "#b45309",
        "accent_dark": "#92400e",
        "accent_soft": "#fef3c7",
        "border": "#fde68a",
        "fg": "#451a03",
        "muted": "#8a6a3a",
        "header_sub": "#fef3c7",
        "status_bg": "#fffbeb",
        "odd": "#fffdf5",
        "even": "#ffffff",
    },
    "Rosa": {
        "bg": "#fff1f2",
        "surface": "#ffffff",
        "accent": "#be185d",
        "accent_dark": "#9d174d",
        "accent_soft": "#fce7f3",
        "border": "#fbcfe8",
        "fg": "#500724",
        "muted": "#92506f",
        "header_sub": "#fce7f3",
        "status_bg": "#fff1f2",
        "odd": "#fff7f9",
        "even": "#ffffff",
    },
}


def setup_styles(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(
        ".", background=BG_COLOR, foreground=FG, font=("Segoe UI", 10)
    )
    style.configure("TFrame", background=BG_COLOR)
    style.configure(
        "TNotebook", background=BG_COLOR, borderwidth=0, tabmargins=(10, 10, 10, 0)
    )
    style.configure(
        "TNotebook.Tab",
        background="#e2e8f0",
        foreground=FG,
        padding=(20, 10),
        font=("Segoe UI", 10, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", SURFACE)],
        foreground=[("selected", ACCENT)],
    )
    style.configure("TLabel", background=BG_COLOR, foreground=FG)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Section.TLabel", font=("Segoe UI", 12, "bold"))
    style.configure(
        "HeaderTitle.TLabel",
        background=ACCENT,
        foreground="#ffffff",
        font=("Segoe UI", 12, "bold"),
    )
    style.configure(
        "HeaderSub.TLabel",
        background=ACCENT,
        foreground="#e0e7ff",
        font=("Segoe UI", 10),
    )
    style.configure(
        "Calc.TEntry",
        fieldbackground=SURFACE,
        foreground=FG,
        padding=(10, 8),
        font=("Consolas", 13),
        bordercolor=BORDER,
    )
    style.configure(
        "Calc.TCombobox",
        fieldbackground=SURFACE,
        foreground=FG,
        padding=(10, 8),
        font=("Consolas", 13),
        bordercolor=BORDER,
        arrowcolor=ACCENT,
    )
    style.configure(
        "TCombobox",
        fieldbackground=SURFACE,
        foreground=FG,
        padding=(8, 7),
        arrowcolor=ACCENT,
        font=("Segoe UI", 10),
    )
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground="#ffffff",
        padding=(18, 9),
        font=("Segoe UI", 10, "bold"),
        borderwidth=0,
    )
    style.map(
        "Accent.TButton",
        background=[("active", ACCENT_DARK), ("pressed", ACCENT_DARK)],
    )
    style.configure(
        "Secondary.TButton",
        background=SURFACE,
        foreground=FG,
        padding=(14, 9),
        borderwidth=1,
        bordercolor=BORDER,
        font=("Segoe UI", 10),
    )
    style.map("Secondary.TButton", background=[("active", "#f8fafc")])
    style.configure(
        "Danger.TButton",
        background=DANGER_SOFT,
        foreground=DANGER,
        padding=(14, 9),
        borderwidth=1,
        bordercolor="#fecaca",
        font=("Segoe UI", 10, "bold"),
    )
    style.map("Danger.TButton", background=[("active", "#fee2e2")])
    style.configure(
        "Treeview",
        background=SURFACE,
        fieldbackground=SURFACE,
        foreground=FG,
        rowheight=30,
        font=("Consolas", 10),
    )
    style.configure(
        "Treeview.Heading",
        background="#eef2f7",
        foreground=FG,
        font=("Segoe UI", 10, "bold"),
        relief="flat",
        padding=(8, 8),
    )
    style.map(
        "Treeview",
        background=[("selected", ACCENT)],
        foreground=[("selected", "#ffffff")],
    )


class CalculatorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Calculadora de Fórmulas")
        self.root.geometry("740x640")
        self.root.configure(bg=BG_COLOR)

        self.defs = {}
        self.rows = {}
        self.row_names = {}
        self.amount_ids = []
        self.hidden_defs = set()
        self.next_id = 0
        self.calc_history = []
        self.history_idx = -1
        self.formula_search_window = None
        self.parameter_window = None
        self.decimals = 2
        self.palette_name = "Índigo"
        self.entry_text = tk.StringVar()

        setup_styles(root)

        self.header = tk.Frame(root, bg=ACCENT, height=58)
        self.header.pack(fill=tk.X)
        self.header.pack_propagate(False)
        ttk.Label(self.header, text="Calculadora de Fórmulas", style="HeaderTitle.TLabel").pack(
            side=tk.LEFT, padx=(18, 8), pady=18
        )
        ttk.Label(self.header, text="Define fórmulas y aplica cálculos", style="HeaderSub.TLabel").pack(
            side=tk.LEFT, pady=19
        )

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(10, 0))

        # ---- Pestaña: Resultados ----
        res_tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(res_tab, text="Resultados")
        self.results_tab = res_tab
        self.root.bind_all("<Control-k>", self.open_formula_search)

        calc_row = ttk.Frame(res_tab)
        calc_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(calc_row, text="Calcular", style="Section.TLabel").pack(side=tk.LEFT)
        self.calc_text = tk.StringVar()
        self.calc_combo = ttk.Combobox(
            calc_row,
            textvariable=self.calc_text,
            style="Calc.TCombobox",
            state="normal",
        )
        self.calc_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 8))
        self.calc_combo.bind("<Return>", lambda e: self.do_calc())
        self.calc_combo.bind("<Down>", lambda e: self._history_next() or "break")
        self.calc_combo.bind("<Up>", lambda e: self._history_prev() or "break")
        ttk.Button(calc_row, text="=", style="Accent.TButton", command=self.do_calc).pack(side=tk.LEFT)
        ttk.Button(calc_row, text="Limpiar montos", style="Danger.TButton", command=self.clear_amounts).pack(
            side=tk.LEFT, padx=(8, 0)
        )

        order_row = ttk.Frame(res_tab)
        order_row.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(order_row, text="Orden:", style="Muted.TLabel").pack(side=tk.LEFT)
        self.sort_var = tk.StringVar()
        order_combo = ttk.Combobox(
            order_row,
            state="readonly",
            textvariable=self.sort_var,
            width=26,
            values=("Más viejo → más nuevo", "Más nuevo → más viejo"),
        )
        order_combo.current(0)
        order_combo.pack(side=tk.LEFT, padx=(8, 0))
        order_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(order_row, text="Decimales:", style="Muted.TLabel").pack(
            side=tk.LEFT, padx=(18, 0)
        )
        self.decimals_var = tk.StringVar(value="2")
        decimals_spin = ttk.Spinbox(
            order_row,
            from_=0,
            to=10,
            width=5,
            textvariable=self.decimals_var,
            command=self.apply_decimals,
        )
        decimals_spin.pack(side=tk.LEFT, padx=(8, 0))
        decimals_spin.bind("<Return>", self.apply_decimals)
        decimals_spin.bind("<FocusOut>", self.apply_decimals)
        ttk.Label(order_row, text="Paleta:", style="Muted.TLabel").pack(
            side=tk.LEFT, padx=(18, 0)
        )
        self.palette_var = tk.StringVar(value=self.palette_name)
        palette_combo = ttk.Combobox(
            order_row,
            state="readonly",
            textvariable=self.palette_var,
            width=12,
            values=tuple(PALETTES),
        )
        palette_combo.pack(side=tk.LEFT, padx=(8, 0))
        palette_combo.bind("<<ComboboxSelected>>", self.apply_palette)

        res_body = ttk.Frame(res_tab)
        res_body.pack(fill=tk.BOTH, expand=True)
        self.res_tree = ttk.Treeview(res_body, columns=("detalle", "monto"), show="headings")
        self.res_tree.heading("detalle", text="Detalle")
        self.res_tree.column("detalle", width=340, anchor=tk.W)
        self.res_tree.heading("monto", text="Monto")
        self.res_tree.column("monto", width=140, anchor=tk.E)
        res_scroll = ttk.Scrollbar(res_body, orient=tk.VERTICAL, command=self.res_tree.yview)
        self.res_tree.configure(yscrollcommand=res_scroll.set)
        self.res_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        res_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.res_tree.tag_configure("odd", background="#f8fafc")
        self.res_tree.tag_configure("even", background=SURFACE)

        self.total_card = tk.Frame(res_tab, bg=ACCENT_SOFT, padx=14, pady=9)
        self.total_card.pack(fill=tk.X, pady=(10, 0))
        self.total_label = tk.Label(
            self.total_card,
            text="",
            bg=ACCENT_SOFT,
            fg=ACCENT_DARK,
            font=("Segoe UI", 14, "bold"),
            anchor=tk.E,
        )
        self.total_label.pack(fill=tk.X)

        # ---- Pestaña: Definición ----
        def_tab = ttk.Frame(self.notebook, padding=14)
        self.notebook.add(def_tab, text="Definición")

        ttk.Label(def_tab, text="Definir nueva fórmula", style="Section.TLabel").pack(anchor=tk.W)
        entry = ttk.Entry(def_tab, textvariable=self.entry_text, style="Calc.TEntry")
        entry.pack(fill=tk.X, pady=(8, 8))
        entry.bind("<Return>", lambda e: self.add_formula())

        buttons = ttk.Frame(def_tab)
        buttons.pack(fill=tk.X)
        ttk.Button(buttons, text="Agregar", style="Accent.TButton", command=self.add_formula).pack(side=tk.LEFT)
        ttk.Button(buttons, text="Eliminar seleccionada", style="Secondary.TButton", command=self.delete_selected).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        ttk.Button(buttons, text="Limpiar todas", style="Danger.TButton", command=self.clear_all).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        file_buttons = ttk.Frame(def_tab)
        file_buttons.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(
            file_buttons,
            text="Importar Excel",
            style="Secondary.TButton",
            command=self.import_formulas,
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(
            file_buttons,
            text="Importar respaldo",
            style="Secondary.TButton",
            command=self.import_formula_backup,
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(
            file_buttons,
            text="Exportar respaldo",
            style="Secondary.TButton",
            command=self.export_formula_backup,
        ).pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(
            file_buttons,
            text="Descargar plantilla",
            style="Secondary.TButton",
            command=self.download_formula_template,
        ).pack(side=tk.LEFT, padx=(8, 0))

        ttk.Label(
            def_tab,
            text="Ej: ips = salario * 9% | aguinaldo = salario / 12 | calc = lambda monto: monto/11",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(10, 0))
        ttk.Label(
            def_tab,
            text="Funciones: sqrt, sin, cos, tan, ln, log, exp, abs, floor, ceil, round | constantes: pi, e",
            style="Muted.TLabel",
        ).pack(anchor=tk.W)

        def_body = ttk.Frame(def_tab)
        def_body.pack(fill=tk.BOTH, expand=True, pady=(8, 0))
        self.def_tree = ttk.Treeview(def_body, columns=("formula",), show="headings")
        self.def_tree.heading("formula", text="Fórmulas definidas")
        self.def_tree.column("formula", width=440, anchor=tk.W)
        def_scroll = ttk.Scrollbar(def_body, orient=tk.VERTICAL, command=self.def_tree.yview)
        self.def_tree.configure(yscrollcommand=def_scroll.set)
        self.def_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        def_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.def_tree.bind("<<TreeviewSelect>>", lambda e: self.load_selected())
        self.def_tree.tag_configure("odd", background="#f8fafc")
        self.def_tree.tag_configure("even", background=SURFACE)

        self.status_frame = tk.Frame(root, bg="#eef2f7", height=30)
        self.status_frame.pack(fill=tk.X, side=tk.BOTTOM)
        self.status_frame.pack_propagate(False)
        self.status = tk.Label(
            self.status_frame,
            text="",
            anchor=tk.W,
            bg="#eef2f7",
            fg=FG,
            font=("Segoe UI", 10),
            padx=12,
        )
        self.status.pack(fill=tk.BOTH, expand=True)

        self.save_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "formulas.json"
        )
        self.history_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "historial.json"
        )
        self.load_defs()
        self.load_history()

    def load_defs(self):
        if not os.path.exists(self.save_path):
            return
        try:
            with open(self.save_path, "r", encoding="utf-8") as fh:
                lines = json.load(fh)
        except (OSError, ValueError):
            return
        new_defs = {}
        for line in lines:
            try:
                parsed = parse_formula(line)
                if parsed is None:
                    continue
                name, formula = parsed
                tokenize(formula.body)
            except ValueError:
                continue
            new_defs[name] = formula
        try:
            compute_all(new_defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError, OverflowError):
            new_defs = {}
        self.defs = new_defs
        self.refresh()

    def save_defs(self):
        lines = [
            display_formula(name, formula) for name, formula in self.defs.items()
        ]
        try:
            with open(self.save_path, "w", encoding="utf-8") as fh:
                json.dump(lines, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def save_history(self):
        name_by_id = {row_id: name for name, row_id in self.row_names.items()}
        entries = []
        for row_id in sorted(self.rows.keys()):
            detail, value = self.rows[row_id]
            name = name_by_id.get(row_id)
            entries.append(
                {
                    "id": row_id,
                    "detail": detail,
                    "value": value,
                    "kind": "def" if name is not None else "calc",
                    "name": name,
                }
            )
        data = {
            "entries": entries,
            "history": self.calc_history,
            "decimals": self.decimals,
            "palette": self.palette_name,
        }
        try:
            with open(self.history_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def load_history(self):
        if not os.path.exists(self.history_path):
            return
        try:
            with open(self.history_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        if isinstance(data, dict):
            entries = data.get("entries", [])
            self.calc_history = [
                str(h) for h in data.get("history", []) if isinstance(h, str)
            ]
            try:
                decimals = int(data.get("decimals", 2))
            except (TypeError, ValueError):
                decimals = 2
            self.decimals = max(0, min(10, decimals))
            self.decimals_var.set(str(self.decimals))
            palette = data.get("palette", "Índigo")
            if palette in PALETTES:
                self.palette_name = palette
                self.palette_var.set(palette)
        else:
            entries = data
            self.calc_history = [e["detail"] for e in entries if e.get("kind") == "calc"]
        rows = {}
        row_names = {}
        amount_ids = []
        max_id = -1
        for entry in entries:
            try:
                row_id = int(entry["id"])
                detail = entry["detail"]
                value = float(entry["value"])
            except (KeyError, TypeError, ValueError):
                continue
            if row_id in rows:
                continue
            rows[row_id] = (detail, value)
            max_id = max(max_id, row_id)
            if entry.get("kind") == "def" and entry.get("name") in self.defs:
                row_names[entry["name"]] = row_id
            elif entry.get("kind") == "calc":
                amount_ids.append(row_id)
        self.rows = rows
        self.row_names = row_names
        self.amount_ids = amount_ids
        self.next_id = max_id + 1
        try:
            env, _missing = compute_all(self.defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError, OverflowError):
            env = {}
        self.hidden_defs = {
            name
            for name in self.defs
            if name not in row_names
            and name in env
            and isinstance(env[name], (int, float))
        }
        self.apply_palette(persist=False, refresh=False)
        self._sync_history()
        self.refresh()

    def add_row(self, detail, value, name=None):
        row_id = self.next_id
        self.next_id += 1
        self.rows[row_id] = (detail, value)
        if name is not None:
            self.row_names[name] = row_id
        return row_id

    def add_formula(self):
        if self.add_definition(self.entry_text.get().strip()):
            self.entry_text.set("")

    def export_formula_backup(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Exportar respaldo de fórmulas",
            defaultextension=".json",
            initialfile="respaldo_formulas.json",
            filetypes=(
                ("Respaldo JSON", "*.json"),
                ("Todos los archivos", "*.*"),
            ),
        )
        if not path:
            return

        data = {
            "format": "calculadora_contable_formulas",
            "version": 1,
            "formulas": [
                display_formula(name, formula)
                for name, formula in self.defs.items()
            ],
        }
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            self.status.config(text=str(exc), foreground="red")
            messagebox.showerror("Exportar respaldo", str(exc), parent=self.root)
            return
        self.status.config(
            text=f"Respaldo exportado: {len(self.defs)} fórmula(s).", foreground="green"
        )

    def import_formula_backup(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Importar respaldo de fórmulas",
            filetypes=(
                ("Respaldo JSON", "*.json"),
                ("Todos los archivos", "*.*"),
            ),
        )
        if not path:
            return

        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                formulas = data.get("formulas")
                if data.get("format") not in (None, "calculadora_contable_formulas"):
                    raise ValueError("El archivo no es un respaldo de fórmulas compatible.")
            elif isinstance(data, list):
                # Compatibilidad con el formato antiguo de formulas.json.
                formulas = data
            else:
                formulas = None
            if not isinstance(formulas, list):
                raise ValueError("El respaldo no contiene una lista de fórmulas.")

            imported = {}
            for index, line in enumerate(formulas, start=1):
                if not isinstance(line, str):
                    raise ValueError(f"Fórmula {index}: debe ser texto.")
                parsed = parse_formula(line)
                if parsed is None:
                    continue
                name, formula = parsed
                tokenize(formula.body)
                imported[name] = formula
            if not imported:
                raise ValueError("El respaldo no contiene fórmulas válidas.")

            conflicts = sorted(set(imported).intersection(self.defs))
            if conflicts and not messagebox.askyesno(
                "Sobrescribir fórmulas",
                f"El respaldo contiene {len(conflicts)} fórmula(s) que ya existen.\n"
                "¿Querés reemplazarlas?",
                parent=self.root,
            ):
                return

            new_defs = dict(self.defs)
            new_defs.update(imported)
            try:
                compute_all(new_defs)
            except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
                raise ValueError(f"Las fórmulas importadas no son válidas: {exc}")
            except OverflowError:
                raise ValueError("Las fórmulas importadas generan un resultado demasiado grande.")

            self.defs = new_defs
            self.refresh()
            self.save_defs()
            self.save_history()
            self.status.config(
                text=f"Se importaron {len(imported)} fórmula(s) desde el respaldo.",
                foreground="green",
            )
        except (OSError, TypeError, ValueError) as exc:
            self.status.config(text=str(exc), foreground="red")
            messagebox.showerror("Importar respaldo", str(exc), parent=self.root)

    def import_formulas(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Importar fórmulas desde Excel",
            filetypes=(
                ("Archivos Excel", "*.xlsx *.xlsm"),
                ("Todos los archivos", "*.*"),
            ),
        )
        if not path:
            return
        try:
            from openpyxl import load_workbook
        except ImportError:
            messagebox.showerror(
                "Importar fórmulas",
                "Falta la dependencia openpyxl para leer archivos Excel.",
                parent=self.root,
            )
            return

        workbook = None
        try:
            workbook = load_workbook(path, read_only=True, data_only=True)
            sheet = workbook.active
            rows = sheet.iter_rows(values_only=True)
            headers = next(rows, None)
            if not headers:
                raise ValueError("El archivo no contiene una fila de encabezados.")

            normalized_headers = {
                self._normalize_excel_header(value): index
                for index, value in enumerate(headers)
            }
            name_column = normalized_headers.get("nombre de formula")
            definition_column = normalized_headers.get("definicion de formula")
            if name_column is None or definition_column is None:
                raise ValueError(
                    "El Excel debe tener las columnas 'nombre de formula' y "
                    "'definicion de formula'."
                )

            imported = {}
            errors = []
            for row_number, row in enumerate(rows, start=2):
                name_value = row[name_column] if name_column < len(row) else None
                definition_value = (
                    row[definition_column] if definition_column < len(row) else None
                )
                if name_value is None and definition_value is None:
                    continue
                name = str(name_value or "").strip()
                body = str(definition_value or "").strip()
                if body.startswith("="):
                    body = body[1:].strip()
                try:
                    parsed = parse_formula(f"{name} = {body}")
                    if parsed is None:
                        continue
                    formula_name, formula = parsed
                    tokenize(formula.body)
                except ValueError as exc:
                    errors.append(f"Fila {row_number}: {exc}")
                    continue
                imported[formula_name] = formula

            if not imported:
                detail = "No se encontraron fórmulas válidas para importar."
                if errors:
                    detail += f"\n{errors[0]}"
                raise ValueError(detail)

            new_defs = dict(self.defs)
            new_defs.update(imported)
            try:
                compute_all(new_defs)
            except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
                raise ValueError(f"Las fórmulas importadas no son válidas: {exc}")
            except OverflowError:
                raise ValueError("Las fórmulas importadas generan un resultado demasiado grande.")

            self.defs = new_defs
            self.refresh()
            self.save_defs()
            self.save_history()
            message = f"Se importaron {len(imported)} fórmula(s)."
            if errors:
                message += f" Se omitieron {len(errors)} fila(s) inválida(s)."
            self.status.config(text=message, foreground="green")
        except (OSError, ValueError) as exc:
            self.status.config(text=str(exc), foreground="red")
            messagebox.showerror("Importar fórmulas", str(exc), parent=self.root)
        finally:
            if workbook is not None:
                workbook.close()

    def download_formula_template(self):
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Descargar plantilla de fórmulas",
            defaultextension=".xlsx",
            initialfile="plantilla_formulas.xlsx",
            filetypes=(
                ("Archivo Excel", "*.xlsx"),
                ("Todos los archivos", "*.*"),
            ),
        )
        if not path:
            return
        try:
            from openpyxl import Workbook

            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Formulas"
            sheet.append(("nombre de formula", "definicion de formula"))
            sheet.column_dimensions["A"].width = 28
            sheet.column_dimensions["B"].width = 55
            sheet.freeze_panes = "A2"
            workbook.save(path)
            workbook.close()
        except (ImportError, OSError) as exc:
            self.status.config(text=str(exc), foreground="red")
            messagebox.showerror("Descargar plantilla", str(exc), parent=self.root)
            return
        self.status.config(text=f"Plantilla guardada en: {path}", foreground="green")

    @staticmethod
    def _normalize_excel_header(value):
        text = str(value or "").strip().lower()
        return "".join(
            char
            for char in unicodedata.normalize("NFD", text)
            if unicodedata.category(char) != "Mn"
        )

    def add_definition(self, text):
        try:
            parsed = parse_formula(text)
            if parsed is None:
                return False
            name, formula = parsed
            tokenize(formula.body)
        except ValueError as exc:
            self.status.config(text=str(exc), foreground="red")
            return False

        new_defs = dict(self.defs)
        new_defs[name] = formula
        try:
            compute_all(new_defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.status.config(text=str(exc), foreground="red")
            return False
        except OverflowError:
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return False

        self.defs[name] = formula
        self.refresh()
        self.save_defs()
        self.save_history()
        self.status.config(text=f"'{name}' agregada correctamente", foreground="green")
        return True

    def _sync_history(self):
        self.calc_combo["values"] = list(self.calc_history)

    def apply_decimals(self, _event=None):
        try:
            decimals = int(self.decimals_var.get().strip())
        except (AttributeError, TypeError, ValueError):
            self.decimals_var.set(str(self.decimals))
            return "break"
        self.decimals = max(0, min(10, decimals))
        self.decimals_var.set(str(self.decimals))
        self.refresh()
        self.save_history()
        return "break"

    def apply_palette(self, _event=None, persist=True, refresh=True):
        name = self.palette_var.get()
        if name not in PALETTES:
            name = "Índigo"
            self.palette_var.set(name)
        self.palette_name = name
        colors = PALETTES[name]
        style = ttk.Style(self.root)
        style.configure(".", background=colors["bg"], foreground=colors["fg"])
        style.configure("TFrame", background=colors["bg"])
        style.configure(
            "TNotebook",
            background=colors["bg"],
        )
        style.configure(
            "TNotebook.Tab",
            background=colors["border"],
            foreground=colors["fg"],
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", colors["surface"])],
            foreground=[("selected", colors["accent"])],
        )
        style.configure("TLabel", background=colors["bg"], foreground=colors["fg"])
        style.configure("Muted.TLabel", foreground=colors["muted"])
        style.configure("HeaderTitle.TLabel", background=colors["accent"])
        style.configure("HeaderSub.TLabel", background=colors["accent"], foreground=colors["header_sub"])
        style.configure(
            "Calc.TEntry",
            fieldbackground=colors["surface"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
        )
        style.configure(
            "Calc.TCombobox",
            fieldbackground=colors["surface"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
            arrowcolor=colors["accent"],
        )
        style.configure(
            "TCombobox",
            fieldbackground=colors["surface"],
            foreground=colors["fg"],
            arrowcolor=colors["accent"],
        )
        style.configure(
            "TSpinbox",
            fieldbackground=colors["surface"],
            foreground=colors["fg"],
            arrowcolor=colors["accent"],
        )
        style.configure(
            "Accent.TButton",
            background=colors["accent"],
            foreground="#ffffff",
        )
        style.map(
            "Accent.TButton",
            background=[("active", colors["accent_dark"]), ("pressed", colors["accent_dark"])],
        )
        style.configure(
            "Secondary.TButton",
            background=colors["surface"],
            foreground=colors["fg"],
            bordercolor=colors["border"],
        )
        style.configure(
            "Treeview",
            background=colors["surface"],
            fieldbackground=colors["surface"],
            foreground=colors["fg"],
        )
        style.configure(
            "Treeview.Heading",
            background=colors["border"],
            foreground=colors["fg"],
        )
        style.map(
            "Treeview",
            background=[("selected", colors["accent"])],
            foreground=[("selected", "#ffffff")],
        )
        self.root.configure(bg=colors["bg"])
        self.header.configure(bg=colors["accent"])
        self.total_card.configure(bg=colors["accent_soft"])
        self.total_label.configure(bg=colors["accent_soft"], fg=colors["accent_dark"])
        self.status_frame.configure(bg=colors["status_bg"])
        self.status.configure(bg=colors["status_bg"], fg=colors["fg"])
        self.res_tree.tag_configure("odd", background=colors["odd"])
        self.res_tree.tag_configure("even", background=colors["even"])
        self.def_tree.tag_configure("odd", background=colors["odd"])
        self.def_tree.tag_configure("even", background=colors["even"])
        if refresh:
            self.refresh()
        if persist:
            self.save_history()
        return "break"

    def _fill_history(self, text):
        self.calc_text.set(text)
        self.calc_combo.icursor(tk.END)
        self.calc_combo.selection_range(0, tk.END)

    def _history_next(self):
        """Flecha abajo: recupera los valores calculados en orden cronológico."""
        if not self.calc_history:
            return
        idx = self.history_idx
        if (
            idx < 0
            or idx >= len(self.calc_history)
            or self.calc_history[idx] != self.calc_text.get()
        ):
            idx = -1
        if idx < len(self.calc_history) - 1:
            self.history_idx = idx + 1
            self._fill_history(self.calc_history[self.history_idx])
        else:
            self.history_idx = -1
            self.calc_text.set("")

    def _history_prev(self):
        """Flecha arriba: recorre el historial hacia atrás (más reciente primero)."""
        if not self.calc_history:
            return
        idx = self.history_idx
        if (
            idx < 0
            or idx >= len(self.calc_history)
            or self.calc_history[idx] != self.calc_text.get()
        ):
            idx = len(self.calc_history)
        if idx > 0:
            self.history_idx = idx - 1
            self._fill_history(self.calc_history[self.history_idx])

    def open_formula_search(self, _event=None):
        if self.notebook.select() != str(self.results_tab):
            return "break"
        if self.formula_search_window is not None:
            try:
                self.formula_search_window.focus_force()
                return "break"
            except tk.TclError:
                self.formula_search_window = None

        window = tk.Toplevel(self.root)
        self.formula_search_window = window
        window.title("Buscar fórmula")
        window.geometry("620x420")
        window.minsize(480, 280)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_formula_search)

        body = ttk.Frame(window, padding=14)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(body, text="Buscar fórmula", style="Section.TLabel").pack(anchor=tk.W)
        ttk.Label(
            body,
            text="Escribí un nombre o parte de la fórmula. Enter inserta la fórmula en Calcular.",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(4, 8))

        query = tk.StringVar()
        search_entry = ttk.Entry(body, textvariable=query, style="Calc.TEntry")
        search_entry.pack(fill=tk.X, pady=(0, 10))

        tree_body = ttk.Frame(body)
        tree_body.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(
            tree_body,
            columns=("name", "formula"),
            show="headings",
            selectmode="browse",
        )
        tree.heading("name", text="Nombre")
        tree.column("name", width=150, anchor=tk.W)
        tree.heading("formula", text="Fórmula")
        tree.column("formula", width=400, anchor=tk.W)
        scroll = ttk.Scrollbar(tree_body, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        tree.tag_configure("odd", background="#f8fafc")
        tree.tag_configure("even", background=SURFACE)

        names = list(self.defs)

        def refresh_search(_event=None):
            text = query.get().strip().casefold()
            for item in tree.get_children():
                tree.delete(item)
            matches = []
            for name in names:
                formula_text = display_formula(name, self.defs[name])
                if not text or text in name.casefold() or text in formula_text.casefold():
                    matches.append((name, formula_text))
            for idx, (name, formula_text) in enumerate(matches):
                tree.insert(
                    "",
                    tk.END,
                    iid=name,
                    values=(name, formula_text),
                    tags=("odd" if idx % 2 else "even",),
                )
            children = tree.get_children()
            if children:
                tree.selection_set(children[0])
                tree.focus(children[0])

        def move_to_results(_event=None):
            children = tree.get_children()
            if not children:
                return "break"
            tree.focus_set()
            selected = tree.selection()
            tree.selection_set(selected[0] if selected else children[0])
            return "break"

        def insert_selected(_event=None):
            selected = tree.selection()
            if not selected:
                children = tree.get_children()
                if not children:
                    return "break"
                selected = (children[0],)
            name = tree.item(selected[0], "values")[0]
            formula = self.defs.get(name)
            if formula is not None:
                params, _deps = formula_params_deps(formula)
                parameter_names = list(formula.params) if formula.kind == "func" else list(params)
            else:
                parameter_names = []
            if parameter_names:
                self.close_formula_search()
                self.open_parameter_form(name, parameter_names)
                return "break"
            self.calc_text.set(name)
            self.history_idx = -1
            self.calc_combo.focus_set()
            self.calc_combo.icursor(tk.END)
            self.close_formula_search()
            return "break"

        search_entry.bind("<KeyRelease>", refresh_search)
        search_entry.bind("<Down>", move_to_results)
        search_entry.bind("<Return>", insert_selected)
        tree.bind("<Return>", insert_selected)
        tree.bind("<Double-1>", insert_selected)
        window.bind("<Escape>", self.close_formula_search)
        refresh_search()
        search_entry.focus_set()
        window.grab_set()
        return "break"

    def close_formula_search(self, _event=None):
        if self.formula_search_window is not None:
            try:
                self.formula_search_window.grab_release()
                self.formula_search_window.destroy()
            except tk.TclError:
                pass
        self.formula_search_window = None

    def open_parameter_form(self, name, params):
        if self.parameter_window is not None:
            try:
                self.parameter_window.focus_force()
                return
            except tk.TclError:
                self.parameter_window = None

        window = tk.Toplevel(self.root)
        self.parameter_window = window
        window.title(f"Parámetros de {name}")
        window.geometry("420x280")
        window.minsize(360, 220)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_parameter_form)

        body = ttk.Frame(window, padding=14)
        body.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            body,
            text=f"Cargar datos para {name}",
            style="Section.TLabel",
        ).pack(anchor=tk.W)
        ttk.Label(
            body,
            text="Completá todos los parámetros para ejecutar el cálculo.",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(4, 12))

        values = {}
        first_entry = None
        for param in params:
            row = ttk.Frame(body)
            row.pack(fill=tk.X, pady=3)
            ttk.Label(row, text=f"{param}:", width=16).pack(side=tk.LEFT)
            value = tk.StringVar()
            values[param] = value
            entry = ttk.Entry(row, textvariable=value, style="Calc.TEntry")
            entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
            if first_entry is None:
                first_entry = entry

        error_label = ttk.Label(body, text="", foreground=DANGER)
        error_label.pack(anchor=tk.W, pady=(6, 0))

        def submit(_event=None):
            raw_values = [values[param].get().strip() for param in params]
            if any(not value for value in raw_values):
                error_label.config(text="Completá todos los parámetros.")
                return "break"
            try:
                env, _missing = compute_all(self.defs)
                args = [eval_formula(value, env) for value in raw_values]
            except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
                error_label.config(text=str(exc))
                return "break"
            except OverflowError:
                error_label.config(text="Error: resultado demasiado grande")
                return "break"
            if not all(isinstance(value, (int, float)) for value in args):
                error_label.config(text="Cada parámetro debe devolver un número.")
                return "break"
            expression = f"{name}({', '.join(raw_values)})"
            self.close_parameter_form()
            self.calc_text.set(expression)
            self.do_calc()
            self.root.after_idle(self._focus_calc)
            self.root.after(50, self._focus_calc)
            return "break"

        ttk.Button(body, text="Calcular", style="Accent.TButton", command=submit).pack(
            anchor=tk.E, pady=(12, 0)
        )
        window.bind("<Return>", submit)
        window.bind("<Escape>", self.close_parameter_form)
        window.grab_set()
        if first_entry is not None:
            first_entry.focus_set()

    def close_parameter_form(self, _event=None):
        if self.parameter_window is not None:
            try:
                self.parameter_window.grab_release()
                self.parameter_window.destroy()
            except tk.TclError:
                pass
            self.parameter_window = None

    def _focus_calc(self):
        try:
            self.root.focus_force()
            self.calc_combo.focus_force()
            self.calc_combo.icursor(tk.END)
        except tk.TclError:
            pass

    def do_calc(self):
        text = self.calc_text.get().strip()
        if not text:
            return
        if "=" in text:
            if self.add_definition(text):
                self.calc_history.append(text)
                self._sync_history()
                self.calc_text.set("")
            return
        try:
            env, _missing = compute_all(self.defs)
            value = eval_formula(text, env)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.status.config(text=str(exc), foreground="red")
            return
        except OverflowError:
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return
        if isinstance(value, (int, float)):
            self.amount_ids.append(self.add_row(text, value))
            self.calc_history.append(text)
            self._sync_history()
            self.calc_text.set("")
            self.refresh()
            self.save_history()
            self.status.config(text=f"= {format_number(value, self.decimals)}", foreground="green")
        else:
            self.status.config(text="Error: la expresión no devuelve un número", foreground="red")

    def delete_selected(self):
        selected = self.def_tree.selection()
        if not selected:
            return
        for item in selected:
            name = self.def_tree.item(item, "values")[0].split(" ")[0]
            self.defs.pop(name, None)
            self.hidden_defs.discard(name)
            if name in self.row_names:
                row_id = self.row_names.pop(name)
                self.rows.pop(row_id, None)
        self.refresh()
        self.save_defs()
        self.save_history()

    def clear_all(self):
        self.defs.clear()
        self.rows.clear()
        self.row_names.clear()
        self.amount_ids.clear()
        self.hidden_defs.clear()
        self.calc_history.clear()
        self.history_idx = -1
        self.next_id = 0
        self._sync_history()
        self.refresh()
        self.save_defs()
        self.save_history()

    def load_selected(self):
        selected = self.def_tree.selection()
        if not selected:
            return
        name = self.def_tree.item(selected[0], "values")[0].split(" ")[0]
        if name in self.defs:
            self.entry_text.set(display_formula(name, self.defs[name]))

    def refresh(self):
        for item in self.def_tree.get_children():
            self.def_tree.delete(item)
        for item in self.res_tree.get_children():
            self.res_tree.delete(item)
        if not self.defs and not self.rows:
            self.total_label.config(text="")
            self.status.config(text="", foreground=PALETTES[self.palette_name]["fg"])
            return
        try:
            env, missing = compute_all(self.defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.total_label.config(text="")
            self.status.config(text=str(exc), foreground="red")
            return
        except OverflowError:
            self.total_label.config(text="")
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return
        for idx, (name, formula) in enumerate(self.defs.items()):
            tag = "odd" if idx % 2 else "even"
            self.def_tree.insert(
                "", tk.END, values=(display_formula(name, formula),), tags=(tag,)
            )
            if name in self.hidden_defs:
                if name in self.row_names:
                    row_id = self.row_names.pop(name)
                    self.rows.pop(row_id, None)
            elif name in env and isinstance(env[name], (int, float)):
                detail = f"{name} = {formula.body}"
                if name in self.row_names:
                    row_id = self.row_names[name]
                    self.rows[row_id] = (detail, env[name])
                else:
                    self.add_row(detail, env[name], name=name)
            elif name in self.row_names:
                row_id = self.row_names.pop(name)
                self.rows.pop(row_id, None)
        ordered_ids = sorted(
            self.rows.keys(),
            reverse=(self.sort_var.get() == "Más nuevo → más viejo"),
        )
        for idx, row_id in enumerate(ordered_ids):
            detail, value = self.rows[row_id]
            tag = "odd" if idx % 2 else "even"
            self.res_tree.insert(
                "", tk.END, values=(detail, format_number(value, self.decimals)), tags=(tag,)
            )
        total = sum(value for _detail, value in self.rows.values())
        self.total_label.config(text=f"Total: {format_number(total, self.decimals)}")
        if missing:
            first = next(iter(missing))
            deps = missing[first]
            msg = f"Falta definir: {', '.join(deps)}" if deps else f"Dependencia circular en: {first}"
            self.status.config(text=msg, foreground="orange")
        else:
            self.status.config(text="", foreground=PALETTES[self.palette_name]["fg"])

    def clear_amounts(self):
        for row_id in self.amount_ids:
            self.rows.pop(row_id, None)
        self.amount_ids.clear()
        for name in list(self.row_names):
            row_id = self.row_names.pop(name)
            self.rows.pop(row_id, None)
            self.hidden_defs.add(name)
        self.refresh()
        self.save_history()


def main():
    root = tk.Tk()
    app = CalculatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
