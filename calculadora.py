import datetime
import json
import math
import os
import queue
import re
import threading
import tkinter as tk
import unicodedata
import urllib.error
import urllib.request
from collections import namedtuple
from tkinter import filedialog, messagebox, ttk

try:
    import customtkinter as ctk
except Exception:  # pragma: no cover - dependencia de la GUI en Windows
    ctk = None

TOKEN_RE = re.compile(
    r"""
    \s*(?:
        (?P<num>\d+(?:\.\d+)*)
      | (?P<op>[+\-*/%^(),])
      | (?P<name>[A-Za-z_áéíóúñÁÉÍÓÚÑ][A-Za-z0-9_áéíóúñÁÉÍÓÚÑ]*)
      | (?P<unknown>\S)
    )
    """,
    re.VERBOSE,
)


def parse_number(text):
    """Convierte un literal numérico con separadores locales a float.

    Acepta punto como separador de miles (100.000.000 → 100000000),
    coma como separador decimal (100,50 → 100.5) y ambos combinados
    (100.000,50 → 100000.5). El formato decimal clásico con punto
    (100.50) se mantiene cuando no parece agrupación de miles.
    """
    raw = str(text)
    if not raw:
        raise ValueError("Error: número inválido ''")
    if "," in raw:
        if raw.count(",") != 1:
            raise ValueError(f"Error: número inválido '{raw}'")
        integer_part, fractional_part = raw.split(",", 1)
        if not fractional_part.isdigit() or not fractional_part:
            raise ValueError(f"Error: número inválido '{raw}'")
        if "." in integer_part:
            groups = integer_part.split(".")
            if (
                len(groups) < 2
                or not 1 <= len(groups[0]) <= 3
                or groups[0] == "0"
                or not all(len(group) == 3 and group.isdigit() for group in groups[1:])
            ):
                raise ValueError(f"Error: número inválido '{raw}'")
            integer_digits = "".join(groups)
        elif integer_part.isdigit() and integer_part:
            integer_digits = integer_part
        else:
            raise ValueError(f"Error: número inválido '{raw}'")
        return float(f"{integer_digits}.{fractional_part}")
    parts = raw.split(".")
    if not all(part.isdigit() and part for part in parts):
        raise ValueError(f"Error: número inválido '{raw}'")
    if len(parts) >= 3:
        if not (
            1 <= len(parts[0]) <= 3
            and parts[0] != "0"
            and all(len(part) == 3 for part in parts[1:])
        ):
            raise ValueError(f"Error: número inválido '{raw}'")
        return float("".join(parts))
    if len(parts) == 2:
        if (
            len(parts[1]) == 3
            and 1 <= len(parts[0]) <= 3
            and parts[0] != "0"
        ):
            return float(parts[0] + parts[1])
        return float(raw)
    return float(raw)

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
        self.allow_decimal_comma = True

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
            number_text = tok["text"]
            if self._decimal_comma_ahead():
                self.next()
                fractional = self.next()
                number_text = f"{number_text},{fractional['text']}"
            return parse_number(number_text)
        if tok["kind"] == "op" and tok["text"] == "(":
            previous_allow = self.allow_decimal_comma
            self.allow_decimal_comma = True
            try:
                value = self.expr()
            finally:
                self.allow_decimal_comma = previous_allow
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
                        return value(*self.parse_args(text, len(value.params)))
                    raise ValueError(f"Error: '{text}' no es una función")
                return value
            if text in CONSTS:
                return CONSTS[text]
            if text in FUNCS:
                opening = self.next()
                if not opening or opening["kind"] != "op" or opening["text"] != "(":
                    raise ValueError(f"Error: falta '(' después de '{text}'")
                args = self.parse_args(text, 2 if text == "round" else 1)
                try:
                    return FUNCS[text](*args)
                except TypeError:
                    raise ValueError(f"Error: número de argumentos inválido para '{text}'")
            if text == "_":
                raise NameError(
                    "Error: todavía no hay un cálculo anterior para usar '_'"
                )
            raise NameError(f"Error: variable '{text}' no definida")
        raise ValueError(f"Error: token inesperado '{tok['text']}'")

    def _decimal_comma_ahead(self):
        if not self.allow_decimal_comma:
            return False
        comma = self.peek()
        if (
            comma is None
            or comma["kind"] != "op"
            or comma["text"] != ","
            or comma["space_before"]
        ):
            return False
        if self.pos + 1 >= len(self.tokens):
            return False
        fractional = self.tokens[self.pos + 1]
        return (
            fractional["kind"] == "num"
            and not fractional["space_before"]
            and fractional["text"].isdigit()
        )

    def parse_args(self, name, expected_count=None):
        args = []
        previous_allow = self.allow_decimal_comma
        self.allow_decimal_comma = expected_count == 1
        try:
            if self.peek() and not (
                self.peek()["kind"] == "op" and self.peek()["text"] == ")"
            ):
                args.append(self.expr())
                while self.peek() and self.peek()["kind"] == "op" and self.peek()["text"] == ",":
                    self.next()
                    args.append(self.expr())
        finally:
            self.allow_decimal_comma = previous_allow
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
            parse_number(match.group("num"))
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


def number_to_formula_text(value):
    """Convierte un número en un literal seguro para guardar en una fórmula.

    Evita notación científica (el parser no la admite) y evita que un
    decimal con exactamente 3 cifras se confunda con separador de miles.
    """
    value = float(value)
    if value == 0:
        return "0"
    if value.is_integer():
        return str(int(value))
    text = repr(value)
    if "e" in text.lower():
        text = format(value, ".15f").rstrip("0").rstrip(".")
    if not text:
        return "0"
    negative = text.startswith("-")
    unsigned = text[1:] if negative else text
    integer_part, dot, fractional_part = unsigned.partition(".")
    if (
        dot
        and fractional_part.isdigit()
        and len(fractional_part) == 3
        and 1 <= len(integer_part) <= 3
        and integer_part != "0"
    ):
        # "12.345" sería leído como 12345 (separador de miles); con un cero
        # decimal extra sigue siendo 12.345 y el parser lo interpreta bien.
        unsigned = f"{integer_part}.{fractional_part}0"
        text = ("-" if negative else "") + unsigned
    return text


def split_debe_haber_saldo(value, decimals=2):
    """Reparte un valor con signo en Debe/Haber y su Saldo de fila.

    Positivo va al Debe, negativo va al Haber (en valor absoluto) y cero
    a ninguna de las dos. El Saldo es el valor resultante de la fila,
    conservando el signo (Debe - Haber). Devuelve (debe, haber, saldo)
    ya formateados; el lado que no aplica queda como cadena vacía.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "", "", format_number(value, decimals)
    if value == 0:
        value = 0.0
    debe = format_number(value, decimals) if value > 0 else ""
    haber = format_number(-value, decimals) if value < 0 else ""
    saldo = format_number(value, decimals)
    return debe, haber, saldo


def display_formula(name, formula):
    if formula.kind == "func":
        params = ", ".join(formula.params)
        lambda_part = "lambda: " if not formula.params else f"lambda {params}: "
        return f"{name} = {lambda_part}{formula.body}"
    return f"{name} = {formula.body}"


# Cotizaciones históricas (sistemasaguila/cotizaciones-set, servidas por
# jsDelivr). Cada fecha tiene su propio JSON con compra/venta por moneda.
QUOTE_URL = (
    "https://cdn.jsdelivr.net/gh/sistemasaguila/cotizaciones-set@main/"
    "data/{year:04d}/{month:02d}/{day:02d}/rates.json"
)
QUOTE_CURRENCIES = (
    ("usd", "Dólar", "dolar"),
    ("brl", "Real", "real"),
    ("arp", "Peso argentino", "peso_argentino"),
    ("jpy", "Yen", "yen"),
    ("eur", "Euro", "euro"),
    ("gbp", "Libra", "libra"),
)
QUOTE_LABELS = {code: label for code, label, _prefix in QUOTE_CURRENCIES}
QUOTE_VARIABLE_PREFIXES = {
    code: prefix for code, _label, prefix in QUOTE_CURRENCIES
}
QUOTE_PREFIX_TO_CODE = {
    prefix: code for code, _label, prefix in QUOTE_CURRENCIES
}
QUOTE_TOKEN_RE = re.compile(
    r"(?<!\w)("
    + "|".join(
        re.escape(prefix)
        for prefix in sorted(
            set(QUOTE_PREFIX_TO_CODE), key=len, reverse=True
        )
    )
    + r")_(compra|venta)(\d{8})(?!\w)"
)


def parse_quote_date(text):
    """Interpreta una fecha DD/MM/AAAA o AAAA-MM-DD y devuelve date."""
    value = str(text or "").strip()
    if not value:
        raise ValueError("Error: ingresá una fecha (DD/MM/AAAA).")
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(
        "Error: fecha inválida. Usá el formato DD/MM/AAAA (ej. 01/12/2026)."
    )


def clean_quote_rates(raw):
    """Normaliza el mapa de monedas de la API a {codigo: {purchase, sale}}."""
    if not isinstance(raw, dict):
        return {}
    ordered = [code for code, *_rest in QUOTE_CURRENCIES if code in raw]
    ordered += [code for code in raw if code not in ordered]
    rates = {}
    for code in ordered:
        info = raw.get(code)
        if not isinstance(info, dict):
            continue
        try:
            purchase = float(info["purchase"])
            sale = float(info["sale"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(purchase) and math.isfinite(sale)):
            continue
        rates[str(code)] = {"purchase": purchase, "sale": sale}
    return rates


def quote_variables(rates):
    """Convierte la cotización en variables usables por la calculadora.

    Por ejemplo usd -> dolar_compra / dolar_venta.
    """
    variables = {}
    for code, info in rates.items():
        prefix = QUOTE_VARIABLE_PREFIXES.get(code, str(code))
        if not re.fullmatch(NAME_RE, prefix):
            continue
        try:
            purchase = float(info["purchase"])
            sale = float(info["sale"])
        except (KeyError, TypeError, ValueError):
            continue
        variables[f"{prefix}_compra"] = purchase
        variables[f"{prefix}_venta"] = sale
    return variables


def find_quote_tokens(expression):
    """Busca parámetros con fecha como dolar_compra31012026.

    Devuelve una lista de diccionarios (sin duplicados) con el token, el
    código de moneda, el campo de la API (purchase/sale) y la fecha. Lanza
    ValueError si el sufijo de 8 dígitos no es una fecha DDMMAAAA válida.
    """
    tokens = []
    seen = set()
    for match in QUOTE_TOKEN_RE.finditer(str(expression or "")):
        token = match.group(0)
        if token in seen:
            continue
        seen.add(token)
        prefix, kind, digits = match.group(1), match.group(2), match.group(3)
        try:
            quote_date = datetime.date(
                int(digits[4:8]), int(digits[2:4]), int(digits[0:2])
            )
        except ValueError:
            raise ValueError(
                f"Error: fecha inválida en '{token}'. Usá el formato "
                "moneda_compra/venta + DDMMAAAA (ej. dolar_venta31012026)."
            ) from None
        code = QUOTE_PREFIX_TO_CODE.get(prefix)
        if code is None:
            continue
        tokens.append(
            {
                "token": token,
                "code": code,
                "field": "purchase" if kind == "compra" else "sale",
                "date": quote_date,
            }
        )
    return tokens


def fetch_quote(quote_date):
    """Consulta en la API la cotización del día indicado.

    Devuelve {moneda: {"purchase": float, "sale": float}} o lanza una
    excepción con un mensaje en español apto para mostrar en la interfaz.
    """
    url = QUOTE_URL.format(
        year=quote_date.year, month=quote_date.month, day=quote_date.day
    )
    request = urllib.request.Request(
        url, headers={"User-Agent": "CalculadoraContable/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        code = exc.code
        try:
            exc.close()
        except Exception:
            pass
        if code == 404:
            raise LookupError(
                f"No hay cotización publicada para el "
                f"{quote_date.strftime('%d/%m/%Y')}."
            ) from None
        raise RuntimeError(
            f"Error al consultar la cotización (HTTP {code})."
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise RuntimeError(
            f"No se pudo conectar con el servidor de cotizaciones: {reason}"
        ) from None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("La respuesta de la cotización no es válida.") from None
    if not isinstance(payload, dict):
        raise ValueError("La respuesta de la cotización no es válida.")
    day_data = payload.get(quote_date.isoformat())
    if day_data is None:
        day_data = next(
            (value for value in payload.values() if isinstance(value, dict)), None
        )
    if not isinstance(day_data, dict):
        raise ValueError("La respuesta no contiene cotizaciones para esa fecha.")
    rates = clean_quote_rates(day_data)
    if not rates:
        raise ValueError("La respuesta no contiene cotizaciones válidas.")
    return rates


# Estilo Fluent claro moderno (Windows 11), como la Calculadora nativa
# de Windows en modo claro. Las paletas comparten superficies claras y
# se diferencian por el color de acento (como la personalización de
# Windows); CustomTkinter aporta los controles redondeados.
BG_COLOR = "#f3f3f3"
SURFACE = "#ffffff"
ACCENT = "#0067c0"
ACCENT_DARK = "#005da6"
ACCENT_SOFT = "#e5f1fb"
BORDER = "#e0e0e0"
FG = "#1b1b1b"
MUTED = "#605e5c"
DANGER = "#c50f1f"
DANGER_SOFT = "#fde7e9"
SUCCESS = "#0f7b0f"

_LIGHT_SURFACE = {
    "bg": "#f3f3f3",
    "surface": "#ffffff",
    "border": "#e0e0e0",
    "fg": "#1b1b1b",
    "muted": "#605e5c",
    "header_sub": "#605e5c",
    "status_bg": "#f3f3f3",
    "odd": "#f9f9f9",
    "even": "#ffffff",
    "hover": "#f3f2f1",
}

PALETTES = {
    "Windows 11": {
        **_LIGHT_SURFACE,
        "accent": "#0067c0",
        "accent_dark": "#005da6",
        "accent_soft": "#e5f1fb",
        "accent_light": "#0067c0",
    },
    "Índigo": {
        **_LIGHT_SURFACE,
        "accent": "#4f46e5",
        "accent_dark": "#4338ca",
        "accent_soft": "#eef2ff",
        "accent_light": "#4f46e5",
    },
    "Verde": {
        **_LIGHT_SURFACE,
        "accent": "#16a34a",
        "accent_dark": "#15803d",
        "accent_soft": "#e6f4ea",
        "accent_light": "#15803d",
    },
    "Azul": {
        **_LIGHT_SURFACE,
        "accent": "#2563eb",
        "accent_dark": "#1d4ed8",
        "accent_soft": "#dbeafe",
        "accent_light": "#2563eb",
    },
    "Ámbar": {
        **_LIGHT_SURFACE,
        "accent": "#d97706",
        "accent_dark": "#b45309",
        "accent_soft": "#fef3c7",
        "accent_light": "#b45309",
    },
    "Rosa": {
        **_LIGHT_SURFACE,
        "accent": "#db2777",
        "accent_dark": "#be185d",
        "accent_soft": "#fce7f3",
        "accent_light": "#be185d",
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
        background=BG_COLOR,
        foreground=FG,
        font=("Segoe UI", 14, "bold"),
    )
    style.configure(
        "HeaderSub.TLabel",
        background=BG_COLOR,
        foreground=MUTED,
        font=("Segoe UI", 10),
    )
    style.configure(
        "Calc.TEntry",
        fieldbackground=SURFACE,
        foreground=FG,
        padding=(10, 8),
        font=("Segoe UI", 13),
        bordercolor=BORDER,
    )
    style.configure(
        "Calc.TCombobox",
        fieldbackground=SURFACE,
        foreground=FG,
        padding=(10, 8),
        font=("Segoe UI", 13),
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
    style.map("Secondary.TButton", background=[("active", "#f3f2f1")])
    style.configure(
        "Danger.TButton",
        background=DANGER_SOFT,
        foreground="#c50f1f",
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
        rowheight=32,
        font=("Segoe UI", 10),
        bordercolor=BORDER,
        borderwidth=1,
    )
    style.configure(
        "Treeview.Heading",
        background="#f3f3f3",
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
        if ctk is None:
            raise RuntimeError(
                "Se necesita el paquete 'customtkinter' para la interfaz: "
                "pip install customtkinter"
            )
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        self.root = root
        self.root.title("Calculadora de Fórmulas")
        self.root.geometry("820x680")
        self.root.minsize(540, 620)
        try:
            self.root.configure(fg_color=BG_COLOR)
        except Exception:
            self.root.configure(bg=BG_COLOR)

        self.defs = {}
        self.rows = {}
        self.row_names = {}
        self.amount_ids = []
        self.hidden_defs = set()
        self.next_id = 0
        self.calc_history = []
        self.history_idx = -1
        self.last_result = None
        self.formula_search_window = None
        self.parameter_window = None
        self.guide_window = None
        self._inline_edit = None
        self.guide_step = 0
        self._guide_highlighted = None
        self._guide_result_row = None
        self._guide_saved_root_pos = None
        self._guide_ui = None
        self._guide_examples = (
            "monto = 110000",
            "IVA10 = monto / 11",
            "IVA10(110000)",
            "1500 + 250",
        )
        self.onboarding_completed = False
        self.decimals = 2
        self.palette_name = "Windows 11"
        self.quote_date = None
        self.quote_rates = {}
        self.quote_variables = {}
        self.quote_cache = {}
        self._quote_loading = False
        self._calc_loading = False
        self.topmost_var = tk.BooleanVar(value=False)
        self.transparency = 0.0
        self.transparency_var = tk.DoubleVar(value=0.0)
        self._tree_font_size = 10
        self._total_font_size = 15
        self._total_width = 0
        self.entry_text = tk.StringVar()
        self.quote_date_var = tk.StringVar(
            value=datetime.date.today().strftime("%d/%m/%Y")
        )
        self.def_search_var = tk.StringVar()
        self.def_sort_var = tk.StringVar(value="Orden de creación")
        self._ctk_lists()

        setup_styles(root)

        _colors = PALETTES[self.palette_name]
        self.header = ctk.CTkFrame(root, fg_color=BG_COLOR, corner_radius=0, height=58)
        self.header.pack(fill=tk.X)
        self.header.pack_propagate(False)
        self._fg_label(
            self.header,
            "Calculadora de Fórmulas",
            font=("Segoe UI", 16, "bold"),
        ).pack(side=tk.LEFT, padx=(18, 8), pady=16)
        self._muted_label(self.header, "Define fórmulas y aplica cálculos").pack(
            side=tk.LEFT, pady=19
        )
        # "Siempre visible": mantiene la ventana por encima de las demás
        # (flotante, sin bloquearlas) para trabajar a la par con otros programas.
        self.topmost_check = ctk.CTkCheckBox(
            self.header,
            text="Siempre visible",
            variable=self.topmost_var,
            command=self.apply_topmost,
            fg_color=_colors["accent"],
            hover_color=_colors["accent_dark"],
            border_color=_colors["border"],
            checkmark_color="#ffffff",
            text_color=_colors["fg"],
            corner_radius=4,
            font=("Segoe UI", 12),
        )
        self.topmost_check.pack(side=tk.RIGHT, padx=(0, 18), pady=19)
        self._ctk_button(
            self.header,
            "Primeros pasos",
            self.open_first_steps,
            kind="secondary",
            width=130,
            height=32,
        ).pack(side=tk.RIGHT, padx=(0, 8), pady=13)

        self.notebook = ctk.CTkTabview(
            root,
            fg_color="transparent",
            segmented_button_fg_color=_colors["surface"],
            segmented_button_selected_color=_colors["accent"],
            segmented_button_selected_hover_color=_colors["accent_dark"],
            segmented_button_unselected_color=_colors["surface"],
            segmented_button_unselected_hover_color=_colors.get("hover", "#f3f2f1"),
            text_color=_colors["fg"],
            segmented_button_font=("Segoe UI", 12, "bold"),
        )
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=(10, 0))

        # ---- Pestaña: Resultados ----
        res_tab = self.notebook.add("Resultados")
        self.results_tab = res_tab
        self.root.bind_all("<Control-k>", self.open_formula_search)

        calc_row = ctk.CTkFrame(res_tab, fg_color="transparent")
        calc_row.pack(fill=tk.X, padx=14, pady=(10, 6))
        self._fg_label(calc_row, "Calcular", font=("Segoe UI", 16, "bold")).pack(side=tk.LEFT)
        self.calc_text = tk.StringVar()
        self.calc_combo = self._ctk_combo(
            calc_row,
            values=[],
            variable=self.calc_text,
            state="normal",
            width=300,
            height=38,
        )
        self.calc_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(10, 8))
        _calc_entry = self._combo_entry()
        if _calc_entry is not None:
            _calc_entry.bind("<Return>", lambda e: self.do_calc())
            _calc_entry.bind("<Down>", lambda e: self._history_next() or "break")
            _calc_entry.bind("<Up>", lambda e: self._history_prev() or "break")
        self._ctk_button(calc_row, "=", self.do_calc, width=48, height=38).pack(side=tk.LEFT)
        self._ctk_button(
            calc_row, "Limpiar montos", self.clear_amounts, kind="danger", width=130, height=38
        ).pack(side=tk.LEFT, padx=(8, 0))
        self._muted_label(
            res_tab,
            "Cotización por fecha: 1000 * dolar_venta31012026 (DDMMAAAA) · "
            "Ver formatos en Cotización. · F2 edita el valor de la variable seleccionada.",
        ).pack(anchor=tk.W, padx=14, pady=(0, 4))

        order_row = ctk.CTkFrame(res_tab, fg_color="transparent")
        order_row.pack(fill=tk.X, padx=14, pady=(0, 8))
        self._muted_label(order_row, "Orden:").pack(side=tk.LEFT)
        self.sort_var = tk.StringVar(value="Más nuevo → más viejo")
        order_combo = self._ctk_combo(
            order_row,
            values=("Más nuevo → más viejo", "Más viejo → más nuevo"),
            variable=self.sort_var,
            state="readonly",
            width=210,
            height=32,
            command=lambda _v=None: self.refresh(),
        )
        order_combo.pack(side=tk.LEFT, padx=(8, 0))
        self._muted_label(order_row, "Decimales:").pack(side=tk.LEFT, padx=(18, 0))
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
        self._muted_label(order_row, "Paleta:").pack(side=tk.LEFT, padx=(18, 0))
        self.palette_var = tk.StringVar(value=self.palette_name)
        palette_combo = self._ctk_combo(
            order_row,
            values=tuple(PALETTES),
            variable=self.palette_var,
            state="readonly",
            width=150,
            height=32,
            command=self.apply_palette,
        )
        palette_combo.pack(side=tk.LEFT, padx=(8, 0))

        window_row = ctk.CTkFrame(res_tab, fg_color="transparent")
        window_row.pack(fill=tk.X, padx=14, pady=(0, 8))
        self._muted_label(window_row, "Transparencia:").pack(side=tk.LEFT)
        self.transparency_scale = ctk.CTkSlider(
            window_row,
            from_=0,
            to=80,
            variable=self.transparency_var,
            command=lambda _value: self.apply_transparency(persist=True),
            width=180,
            progress_color=_colors["accent"],
            button_color=_colors["accent"],
            button_hover_color=_colors["accent_dark"],
            fg_color=_colors["border"],
        )
        self.transparency_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 4))
        self.transparency_value_label = self._muted_label(window_row, "0%")
        self.transparency_value_label.pack(side=tk.LEFT)
        self._muted_label(window_row, "(0% = ventana normal)").pack(side=tk.LEFT, padx=(6, 0))

        res_body = ctk.CTkFrame(res_tab, fg_color="transparent")
        res_body.pack(fill=tk.BOTH, expand=True, padx=14)
        # height=5: altura pedida baja para que el CTkTabview no empuje
        # a la tarjeta de totales fuera de la ventana; la tabla se expande
        # con el tamano real disponible.
        self.res_tree = ttk.Treeview(
            res_body,
            columns=("detalle", "debe", "haber", "saldo", "copiar"),
            show="headings",
            height=5,
            selectmode="extended",
        )
        self.res_tree.heading("detalle", text="Detalle")
        # Debe/Haber/Saldo siempre visibles: ancho minimo garantizado y
        # reparto elastico (Detalle absorbe la mayor parte del ajuste).
        self.res_tree.column("detalle", width=280, minwidth=130, stretch=True, anchor=tk.W)
        self.res_tree.heading("debe", text="Debe")
        self.res_tree.column("debe", width=130, minwidth=88, stretch=True, anchor=tk.E)
        self.res_tree.heading("haber", text="Haber")
        self.res_tree.column("haber", width=130, minwidth=88, stretch=True, anchor=tk.E)
        self.res_tree.heading("saldo", text="Saldo")
        self.res_tree.column("saldo", width=130, minwidth=88, stretch=True, anchor=tk.E)
        self.res_tree.heading("copiar", text="⧉")
        self.res_tree.column("copiar", width=38, minwidth=34, stretch=False, anchor=tk.CENTER)
        res_scroll = ttk.Scrollbar(res_body, orient=tk.VERTICAL, command=self.res_tree.yview)
        self.res_tree.configure(yscrollcommand=res_scroll.set)
        self.res_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        res_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.res_tree.tag_configure("odd", background="#f9f9f9")
        self.res_tree.tag_configure("even", background=SURFACE)
        self.res_tree.tag_configure(
            "guide_highlight", background="#ffcdd2", foreground="#b71c1c"
        )
        self.res_tree.bind("<Configure>", self._adjust_tree_font)
        self.res_tree.bind("<Button-1>", self.copy_row_amount)
        self.res_tree.bind("<Motion>", self._copy_cursor)
        self.res_tree.bind("<Delete>", self.delete_selected_rows)
        self.res_tree.bind("<KP_Delete>", self.delete_selected_rows)
        self.res_tree.bind("<F2>", self.edit_selected_variable)

        # La tarjeta de totales vive fuera de las pestanas (ver mas abajo,
        # antes de la barra de estado) para verse siempre.

        # ---- Pestaña: Definición ----
        def_tab = self.notebook.add("Definición")

        self._fg_label(
            def_tab, "Definir nueva fórmula", font=("Segoe UI", 16, "bold")
        ).pack(anchor=tk.W, padx=14, pady=(10, 0))
        entry = self._ctk_entry(def_tab, textvariable=self.entry_text, height=38, font_size=14)
        self.def_entry = entry
        entry.pack(fill=tk.X, padx=14, pady=(8, 8))
        entry.bind("<Return>", lambda e: self.add_formula())

        buttons = ctk.CTkFrame(def_tab, fg_color="transparent")
        buttons.pack(fill=tk.X, padx=14)
        self._ctk_button(buttons, "Agregar", self.add_formula, width=110).pack(side=tk.LEFT)
        self._ctk_button(
            buttons, "Eliminar seleccionada", self.delete_selected, kind="secondary", width=170
        ).pack(side=tk.LEFT, padx=(8, 0))
        self._ctk_button(
            buttons, "Limpiar todas", self.clear_all, kind="danger", width=130
        ).pack(side=tk.LEFT, padx=(8, 0))
        file_buttons = ctk.CTkFrame(def_tab, fg_color="transparent")
        file_buttons.pack(fill=tk.X, padx=14, pady=(8, 0))
        self._ctk_button(
            file_buttons, "Importar Excel", self.import_formulas, kind="secondary", width=130
        ).pack(side=tk.LEFT, padx=(8, 0))
        self._ctk_button(
            file_buttons,
            "Importar respaldo",
            self.import_formula_backup,
            kind="secondary",
            width=150,
        ).pack(side=tk.LEFT, padx=(8, 0))
        self._ctk_button(
            file_buttons,
            "Exportar respaldo",
            self.export_formula_backup,
            kind="secondary",
            width=150,
        ).pack(side=tk.LEFT, padx=(8, 0))
        self._ctk_button(
            file_buttons,
            "Descargar plantilla",
            self.download_formula_template,
            kind="secondary",
            width=160,
        ).pack(side=tk.LEFT, padx=(8, 0))

        self._muted_label(
            def_tab,
            "Ej: IVA10 = monto / 11 | IVA5 = monto / 21 | aguinaldo = salario / 12",
        ).pack(anchor=tk.W, padx=14, pady=(10, 0))
        self._muted_label(
            def_tab,
            "Funciones: sqrt, sin, cos, tan, ln, log, exp, abs, floor, ceil, round | constantes: pi, e",
        ).pack(anchor=tk.W, padx=14)

        filter_row = ctk.CTkFrame(def_tab, fg_color="transparent")
        filter_row.pack(fill=tk.X, padx=14, pady=(8, 0))
        self._muted_label(filter_row, "Buscar:").pack(side=tk.LEFT)
        def_search_entry = self._ctk_entry(
            filter_row, textvariable=self.def_search_var, height=32, font_size=12
        )
        def_search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 14))
        def_search_entry.bind("<KeyRelease>", lambda e: self.refresh())
        self._muted_label(filter_row, "Orden:").pack(side=tk.LEFT)
        def_sort_combo = self._ctk_combo(
            filter_row,
            values=("Orden de creación", "Nombre A → Z", "Nombre Z → A"),
            variable=self.def_sort_var,
            state="readonly",
            width=170,
            height=32,
            command=lambda _v=None: self.refresh(),
        )
        def_sort_combo.pack(side=tk.LEFT, padx=(8, 0))

        def_body = ctk.CTkFrame(def_tab, fg_color="transparent")
        def_body.pack(fill=tk.BOTH, expand=True, padx=14, pady=(8, 14))
        self.def_tree = ttk.Treeview(def_body, columns=("formula",), show="headings", height=3)
        self.def_tree.heading("formula", text="Fórmulas definidas")
        self.def_tree.column("formula", width=440, anchor=tk.W)
        def_scroll = ttk.Scrollbar(def_body, orient=tk.VERTICAL, command=self.def_tree.yview)
        self.def_tree.configure(yscrollcommand=def_scroll.set)
        self.def_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        def_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.def_tree.bind("<<TreeviewSelect>>", lambda e: self.load_selected())
        self.def_tree.tag_configure("odd", background="#f9f9f9")
        self.def_tree.tag_configure("even", background=SURFACE)

        # ---- Pestaña: Cotización ----
        quote_tab = self.notebook.add("Cotización")
        self.quote_tab = quote_tab
        self._fg_label(
            quote_tab, "Consultar cotización", font=("Segoe UI", 16, "bold")
        ).pack(anchor=tk.W, padx=14, pady=(10, 0))
        quote_row = ctk.CTkFrame(quote_tab, fg_color="transparent")
        quote_row.pack(fill=tk.X, padx=14, pady=(8, 4))
        self._muted_label(quote_row, "Fecha:").pack(side=tk.LEFT)
        self.quote_date_entry = self._ctk_entry(
            quote_row,
            textvariable=self.quote_date_var,
            height=36,
            font_size=13,
            width=130,
        )
        self.quote_date_entry.pack(side=tk.LEFT, padx=(8, 0))
        self.quote_date_entry.bind("<Return>", lambda e: self.query_quote())
        self.quote_button = self._ctk_button(
            quote_row, "Consultar", self.query_quote, width=110, height=36
        )
        self.quote_button.pack(side=tk.LEFT, padx=(8, 0))
        self._muted_label(quote_row, "DD/MM/AAAA o AAAA-MM-DD").pack(
            side=tk.LEFT, padx=(10, 0)
        )
        self.quote_info_label = self._muted_label(
            quote_tab,
            "Sin cotización cargada. Elegí una fecha y pulsá Consultar.",
        )
        self.quote_info_label.pack(anchor=tk.W, padx=14, pady=(2, 6))
        quote_body = ctk.CTkFrame(quote_tab, fg_color="transparent")
        quote_body.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 6))
        self.quote_tree = ttk.Treeview(
            quote_body,
            columns=("moneda", "compra", "venta"),
            show="headings",
            height=4,
            selectmode="browse",
        )
        self.quote_tree.heading("moneda", text="Moneda")
        self.quote_tree.column(
            "moneda", width=220, minwidth=120, stretch=True, anchor=tk.W
        )
        self.quote_tree.heading("compra", text="Compra")
        self.quote_tree.column(
            "compra", width=150, minwidth=90, stretch=False, anchor=tk.E
        )
        self.quote_tree.heading("venta", text="Venta")
        self.quote_tree.column(
            "venta", width=150, minwidth=90, stretch=False, anchor=tk.E
        )
        quote_scroll = ttk.Scrollbar(
            quote_body, orient=tk.VERTICAL, command=self.quote_tree.yview
        )
        self.quote_tree.configure(yscrollcommand=quote_scroll.set)
        self.quote_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        quote_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.quote_tree.tag_configure("odd", background="#f9f9f9")
        self.quote_tree.tag_configure("even", background=SURFACE)
        quote_help = ctk.CTkFrame(quote_tab, fg_color="transparent")
        quote_help.pack(fill=tk.X, padx=14, pady=(0, 10))
        self._muted_label(
            quote_help,
            "En Resultados: 1000 * dolar_venta31012026 (moneda_compra/venta "
            "+ DDMMAAAA). Sin fecha: dolar_venta.",
        ).pack(anchor=tk.W)
        for line in (
            "Dólar: dolar_compra31012026 / dolar_venta31012026",
            "Real: real_compra31012026 / real_venta31012026",
            "Peso argentino: peso_argentino_compra31012026 / "
            "peso_argentino_venta31012026",
            "Yen: yen_compra31012026 / yen_venta31012026",
            "Euro: euro_compra31012026 / euro_venta31012026",
            "Libra: libra_compra31012026 / libra_venta31012026",
        ):
            self._muted_label(quote_help, line).pack(anchor=tk.W)

        # Barra de estado y totales Debe/Haber/Saldo: empaquetados abajo
        # (side=BOTTOM) y fuera del tabview, asi se ven siempre (ambas
        # pestanas y al achicar) aunque el tabview crezca con su contenido.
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

        self.total_card = ctk.CTkFrame(
            root, fg_color=ACCENT_SOFT, corner_radius=10
        )
        self.total_card.pack(fill=tk.X, side=tk.BOTTOM, padx=12, pady=(8, 10))
        self.total_label = ctk.CTkLabel(
            self.total_card,
            text="",
            fg_color="transparent",
            text_color=ACCENT_DARK,
            font=("Segoe UI", 15, "bold"),
            anchor="e",
        )
        self.total_label.pack(fill=tk.X, padx=14, pady=10)
        self.total_card.bind("<Configure>", self._adjust_total_label)

        self.save_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "formulas.json"
        )
        self.history_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "historial.json"
        )
        self.load_defs()
        self.load_history()
        if not self.onboarding_completed:
            self.root.after(350, self.open_first_steps)

    # ---- Helpers CustomTkinter (registrados para recolorear por paleta) ----
    def _ctk_lists(self):
        for name in (
            "_accent_buttons",
            "_secondary_buttons",
            "_danger_buttons",
            "_muted_labels",
            "_fg_labels",
            "_ctk_entries",
            "_ctk_combos",
        ):
            if not hasattr(self, name):
                setattr(self, name, [])
        return self._accent_buttons

    def _ctk_button(self, parent, text, command, kind="accent", width=None, height=36):
        self._ctk_lists()
        colors = PALETTES[self.palette_name]
        if kind == "danger":
            kwargs = dict(
                fg_color=DANGER_SOFT,
                hover_color="#fadadd",
                text_color="#c50f1f",
                border_color="#f3b7be",
                border_width=1,
            )
            registry = self._danger_buttons
        elif kind == "secondary":
            kwargs = dict(
                fg_color=colors["surface"],
                hover_color=colors.get("hover", "#f3f2f1"),
                text_color=colors["fg"],
                border_color=colors["border"],
                border_width=1,
            )
            registry = self._secondary_buttons
        else:
            kwargs = dict(
                fg_color=colors["accent"],
                hover_color=colors["accent_dark"],
                text_color="#ffffff",
                border_width=0,
            )
            registry = self._accent_buttons
        button = ctk.CTkButton(
            parent,
            text=text,
            command=command,
            width=width if width is not None else 140,
            height=height,
            corner_radius=8,
            font=("Segoe UI", 12),
            **kwargs,
        )
        registry.append(button)
        return button

    def _ctk_entry(self, parent, textvariable=None, height=38, font_size=13, justify="left", width=None):
        self._ctk_lists()
        colors = PALETTES[self.palette_name]
        entry = ctk.CTkEntry(
            parent,
            textvariable=textvariable,
            height=height,
            width=width if width is not None else 140,
            corner_radius=8,
            border_width=1,
            fg_color=colors["surface"],
            border_color=colors["border"],
            text_color=colors["fg"],
            font=("Segoe UI", font_size),
            justify=justify,
        )
        self._ctk_entries.append(entry)
        return entry

    def _ctk_combo(self, parent, values, variable, state="normal", width=200, height=34, command=None):
        self._ctk_lists()
        colors = PALETTES[self.palette_name]
        combo = ctk.CTkComboBox(
            parent,
            values=list(values),
            variable=variable,
            state=state,
            command=command,
            width=width,
            height=height,
            corner_radius=8,
            border_width=1,
            fg_color=colors["surface"],
            border_color=colors["border"],
            button_color=colors["surface"],
            button_hover_color=colors.get("hover", "#f3f2f1"),
            dropdown_fg_color=colors["surface"],
            dropdown_text_color=colors["fg"],
            text_color=colors["fg"],
            font=("Segoe UI", 12),
            dropdown_font=("Segoe UI", 12),
        )
        self._ctk_combos.append(combo)
        return combo

    def _muted_label(self, parent, text):
        self._ctk_lists()
        label = ctk.CTkLabel(
            parent,
            text=text,
            text_color=PALETTES[self.palette_name]["muted"],
            font=("Segoe UI", 12),
        )
        self._muted_labels.append(label)
        return label

    def _fg_label(self, parent, text, font=("Segoe UI", 12), **kwargs):
        self._ctk_lists()
        label = ctk.CTkLabel(
            parent,
            text=text,
            text_color=PALETTES[self.palette_name]["fg"],
            font=font,
            **kwargs,
        )
        self._fg_labels.append(label)
        return label

    def _combo_entry(self):
        combo = getattr(self, "calc_combo", None)
        if combo is None:
            return None
        return getattr(combo, "_entry", None) or getattr(combo, "entry", None) or combo

    def _combo_cursor_end(self):
        entry = self._combo_entry()
        if entry is not None:
            try:
                entry.icursor(tk.END)
            except Exception:
                pass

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
        quote_date = getattr(self, "quote_date", None)
        last_result = getattr(self, "last_result", None)
        if isinstance(last_result, bool) or not isinstance(last_result, (int, float)):
            last_result = None
        data = {
            "entries": entries,
            "history": self.calc_history,
            "last_result": last_result,
            "decimals": self.decimals,
            "palette": self.palette_name,
            "topmost": bool(self.topmost_var.get()),
            "transparency": int(round(getattr(self, "transparency", 0.0))),
            "onboarding_completed": bool(
                getattr(self, "onboarding_completed", False)
            ),
            "quote": {
                "date": quote_date.isoformat() if quote_date is not None else None,
                "rates": getattr(self, "quote_rates", {}),
            },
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
        saved_quote = data.get("quote") if isinstance(data, dict) else None
        if isinstance(data, dict):
            entries = data.get("entries", [])
            self.calc_history = [
                str(h) for h in data.get("history", []) if isinstance(h, str)
            ]
            saved_last = data.get("last_result")
            if (
                isinstance(saved_last, (int, float))
                and not isinstance(saved_last, bool)
                and math.isfinite(saved_last)
            ):
                self.last_result = saved_last
            try:
                decimals = int(data.get("decimals", 2))
            except (TypeError, ValueError):
                decimals = 2
            self.decimals = max(0, min(10, decimals))
            self.decimals_var.set(str(self.decimals))
            palette = data.get("palette", "Windows 11")
            if palette in PALETTES:
                self.palette_name = palette
                self.palette_var.set(palette)
            self.topmost_var.set(bool(data.get("topmost", False)))
            try:
                transparency = float(data.get("transparency", 0.0))
            except (TypeError, ValueError):
                transparency = 0.0
            self.transparency = max(0.0, min(80.0, transparency))
            self.transparency_var.set(self.transparency)
            if "onboarding_completed" in data:
                self.onboarding_completed = bool(data.get("onboarding_completed"))
            else:
                self.onboarding_completed = bool(entries)
        else:
            entries = data
            self.calc_history = [e["detail"] for e in entries if e.get("kind") == "calc"]
            self.onboarding_completed = bool(entries)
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
        if isinstance(saved_quote, dict):
            try:
                quote_date = datetime.date.fromisoformat(
                    str(saved_quote.get("date"))
                )
            except (TypeError, ValueError):
                quote_date = None
            rates = clean_quote_rates(saved_quote.get("rates"))
            if quote_date is not None and rates:
                self.apply_quote(quote_date, rates, persist=False)
        self.apply_palette(persist=False, refresh=False)
        self.apply_topmost(persist=False)
        self.apply_transparency(persist=False)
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
            text=f"Respaldo exportado: {len(self.defs)} fórmula(s).", foreground=SUCCESS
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
            self.hidden_defs.difference_update(imported)
            self.refresh()
            self.save_defs()
            self.save_history()
            self.status.config(
                text=f"Se importaron {len(imported)} fórmula(s) desde el respaldo.",
                foreground=SUCCESS,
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
            self.hidden_defs.difference_update(imported)
            self.refresh()
            self.save_defs()
            self.save_history()
            message = f"Se importaron {len(imported)} fórmula(s)."
            if errors:
                message += f" Se omitieron {len(errors)} fila(s) inválida(s)."
            self.status.config(text=message, foreground=SUCCESS)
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
        self.status.config(text=f"Plantilla guardada en: {path}", foreground=SUCCESS)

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
            new_env, _new_missing = compute_all(new_defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.status.config(text=str(exc), foreground="red")
            return False
        except OverflowError:
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return False

        self.defs[name] = formula
        self.hidden_defs.discard(name)
        new_value = new_env.get(name)
        if (
            isinstance(new_value, (int, float))
            and not isinstance(new_value, bool)
            and not name == "_"
        ):
            self.last_result = new_value
        self.refresh()
        self.save_defs()
        self.save_history()
        self.status.config(text=f"'{name}' agregada correctamente", foreground=SUCCESS)
        return True

    def _sync_history(self):
        try:
            self.calc_combo.configure(values=list(self.calc_history))
        except Exception:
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

    def apply_topmost(self, _event=None, persist=True):
        """Deja la ventana siempre por encima de las demás (o lo quita).

        Es flotante, no modal: no bloquea el trabajo en otros programas.
        """
        try:
            self.root.attributes("-topmost", bool(self.topmost_var.get()))
        except tk.TclError:
            pass
        if persist:
            self.save_history()
        return "break"

    def apply_transparency(self, _event=None, persist=True):
        """Aplica el % de transparencia a la ventana (0% = opaca/normal).

        El alfa es 1 - porcentaje/100; se limita a 80% de transparencia
        para que la ventana nunca quede completamente invisible.
        """
        try:
            pct = float(self.transparency_var.get())
        except (AttributeError, TypeError, ValueError):
            pct = float(getattr(self, "transparency", 0.0))
        pct = max(0.0, min(80.0, pct))
        self.transparency = pct
        label = getattr(self, "transparency_value_label", None)
        if label is not None:
            try:
                label.configure(text=f"{int(round(pct))}%")
            except Exception:
                pass
        try:
            self.root.attributes("-alpha", 1.0 - pct / 100.0)
        except tk.TclError:
            pass
        if persist:
            self.save_history()
        return "break"

    def _adjust_tree_font(self, _event=None):
        """Achica la fuente de las tablas si la ventana se hace pequena.

        Prioridad: que Debe/Haber/Saldo no queden tapados al achicar la
        ventana. Tramos por ancho real de la tabla de Resultados.
        """
        tree = getattr(self, "res_tree", None)
        if tree is None:
            return
        try:
            width = tree.winfo_width()
        except Exception:
            return
        if width <= 1:
            return
        if width >= 620:
            size = 11
        elif width >= 520:
            size = 10
        elif width >= 430:
            size = 9
        else:
            size = 8
        if size != getattr(self, "_tree_font_size", 10):
            self._tree_font_size = size
            try:
                ttk.Style(self.root).configure("Treeview", font=("Segoe UI", size))
            except Exception:
                pass

    def _adjust_total_label(self, _event=None):
        """Que los totales Debe/Haber/Saldo nunca queden cortados.

        Achica la fuente por tramos de ancho y, si aun no entra, ajusta
        el wrap al ancho real de la tarjeta (puede ocupar dos lineas).
        """
        card = getattr(self, "total_card", None)
        label = getattr(self, "total_label", None)
        if card is None or label is None:
            return
        try:
            width = card.winfo_width()
        except Exception:
            return
        if width <= 1 or width == getattr(self, "_total_width", 0):
            return
        self._total_width = width
        if width >= 560:
            size = 15
        elif width >= 440:
            size = 13
        else:
            size = 11
        try:
            if size != getattr(self, "_total_font_size", 15):
                self._total_font_size = size
                label.configure(font=("Segoe UI", size, "bold"))
            label.configure(wraplength=max(200, width - 28))
        except Exception:
            pass

    def copy_row_amount(self, event=None):
        """Copia el monto resultante (Saldo) de la fila clickeada."""
        if event is None:
            return
        try:
            self.res_tree.focus_set()
        except Exception:
            pass
        try:
            if self.res_tree.identify_column(event.x) != "#5":
                return
            row_id = self.res_tree.identify_row(event.y)
            if not row_id:
                return
            _detail, value = self.rows[int(row_id)]
        except Exception:
            return
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            text = str(value)
        else:
            # Mismo redondeo visible, sin separadores de miles.
            text = f"{value:.{self.decimals}f}"
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
        except tk.TclError:
            return "break"
        self.status.config(text=f"Copiado: {text}", foreground=SUCCESS)
        return "break"

    def _copy_cursor(self, event=None):
        if event is None:
            return
        try:
            over_copy = self.res_tree.identify_column(event.x) == "#5" and bool(
                self.res_tree.identify_row(event.y)
            )
            self.res_tree.configure(cursor="hand2" if over_copy else "")
        except Exception:
            pass

    def _selected_variable_row(self):
        try:
            selected = self.res_tree.selection()
        except Exception:
            selected = ()
        if not selected:
            return None, None
        try:
            row_id = int(selected[0])
        except (TypeError, ValueError):
            return None, None
        for name, rid in self.row_names.items():
            if rid == row_id and name in self.defs:
                return row_id, name
        return row_id, None

    @staticmethod
    def _editable_variable_text(body, value=None):
        text = str(body or "").strip()
        try:
            parse_number(text)
            return text
        except ValueError:
            pass
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ):
            return number_to_formula_text(value)
        return text

    def edit_selected_variable(self, _event=None):
        """Abre edición en línea del valor de la variable de la fila (F2)."""
        if getattr(self, "_inline_edit", None) is not None:
            return "break"
        row_id, name = self._selected_variable_row()
        if row_id is None:
            self.status.config(
                text="Seleccioná la fila de una variable para editar su valor.",
                foreground="red",
            )
            return "break"
        if name is None:
            self.status.config(
                text="Solo se puede editar el valor de una variable definida.",
                foreground="red",
            )
            return "break"
        formula = self.defs.get(name)
        if formula is None or formula.kind != "var":
            self.status.config(
                text=f"'{name}' no es una variable editable.", foreground="red"
            )
            return "break"
        current_value = None
        try:
            env, _missing = compute_all(self.defs)
            current_value = env.get(name)
        except (ValueError, NameError, ZeroDivisionError, TypeError, OverflowError):
            pass
        initial = self._editable_variable_text(formula.body, current_value)
        return self._open_inline_variable_editor(row_id, name, initial)

    def _open_inline_variable_editor(self, row_id, name, initial):
        iid = str(row_id)
        try:
            self.res_tree.see(iid)
            self.res_tree.update_idletasks()
            bbox = self.res_tree.bbox(iid, "detalle")
        except Exception:
            bbox = None
        if not bbox:
            self.status.config(
                text=f"No se pudo abrir la edición de '{name}'.", foreground="red"
            )
            return "break"
        x, y, width, height = bbox
        colors = PALETTES[self.palette_name]
        frame = tk.Frame(
            self.res_tree,
            bg=colors["surface"],
            highlightbackground=colors["accent"],
            highlightcolor=colors["accent"],
            highlightthickness=1,
            bd=0,
        )
        label = tk.Label(
            frame,
            text=f"{name} =",
            bg=colors["surface"],
            fg=colors["fg"],
            font=("Segoe UI", 11),
            padx=2,
        )
        label.pack(side=tk.LEFT, padx=(6, 2))
        value_var = tk.StringVar(value=initial)
        entry = tk.Entry(
            frame,
            textvariable=value_var,
            relief=tk.FLAT,
            bd=0,
            bg=colors["surface"],
            fg=colors["fg"],
            insertbackground=colors["fg"],
            font=("Segoe UI", 11),
            highlightthickness=0,
        )
        entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6))
        frame.place(x=x, y=y, width=width, height=height)
        self._inline_edit = {
            "row_id": row_id,
            "name": name,
            "frame": frame,
            "entry": entry,
            "var": value_var,
        }
        entry.bind("<Return>", self._commit_inline_variable_edit)
        entry.bind("<KP_Enter>", self._commit_inline_variable_edit)
        entry.bind("<Escape>", self._cancel_inline_variable_edit)
        entry.bind("<FocusOut>", self._commit_inline_variable_edit)
        self.status.config(
            text=f"Editando '{name}': Enter guarda, Escape cancela.",
            foreground=colors["fg"],
        )
        try:
            entry.focus_force()
            entry.select_range(0, tk.END)
            entry.icursor(tk.END)
        except Exception:
            pass
        return "break"

    def _close_inline_variable_editor(self):
        info = getattr(self, "_inline_edit", None)
        self._inline_edit = None
        if info is not None:
            try:
                info["frame"].destroy()
            except Exception:
                pass

    def _commit_inline_variable_edit(self, _event=None):
        info = getattr(self, "_inline_edit", None)
        if info is None:
            return "break"
        name = info["name"]
        row_id = info["row_id"]
        text = info["var"].get()
        if self._apply_variable_value(name, text, row_id):
            self._close_inline_variable_editor()
        else:
            try:
                entry = info["entry"]
                entry.focus_set()
                entry.select_range(0, tk.END)
                entry.icursor(tk.END)
            except Exception:
                pass
        return "break"

    def _cancel_inline_variable_edit(self, _event=None):
        self._close_inline_variable_editor()
        self.status.config(
            text="", foreground=PALETTES[self.palette_name]["fg"]
        )
        return "break"

    def _recalculate_quote_values(self, quote_tokens):
        rates_by_iso = {}
        for token in quote_tokens:
            token_date = token["date"]
            iso = token_date.isoformat()
            if iso in rates_by_iso:
                continue
            rates = self._quote_rates_for_date(token_date)
            if not rates:
                return None, (
                    f"falta la cotización del {token_date.strftime('%d/%m/%Y')}"
                )
            rates_by_iso[iso] = rates
        values = {}
        for token in quote_tokens:
            rates = rates_by_iso[token["date"].isoformat()]
            info = rates.get(token["code"])
            label = QUOTE_LABELS.get(token["code"], token["code"].upper())
            if not isinstance(info, dict) or token["field"] not in info:
                return None, (
                    f"la cotización del "
                    f"{token['date'].strftime('%d/%m/%Y')} no incluye {label}"
                )
            try:
                values[token["token"]] = float(info[token["field"]])
            except (TypeError, ValueError):
                return None, (
                    f"valor de cotización inválido para '{token['token']}'"
                )
        return values, None

    def _recalculate_after_variable_edit(
        self, edited_row_id, new_defs_env, edited_value
    ):
        """Recalcula las filas de cálculo posteriores a la variable editada."""
        calc_env = dict(new_defs_env)
        calc_env.update(getattr(self, "quote_variables", {}) or {})
        name_by_id = {rid: name for name, rid in self.row_names.items()}
        amount_ids = set(self.amount_ids)
        running_last = edited_value
        updated = 0
        failures = []
        for row_id in sorted(self.rows):
            if row_id <= edited_row_id:
                continue
            detail, old_value = self.rows[row_id]
            if row_id in amount_ids:
                eval_env = dict(calc_env)
                eval_env["_"] = running_last
                try:
                    quote_tokens = find_quote_tokens(detail)
                except ValueError as exc:
                    failures.append((detail, str(exc)))
                    running_last = old_value
                    continue
                if quote_tokens:
                    token_values, quote_error = self._recalculate_quote_values(
                        quote_tokens
                    )
                    if token_values is None:
                        failures.append((detail, quote_error))
                        running_last = old_value
                        continue
                    eval_env.update(token_values)
                try:
                    new_value = eval_formula(detail, eval_env)
                except (
                    ValueError,
                    NameError,
                    ZeroDivisionError,
                    TypeError,
                ) as exc:
                    failures.append((detail, str(exc)))
                    running_last = old_value
                    continue
                except OverflowError:
                    failures.append((detail, "resultado demasiado grande"))
                    running_last = old_value
                    continue
                if (
                    isinstance(new_value, bool)
                    or not isinstance(new_value, (int, float))
                    or not math.isfinite(new_value)
                ):
                    failures.append(
                        (detail, "la expresión no devuelve un número válido")
                    )
                    running_last = old_value
                    continue
                self.rows[row_id] = (detail, new_value)
                running_last = new_value
                updated += 1
            else:
                name = name_by_id.get(row_id)
                if name in new_defs_env:
                    value = new_defs_env[name]
                    if (
                        isinstance(value, (int, float))
                        and not isinstance(value, bool)
                    ):
                        running_last = value
        self.last_result = running_last
        return updated, failures

    def _apply_variable_value(self, name, raw_text, row_id=None):
        formula = self.defs.get(name)
        if formula is None or formula.kind != "var":
            self.status.config(
                text=f"'{name}' no es una variable editable.", foreground="red"
            )
            return False
        text = str(raw_text or "").strip()
        if not text:
            self.status.config(
                text="Error: ingresa un valor numérico.", foreground="red"
            )
            return False
        try:
            value = eval_formula(text, {})
        except (
            ValueError,
            NameError,
            ZeroDivisionError,
            TypeError,
            OverflowError,
        ) as exc:
            self.status.config(text=str(exc), foreground="red")
            return False
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            self.status.config(
                text="Error: el valor debe ser un número.", foreground="red"
            )
            return False
        new_body = number_to_formula_text(value)
        new_defs = dict(self.defs)
        new_defs[name] = Formula("var", [], new_body)
        try:
            new_env, _new_missing = compute_all(new_defs)
        except (
            ValueError,
            NameError,
            ZeroDivisionError,
            TypeError,
        ) as exc:
            self.status.config(text=str(exc), foreground="red")
            return False
        except OverflowError:
            self.status.config(
                text="Error: resultado demasiado grande", foreground="red"
            )
            return False
        self.defs = new_defs
        new_value = new_env.get(name)
        if (
            row_id is None
            and name in self.row_names
        ):
            row_id = self.row_names[name]
        if row_id is not None:
            updated, failures = self._recalculate_after_variable_edit(
                row_id, new_env, new_value
            )
        else:
            updated, failures = 0, []
            self.last_result = new_value
        self.refresh()
        if row_id is not None:
            try:
                iid = str(row_id)
                if self.res_tree.exists(iid):
                    self.res_tree.selection_set(iid)
                    self.res_tree.focus(iid)
                    self.res_tree.see(iid)
            except Exception:
                pass
        self.save_defs()
        self.save_history()
        message = (
            f"'{name}' actualizado a {format_number(new_value, self.decimals)}."
        )
        if updated:
            message += f" {updated} cálculo(s) recalculado(s)."
        if failures:
            first_detail, first_error = failures[0]
            message += (
                f" No se pudieron recalcular {len(failures)} cálculo(s): "
                f"{first_error}"
            )
            self.status.config(text=message, foreground="orange")
        else:
            self.status.config(text=message, foreground=SUCCESS)
        return True

    def apply_palette(self, _event=None, persist=True, refresh=True):
        # CTkComboBox pasa el valor elegido como primer argumento.
        if isinstance(_event, str) and _event in PALETTES:
            self.palette_var.set(_event)
        name = self.palette_var.get()
        if name not in PALETTES:
            name = "Windows 11"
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
            foreground=[("selected", colors.get("accent_light", colors["accent"]))],
        )
        style.configure("TLabel", background=colors["bg"], foreground=colors["fg"])
        style.configure("Muted.TLabel", foreground=colors["muted"])
        style.configure("HeaderTitle.TLabel", background=colors["bg"], foreground=colors["fg"])
        style.configure("HeaderSub.TLabel", background=colors["bg"], foreground=colors["muted"])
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
        style.map(
            "Secondary.TButton",
            background=[("active", colors.get("hover", "#f3f2f1"))],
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
        try:
            self.root.configure(fg_color=colors["bg"])
        except Exception:
            self.root.configure(bg=colors["bg"])
        try:
            self.header.configure(fg_color=colors["bg"])
        except Exception:
            self.header.configure(bg=colors["bg"])
        topmost_check = getattr(self, "topmost_check", None)
        if topmost_check is not None:
            try:
                topmost_check.configure(
                    fg_color=colors["accent"],
                    hover_color=colors["accent_dark"],
                    border_color=colors["border"],
                    text_color=colors["fg"],
                    checkmark_color="#ffffff",
                )
            except Exception:
                topmost_check.configure(
                    bg=colors["bg"],
                    fg=colors["fg"],
                    activebackground=colors["bg"],
                    activeforeground=colors["fg"],
                    selectcolor=colors["surface"],
                )
        try:
            self.total_card.configure(fg_color=colors["accent_soft"])
        except Exception:
            self.total_card.configure(bg=colors["accent_soft"])
        try:
            self.total_label.configure(
                fg_color="transparent",
                text_color=colors.get("accent_light", colors["accent_dark"]),
            )
        except Exception:
            self.total_label.configure(
                bg=colors["accent_soft"],
                fg=colors.get("accent_light", colors["accent_dark"]),
            )
        # Recolorear los controles CustomTkinter registrados.
        for button in getattr(self, "_accent_buttons", []):
            try:
                button.configure(
                    fg_color=colors["accent"], hover_color=colors["accent_dark"]
                )
            except Exception:
                pass
        for button in getattr(self, "_secondary_buttons", []):
            try:
                button.configure(
                    fg_color=colors["surface"],
                    hover_color=colors.get("hover", "#f3f2f1"),
                    text_color=colors["fg"],
                    border_color=colors["border"],
                )
            except Exception:
                pass
        for label in getattr(self, "_muted_labels", []):
            try:
                label.configure(text_color=colors["muted"])
            except Exception:
                pass
        for label in getattr(self, "_fg_labels", []):
            try:
                label.configure(text_color=colors["fg"])
            except Exception:
                pass
        for entry in getattr(self, "_ctk_entries", []):
            try:
                entry.configure(
                    fg_color=colors["surface"],
                    border_color=colors["border"],
                    text_color=colors["fg"],
                )
            except Exception:
                pass
        for combo in getattr(self, "_ctk_combos", []):
            try:
                combo.configure(
                    fg_color=colors["surface"],
                    border_color=colors["border"],
                    button_color=colors["surface"],
                    button_hover_color=colors.get("hover", "#f3f2f1"),
                    dropdown_fg_color=colors["surface"],
                    dropdown_text_color=colors["fg"],
                    text_color=colors["fg"],
                )
            except Exception:
                pass
        highlighted = getattr(self, "_guide_highlighted", None)
        if highlighted is not None:
            self._style_guide_widget(highlighted, True)
        slider = getattr(self, "transparency_scale", None)
        if slider is not None:
            try:
                slider.configure(
                    progress_color=colors["accent"],
                    button_color=colors["accent"],
                    button_hover_color=colors["accent_dark"],
                    fg_color=colors["border"],
                )
            except Exception:
                pass
        notebook = getattr(self, "notebook", None)
        if notebook is not None:
            try:
                notebook.configure(
                    segmented_button_fg_color=colors["surface"],
                    segmented_button_selected_color=colors["accent"],
                    segmented_button_selected_hover_color=colors["accent_dark"],
                    segmented_button_unselected_color=colors["surface"],
                    segmented_button_unselected_hover_color=colors.get("hover", "#f3f2f1"),
                    text_color=colors["fg"],
                )
            except Exception:
                pass
        self.status_frame.configure(bg=colors["status_bg"])
        self.status.configure(bg=colors["status_bg"], fg=colors["fg"])
        self.res_tree.tag_configure("odd", background=colors["odd"])
        self.res_tree.tag_configure("even", background=colors["even"])
        self.res_tree.tag_configure(
            "guide_highlight", background="#ffcdd2", foreground="#b71c1c"
        )
        self.def_tree.tag_configure("odd", background=colors["odd"])
        self.def_tree.tag_configure("even", background=colors["even"])
        quote_tree = getattr(self, "quote_tree", None)
        if quote_tree is not None:
            quote_tree.tag_configure("odd", background=colors["odd"])
            quote_tree.tag_configure("even", background=colors["even"])
        if refresh:
            self.refresh()
        if persist:
            self.save_history()
        return "break"

    def _fill_history(self, text):
        self.calc_text.set(text)
        entry = self._combo_entry()
        if entry is not None:
            try:
                entry.icursor(tk.END)
                entry.selection_range(0, tk.END)
            except Exception:
                pass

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

    def open_first_steps(self, _event=None):
        """Muestra una guía paso a paso para usuarios nuevos."""
        if self.guide_window is not None:
            try:
                self.guide_window.focus_force()
                self.guide_window.lift()
                return "break"
            except tk.TclError:
                self.guide_window = None

        steps = (
            (
                "Bienvenido a Calculadora de Fórmulas",
                "Resultados",
                None,
                None,
                "Esta herramienta sirve para definir fórmulas contables o de "
                "uso diario y aplicar cálculos rápidamente.\n\n"
                "Tiene dos pestañas principales: Definición (donde creás las "
                "fórmulas) y Resultados (donde calculás y ves los montos).\n\n"
                "Esta guía te acompaña paso a paso: cuando corresponda, el "
                "campo a usar queda resaltado y con un valor de ejemplo ya "
                "cargado. Podés cerrarla cuando quieras y volver a abrirla con "
                "el botón «Primeros pasos».",
            ),
            (
                "Paso 1: Definir un valor o fórmula",
                "Definición",
                "def_entry",
                "monto = 110000",
                "En la pestaña Definición escribí una fórmula con el formato:\n"
                "nombre = expresión o valor\n\n"
                "El campo resaltado ya tiene el ejemplo «monto = 110000». "
                "Presioná Enter para agregarlo: se creará una fila con ese "
                "valor en la pestaña Resultados.\n\n"
                "Otros ejemplos: total = 1500 + 250 | IVA5 = monto / 21",
            ),
            (
                "Paso 2: Fórmulas con parámetros",
                "Definición",
                "def_entry",
                "IVA10 = monto / 11",
                "La fórmula IVA10 = monto / 11 recibe el parámetro monto. El "
                "campo resaltado la muestra lista para agregar: presioná Enter "
                "si todavía no la agregaste.\n\n"
                "Luego usala desde Calcular escribiendo, por ejemplo, "
                "IVA10(110000).\n\n"
                "Desde esta pestaña podés buscar y ordenar fórmulas, importar "
                "desde Excel, importar/exportar respaldos y descargar una "
                "plantilla.",
            ),
            (
                "Paso 3: Calcular y agregar filas",
                "Resultados",
                "calc_combo",
                "IVA10(110000)",
                "En la pestaña Resultados escribí en Calcular:\n"
                "• Un número o expresión: 1500 + 250\n"
                "• Una llamada con parámetros: IVA10(110000)\n\n"
                "El campo resaltado ya tiene el ejemplo «IVA10(110000)». "
                "Asegurate de haber definido IVA10 en el paso anterior y "
                "presioná Enter o el botón «=». La fila y el monto resultante "
                "quedarán resaltados en la tabla y también se mostrarán acá "
                "abajo.\n\n"
                "Con las flechas ↑ y ↓ del teclado podés recorrer el historial "
                "de cálculos.",
            ),
            (
                "Paso 4: Leer y organizar los resultados",
                "Resultados",
                None,
                None,
                "Cada fila muestra:\n"
                "• Debe: montos positivos\n"
                "• Haber: montos negativos\n"
                "• Saldo: el importe resultante\n\n"
                "Abajo se muestran los totales Debe, Haber y Saldo. Podés "
                "cambiar el orden (más nuevo o más viejo), la cantidad de "
                "decimales y la paleta de colores.\n\n"
                "Hacé clic en ⧉ para copiar el Saldo de una fila.",
            ),
            (
                "Paso 5: Editar la lista de resultados",
                "Resultados",
                None,
                None,
                "Podés seleccionar una o varias filas (con Ctrl o Shift) y "
                "presionar Suprimir/Delete para eliminarlas.\n\n"
                "El botón «Limpiar montos» borra todas las filas de cálculo y "
                "oculta las fórmulas de la tabla sin eliminar sus definiciones.\n\n"
                "Todo se guarda automáticamente para la próxima vez que abras "
                "la calculadora.",
            ),
            (
                "Paso 6: Atajos y opciones de ventana",
                "Resultados",
                None,
                None,
                "• Ctrl+K abre la búsqueda rápida de fórmulas.\n"
                "• «Siempre visible» mantiene la ventana por encima de otros "
                "programas.\n"
                "• El control de transparencia permite dejar la ventana más "
                "discreta.\n\n"
                "¡Listo! Ya conocés lo esencial. Podés practicar ahora mismo o "
                "cerrar la guía y volver cuando quieras con «Primeros pasos».",
            ),
        )

        window = ctk.CTkToplevel(self.root)
        self.guide_window = window
        window.title("Primeros pasos")
        width, height = 460, 500
        try:
            self.root.update_idletasks()
            rx = self.root.winfo_rootx()
            ry = self.root.winfo_rooty()
            rw = self.root.winfo_width()
            rh = self.root.winfo_height()
            sw = window.winfo_screenwidth()
            sh = window.winfo_screenheight()
            gap = 12
            self._guide_saved_root_pos = None
            if rx + rw + gap + width + 10 <= sw:
                x = rx + rw + gap
                y = ry + max(0, (rh - height) // 2)
            elif rx - gap - width >= 10:
                x = rx - gap - width
                y = ry + max(0, (rh - height) // 2)
            elif rw + gap + width + 20 <= sw:
                new_rx = 10
                new_ry = max(10, ry)
                self._guide_saved_root_pos = (rx, ry)
                self.root.geometry(f"+{new_rx}+{new_ry}")
                x = new_rx + rw + gap
                y = new_ry + max(0, (rh - height) // 2)
            else:
                x = rx + 10
                y = ry + rh - height - 20
            x = max(10, min(x, sw - width - 10))
            y = max(10, min(y, sh - height - 50))
            window.geometry(f"{width}x{height}+{x}+{y}")
        except Exception:
            window.geometry(f"{width}x{height}")
        window.minsize(400, 370)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_first_steps)

        body = ctk.CTkFrame(window, fg_color="transparent")
        body.pack(fill=tk.BOTH, expand=True, padx=20, pady=18)
        step_label = self._muted_label(body, "")
        step_label.pack(anchor=tk.W)
        title_label = self._fg_label(body, "", font=("Segoe UI", 16, "bold"))
        title_label.pack(anchor=tk.W, pady=(2, 0))
        body_label = self._fg_label(
            body,
            "",
            font=("Segoe UI", 12),
            justify="left",
            anchor="w",
            wraplength=400,
        )
        body_label.pack(anchor=tk.W, fill=tk.BOTH, expand=True, pady=(8, 10))

        result_card = ctk.CTkFrame(body, fg_color="#ffcdd2", corner_radius=8)
        result_title = ctk.CTkLabel(
            result_card,
            text="",
            text_color="#b71c1c",
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        )
        result_title.pack(fill=tk.X, padx=10, pady=(8, 2))
        result_grid = ctk.CTkFrame(result_card, fg_color="transparent")
        result_grid.pack(fill=tk.X, padx=10, pady=(0, 8))
        result_grid.grid_columnconfigure(0, weight=2)
        for col in (1, 2, 3):
            result_grid.grid_columnconfigure(col, weight=1)
        headers = ("Detalle", "Debe", "Haber", "Saldo")
        for col, header in enumerate(headers):
            ctk.CTkLabel(
                result_grid,
                text=header,
                text_color="#b71c1c",
                font=("Segoe UI", 10, "bold"),
                anchor="w" if col == 0 else "e",
            ).grid(row=0, column=col, sticky="ew", padx=(0, 6) if col < 3 else 0)
        result_cells = {}
        for col, key in enumerate(("detail", "debe", "haber", "saldo")):
            cell = ctk.CTkLabel(
                result_grid,
                text="",
                text_color="#b71c1c",
                font=("Segoe UI", 11, "bold"),
                anchor="w" if col == 0 else "e",
            )
            cell.grid(row=1, column=col, sticky="ew", padx=(0, 6) if col < 3 else 0)
            result_cells[key] = cell

        footer = ctk.CTkFrame(body, fg_color="transparent")
        footer.pack(fill=tk.X, pady=(8, 0))
        self._ctk_button(
            footer,
            "Omitir",
            self.close_first_steps,
            kind="secondary",
            width=90,
            height=34,
        ).pack(side=tk.LEFT)
        next_button = self._ctk_button(
            footer, "Siguiente", self._guide_next, width=120, height=34
        )
        next_button.pack(side=tk.RIGHT)
        prev_button = self._ctk_button(
            footer,
            "Anterior",
            self._guide_prev,
            kind="secondary",
            width=110,
            height=34,
        )
        prev_button.pack(side=tk.RIGHT, padx=(0, 8))

        self._guide_ui = {
            "steps": steps,
            "step_label": step_label,
            "title_label": title_label,
            "body_label": body_label,
            "result_card": result_card,
            "result_title": result_title,
            "result_cells": result_cells,
            "footer": footer,
            "prev_button": prev_button,
            "next_button": next_button,
        }
        window.bind("<Escape>", self.close_first_steps)
        window.bind("<Left>", lambda e: self._guide_prev())
        window.bind("<Right>", lambda e: self._guide_next())
        self.guide_step = 0
        self._show_guide_step(0)
        try:
            window.lift()
            window.focus_force()
        except tk.TclError:
            pass
        return "break"

    def _show_guide_step(self, index):
        guide_ui = getattr(self, "_guide_ui", None)
        window = self.guide_window
        if guide_ui is None or window is None:
            return
        steps = guide_ui["steps"]
        index = max(0, min(index, len(steps) - 1))
        previous_step = self.guide_step
        self.guide_step = index
        title, tab, focus_attr, example, text = steps[index]
        if index == 0:
            step_text = "Bienvenida"
        else:
            step_text = f"Paso {index} de {len(steps) - 1}"
        try:
            guide_ui["step_label"].configure(text=step_text)
            guide_ui["title_label"].configure(text=title)
            guide_ui["body_label"].configure(text=text)
            guide_ui["prev_button"].configure(
                state="normal" if index > 0 else "disabled"
            )
            guide_ui["next_button"].configure(
                text="Finalizar" if index == len(steps) - 1 else "Siguiente"
            )
        except Exception:
            return
        if tab:
            try:
                self.notebook.set(tab)
            except Exception:
                pass
        self._refresh_guide_result_card()
        target = getattr(self, focus_attr, None) if focus_attr else None
        previous = getattr(self, "_guide_highlighted", None)
        if previous is not None and previous is not target:
            self._style_guide_widget(previous, False)
            self._guide_highlighted = None
        if target is not None:
            if example:
                self._set_guide_example(target, example)
            self._style_guide_widget(target, True)
            self._guide_highlighted = target
            self._focus_guide_widget(target)
        else:
            self._guide_highlighted = None
        if (
            self._guide_result_row is not None
            and (previous_step <= 3) != (index <= 3)
        ):
            self.refresh()

    def _style_guide_widget(self, widget, active):
        """Resalta (o restaura) el campo enfocado por la guía."""
        colors = PALETTES[self.palette_name]
        try:
            if widget is getattr(self, "calc_combo", None):
                if active:
                    widget.configure(
                        border_color="#d32f2f",
                        border_width=3,
                        fg_color="#ffebee",
                        button_color="#ffebee",
                        button_hover_color="#ffcdd2",
                    )
                else:
                    widget.configure(
                        border_color=colors["border"],
                        border_width=1,
                        fg_color=colors["surface"],
                        button_color=colors["surface"],
                        button_hover_color=colors.get("hover", "#f3f2f1"),
                    )
            else:
                if active:
                    widget.configure(
                        border_color="#d32f2f",
                        border_width=3,
                        fg_color="#ffebee",
                    )
                else:
                    widget.configure(
                        border_color=colors["border"],
                        border_width=1,
                        fg_color=colors["surface"],
                    )
        except Exception:
            pass

    def _guide_variable(self, target):
        if target is getattr(self, "calc_combo", None):
            return self.calc_text
        return self.entry_text

    def _set_guide_example(self, target, example):
        """Carga el valor de ejemplo solo si el campo está vacío o en ejemplo."""
        variable = self._guide_variable(target)
        try:
            current = variable.get().strip()
        except Exception:
            current = ""
        if current == "" or current in self._guide_examples:
            variable.set(example)

    def _focus_guide_widget(self, widget):
        entry = widget
        if widget is getattr(self, "calc_combo", None):
            entry = self._combo_entry() or widget
        inner = getattr(entry, "_entry", None)
        if inner is not None:
            entry = inner
        try:
            entry.focus_set()
        except Exception:
            try:
                widget.focus_set()
            except Exception:
                pass
        try:
            entry.selection_range(0, tk.END)
            entry.icursor(tk.END)
        except Exception:
            pass

    def _guide_prev(self):
        self._show_guide_step(self.guide_step - 1)
        return "break"

    def _guide_next(self):
        guide_ui = getattr(self, "_guide_ui", None)
        if guide_ui is None:
            return "break"
        if self.guide_step >= len(guide_ui["steps"]) - 1:
            self.close_first_steps()
        else:
            self._show_guide_step(self.guide_step + 1)
        return "break"

    def _refresh_guide_result_card(self):
        """Muestra la vista previa de la fila que se inserta en Resultados."""
        guide_ui = getattr(self, "_guide_ui", None)
        if guide_ui is None or self.guide_window is None:
            return
        card = guide_ui.get("result_card")
        title = guide_ui.get("result_title")
        cells = guide_ui.get("result_cells")
        footer = guide_ui.get("footer")
        if card is None or title is None or not cells or footer is None:
            return
        row_id = self._guide_result_row
        if row_id in self.rows and self.guide_step == 3:
            detail, value = self.rows[row_id]
            title_text = "Resultado insertado en la tabla de Resultados:"
        elif self.guide_step == 3:
            detail = "IVA10(110000)"
            value = 110000 / 11
            title_text = "Ejemplo de fila que se insertará en Resultados:"
        else:
            try:
                card.pack_forget()
            except Exception:
                pass
            return
        debe, haber, saldo = split_debe_haber_saldo(value, self.decimals)
        try:
            title.configure(text=title_text)
            cells["detail"].configure(text=detail)
            cells["debe"].configure(text=debe)
            cells["haber"].configure(text=haber)
            cells["saldo"].configure(text=saldo)
            card.pack(fill=tk.X, pady=(0, 8), before=footer)
        except Exception:
            pass

    def _is_guide_result_example(self, text):
        """True si el texto coincide con el ejemplo de cálculo de la guía."""
        guide_ui = getattr(self, "_guide_ui", None)
        if self.guide_window is None or guide_ui is None:
            return False
        steps = guide_ui.get("steps", ())
        if not (0 <= self.guide_step < len(steps)):
            return False
        example = steps[self.guide_step][3]
        if not example:
            return False
        normalize = lambda s: re.sub(r"\s+", "", s).casefold()
        return normalize(text) == normalize(example)

    def _clear_guide_result_highlight(self):
        if self._guide_result_row is None:
            return False
        self._guide_result_row = None
        return True

    def close_first_steps(self, _event=None):
        highlighted = getattr(self, "_guide_highlighted", None)
        if highlighted is not None:
            self._style_guide_widget(highlighted, False)
            self._guide_highlighted = None
        if self.guide_window is not None:
            try:
                self.guide_window.destroy()
            except tk.TclError:
                pass
        self.guide_window = None
        self._guide_ui = None
        saved_pos = getattr(self, "_guide_saved_root_pos", None)
        self._guide_saved_root_pos = None
        if saved_pos is not None:
            try:
                self.root.geometry(f"+{saved_pos[0]}+{saved_pos[1]}")
            except Exception:
                pass
        had_result_highlight = self._clear_guide_result_highlight()
        if had_result_highlight:
            self.refresh()
        if not self.onboarding_completed:
            self.onboarding_completed = True
            self.save_history()
        return "break"

    def open_formula_search(self, _event=None):
        try:
            current_tab = self.notebook.get()
        except Exception:
            current_tab = "Resultados" if self.notebook.select() == str(self.results_tab) else ""
        if current_tab != "Resultados":
            return "break"
        if self.formula_search_window is not None:
            try:
                self.formula_search_window.focus_force()
                return "break"
            except tk.TclError:
                self.formula_search_window = None

        window = ctk.CTkToplevel(self.root)
        self.formula_search_window = window
        window.title("Buscar fórmula")
        window.geometry("620x420")
        window.minsize(480, 280)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_formula_search)

        body = ctk.CTkFrame(window, fg_color="transparent")
        body.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        self._fg_label(body, "Buscar fórmula", font=("Segoe UI", 16, "bold")).pack(anchor=tk.W)
        self._muted_label(
            body,
            "Escribí un nombre o parte de la fórmula. Enter inserta la fórmula en Calcular.",
        ).pack(anchor=tk.W, pady=(4, 8))

        query = tk.StringVar()
        search_entry = self._ctk_entry(body, textvariable=query, height=38, font_size=14)
        search_entry.pack(fill=tk.X, pady=(0, 10))

        tree_body = ctk.CTkFrame(body, fg_color="transparent")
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
        search_colors = PALETTES[self.palette_name]
        tree.tag_configure("odd", background=search_colors["odd"])
        tree.tag_configure("even", background=search_colors["even"])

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

        def insert_selected(_event=None, use_first=False):
            if use_first:
                refresh_search()
                children = tree.get_children()
                if not children:
                    return "break"
                selected = (children[0],)
            else:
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
            self._combo_cursor_end()
            self.close_formula_search()
            return "break"

        search_entry.bind("<KeyRelease>", refresh_search)
        search_entry.bind("<Down>", move_to_results)
        search_entry.bind("<Return>", lambda _event: insert_selected(use_first=True))
        tree.bind("<Return>", insert_selected)
        tree.bind("<Double-1>", insert_selected)
        window.bind("<Escape>", self.close_formula_search)
        refresh_search()

        def focus_search_entry():
            target = getattr(search_entry, "_entry", None) or search_entry
            try:
                target.focus_set()
                target.focus_force()
            except tk.TclError:
                pass

        window.grab_set()
        window.lift()
        focus_search_entry()
        window.after_idle(focus_search_entry)
        window.after(100, focus_search_entry)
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

        window = ctk.CTkToplevel(self.root)
        self.parameter_window = window
        window.title(f"Parámetros de {name}")
        try:
            screen_height = self.root.winfo_screenheight()
        except Exception:
            screen_height = 800
        max_height = max(360, min(640, screen_height - 140))
        window_height = min(max_height, 230 + max(1, len(params)) * 64)
        window.geometry(f"480x{window_height}")
        window.minsize(400, 260)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", self.close_parameter_form)

        body = ctk.CTkFrame(window, fg_color="transparent")
        body.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        self._fg_label(
            body,
            f"Cargar datos para {name}",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor=tk.W)
        self._muted_label(
            body,
            "Completá todos los parámetros para ejecutar el cálculo. "
            "Enter pasa al siguiente; Esc cancela.",
        ).pack(anchor=tk.W, pady=(4, 8))

        # Pie fijo: el error y los botones quedan siempre visibles aunque
        # haya muchos parámetros y la lista tenga que desplazarse.
        footer = ctk.CTkFrame(body, fg_color="transparent")
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(8, 0))
        error_label = ctk.CTkLabel(footer, text="", text_color=DANGER)
        error_label.pack(anchor=tk.W)
        buttons_row = ctk.CTkFrame(footer, fg_color="transparent")
        buttons_row.pack(fill=tk.X, pady=(8, 0))
        self._ctk_button(
            buttons_row,
            "Calcular",
            lambda: submit(),
            width=120,
            height=38,
        ).pack(side=tk.RIGHT)
        self._ctk_button(
            buttons_row,
            "Cancelar",
            self.close_parameter_form,
            kind="secondary",
            width=110,
            height=38,
        ).pack(side=tk.RIGHT, padx=(0, 8))

        scroll_cls = getattr(ctk, "CTkScrollableFrame", None)
        if scroll_cls is not None:
            params_container = scroll_cls(body, fg_color="transparent")
        else:
            params_container = ctk.CTkFrame(body, fg_color="transparent")
        params_container.pack(fill=tk.BOTH, expand=True, pady=(2, 0))

        values = {}
        entries = []
        for param in params:
            row = ctk.CTkFrame(params_container, fg_color="transparent")
            row.pack(fill=tk.X, padx=4, pady=(0, 8))
            self._fg_label(row, f"{param}:").pack(anchor=tk.W)
            value = tk.StringVar()
            values[param] = value
            entry = self._ctk_entry(row, textvariable=value, height=36, font_size=14)
            entry.pack(fill=tk.X, pady=(2, 0))
            entries.append(entry)

        def focus_next(index):
            if index + 1 < len(entries):
                entries[index + 1].focus_set()
            else:
                submit()
            return "break"

        for index, entry in enumerate(entries):
            entry.bind("<Return>", lambda _event, idx=index: focus_next(idx))

        def submit(_event=None):
            if self.parameter_window is not window:
                return "break"
            raw_values = [values[param].get().strip() for param in params]
            for idx, raw in enumerate(raw_values):
                if not raw:
                    error_label.configure(
                        text=f"Completá el parámetro '{params[idx]}'."
                    )
                    try:
                        entries[idx].focus_set()
                    except Exception:
                        pass
                    return "break"
            error_label.configure(text="")
            try:
                env, _missing = compute_all(self.defs)
                env = self._env_with_last_result(env)
                args = [eval_formula(value, env) for value in raw_values]
            except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
                error_label.configure(text=str(exc))
                return "break"
            except OverflowError:
                error_label.configure(text="Error: resultado demasiado grande")
                return "break"
            if not all(isinstance(value, (int, float)) for value in args):
                error_label.configure(text="Cada parámetro debe devolver un número.")
                return "break"
            expression = f"{name}({', '.join(raw_values)})"
            self.close_parameter_form()
            self.calc_text.set(expression)
            self.do_calc()
            self.root.after_idle(self._focus_calc)
            self.root.after(50, self._focus_calc)
            return "break"

        window.bind("<Return>", submit)
        window.bind("<Control-Return>", submit)
        window.bind("<Escape>", self.close_parameter_form)
        window.grab_set()
        if entries:
            entries[0].focus_set()
            window.after(100, lambda: entries[0].focus_set())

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
            self._combo_cursor_end()
        except tk.TclError:
            pass

    def _refresh_quote_table(self):
        tree = getattr(self, "quote_tree", None)
        if tree is None:
            return
        for item in tree.get_children():
            tree.delete(item)
        for idx, (code, info) in enumerate(self.quote_rates.items()):
            label = QUOTE_LABELS.get(code, code.upper())
            tag = "odd" if idx % 2 else "even"
            tree.insert(
                "",
                tk.END,
                values=(
                    f"{label} ({code.upper()})",
                    format_number(info["purchase"], 2),
                    format_number(info["sale"], 2),
                ),
                tags=(tag,),
            )

    def apply_quote(self, quote_date, rates, persist=True):
        """Activa una cotización y sus variables (dolar_compra, etc.)."""
        rates = clean_quote_rates(rates)
        if quote_date is None or not rates:
            return False
        self.quote_date = quote_date
        self.quote_rates = rates
        self.quote_variables = quote_variables(rates)
        cache = getattr(self, "quote_cache", None)
        if cache is None:
            cache = self.quote_cache = {}
        cache[quote_date.isoformat()] = rates
        self.quote_date_var.set(quote_date.strftime("%d/%m/%Y"))
        self._refresh_quote_table()
        info_label = getattr(self, "quote_info_label", None)
        if info_label is not None:
            try:
                info_label.configure(
                    text=(
                        f"Cotización del {quote_date.strftime('%d/%m/%Y')} "
                        f"cargada ({len(rates)} moneda(s))."
                    )
                )
            except Exception:
                pass
        if persist:
            self.save_history()
        return True

    def _set_quote_loading(self, loading):
        self._quote_loading = bool(loading)
        button = getattr(self, "quote_button", None)
        if button is not None:
            try:
                button.configure(
                    state="disabled" if loading else "normal",
                    text="Consultando..." if loading else "Consultar",
                )
            except Exception:
                pass

    def query_quote(self, _event=None):
        if getattr(self, "_quote_loading", False):
            return
        try:
            quote_date = parse_quote_date(self.quote_date_var.get())
        except ValueError as exc:
            self.status.config(text=str(exc), foreground="red")
            return
        self._set_quote_loading(True)
        self.status.config(
            text=f"Consultando cotización del {quote_date.strftime('%d/%m/%Y')}...",
            foreground=PALETTES[self.palette_name]["fg"],
        )
        results = queue.Queue()

        def worker():
            try:
                rates = fetch_quote(quote_date)
            except Exception as exc:
                results.put((False, str(exc)))
            else:
                results.put((True, rates))

        threading.Thread(target=worker, daemon=True).start()
        self._poll_quote_result(quote_date, results)

    def _poll_quote_result(self, quote_date, results):
        try:
            ok, payload = results.get_nowait()
        except queue.Empty:
            try:
                self.root.after(
                    80, lambda: self._poll_quote_result(quote_date, results)
                )
            except Exception:
                self._set_quote_loading(False)
            return
        self._finish_quote_query(quote_date, ok, payload)

    def _finish_quote_query(self, quote_date, ok, payload):
        self._set_quote_loading(False)
        if not ok:
            self.status.config(text=str(payload), foreground="red")
            return
        if self.apply_quote(quote_date, payload, persist=True):
            self.status.config(
                text=(
                    f"Cotización del {quote_date.strftime('%d/%m/%Y')} cargada. "
                    "En Resultados probá: 1000 * dolar_venta"
                ),
                foreground=SUCCESS,
            )
        else:
            self.status.config(
                text="La respuesta no contiene cotizaciones válidas.",
                foreground="red",
            )

    def _quote_rates_for_date(self, quote_date):
        iso = quote_date.isoformat()
        cache = getattr(self, "quote_cache", None) or {}
        rates = cache.get(iso)
        if rates:
            return rates
        if (
            getattr(self, "quote_date", None) == quote_date
            and getattr(self, "quote_rates", None)
        ):
            return self.quote_rates
        return None

    def _token_values_from_rates(self, quote_tokens, rates_by_iso):
        values = {}
        for token in quote_tokens:
            iso = token["date"].isoformat()
            rates = rates_by_iso.get(iso) or {}
            info = rates.get(token["code"])
            if not isinstance(info, dict) or token["field"] not in info:
                label = QUOTE_LABELS.get(token["code"], token["code"].upper())
                self.status.config(
                    text=(
                        f"La cotización del "
                        f"{token['date'].strftime('%d/%m/%Y')} no incluye {label}."
                    ),
                    foreground="red",
                )
                return None
            try:
                values[token["token"]] = float(info[token["field"]])
            except (TypeError, ValueError):
                self.status.config(
                    text=(
                        f"Valor de cotización inválido para "
                        f"'{token['token']}'."
                    ),
                    foreground="red",
                )
                return None
        return values

    def _calc_with_quote_tokens(self, text, env, quote_tokens):
        cached_rates = {}
        missing_dates = []
        for token in quote_tokens:
            quote_date = token["date"]
            iso = quote_date.isoformat()
            if iso in cached_rates or any(
                pending == quote_date for pending in missing_dates
            ):
                continue
            rates = self._quote_rates_for_date(quote_date)
            if rates:
                cached_rates[iso] = rates
            else:
                missing_dates.append(quote_date)
        if not missing_dates:
            token_values = self._token_values_from_rates(quote_tokens, cached_rates)
            if token_values is None:
                return
            eval_env = dict(env)
            eval_env.update(token_values)
            self._evaluate_calc(text, eval_env)
            return
        self._calc_loading = True
        dates_text = ", ".join(
            quote_date.strftime("%d/%m/%Y") for quote_date in missing_dates
        )
        self.status.config(
            text=f"Consultando cotización de {dates_text}...",
            foreground=PALETTES[self.palette_name]["fg"],
        )
        results = queue.Queue()

        def worker():
            fetched = {}
            try:
                for quote_date in missing_dates:
                    fetched[quote_date.isoformat()] = fetch_quote(quote_date)
            except Exception as exc:
                results.put((False, str(exc)))
            else:
                results.put((True, fetched))

        threading.Thread(target=worker, daemon=True).start()
        self._poll_quote_calc_result(
            text, env, quote_tokens, cached_rates, results
        )

    def _poll_quote_calc_result(
        self, text, env, quote_tokens, cached_rates, results
    ):
        try:
            ok, payload = results.get_nowait()
        except queue.Empty:
            try:
                self.root.after(
                    80,
                    lambda: self._poll_quote_calc_result(
                        text, env, quote_tokens, cached_rates, results
                    ),
                )
            except Exception:
                self._calc_loading = False
            return
        self._calc_loading = False
        if not ok:
            self.status.config(text=str(payload), foreground="red")
            return
        cache = getattr(self, "quote_cache", None)
        if cache is None:
            cache = self.quote_cache = {}
        cache.update(payload)
        rates_by_iso = dict(cached_rates)
        rates_by_iso.update(payload)
        token_values = self._token_values_from_rates(quote_tokens, rates_by_iso)
        if token_values is None:
            return
        eval_env = dict(env)
        eval_env.update(token_values)
        self._evaluate_calc(text, eval_env)

    def _env_with_last_result(self, env):
        if self.last_result is None:
            return env
        result_env = dict(env)
        result_env["_"] = self.last_result
        return result_env

    def _evaluate_calc(self, text, env):
        try:
            value = eval_formula(text, env)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.status.config(text=str(exc), foreground="red")
            return
        except OverflowError:
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return
        if isinstance(value, (int, float)):
            self.last_result = value
            row_id = self.add_row(text, value)
            self.amount_ids.append(row_id)
            if self._is_guide_result_example(text):
                self._guide_result_row = row_id
            self.calc_history.append(text)
            self._sync_history()
            self.calc_text.set("")
            self.refresh()
            if self._guide_result_row == row_id:
                try:
                    self.res_tree.see(str(row_id))
                except Exception:
                    pass
                self._refresh_guide_result_card()
            self.save_history()
            self.status.config(text=f"= {format_number(value, self.decimals)}", foreground=SUCCESS)
        else:
            self.status.config(text="Error: la expresión no devuelve un número", foreground="red")

    def do_calc(self):
        text = self.calc_text.get().strip()
        if not text:
            return
        if getattr(self, "_calc_loading", False):
            self.status.config(
                text="Esperá a que termine la consulta de cotización en curso.",
                foreground="red",
            )
            return
        if "=" in text:
            if self.add_definition(text):
                self.calc_history.append(text)
                self._sync_history()
                self.calc_text.set("")
            return
        try:
            quote_tokens = find_quote_tokens(text)
        except ValueError as exc:
            self.status.config(text=str(exc), foreground="red")
            return
        try:
            env, _missing = compute_all(self.defs)
            env.update(getattr(self, "quote_variables", {}) or {})
            env = self._env_with_last_result(env)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.status.config(text=str(exc), foreground="red")
            return
        except OverflowError:
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return
        if quote_tokens:
            self._calc_with_quote_tokens(text, env, quote_tokens)
            return
        self._evaluate_calc(text, env)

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
        self.last_result = None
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
            self.total_label.configure(text="")
            self.status.config(text="", foreground=PALETTES[self.palette_name]["fg"])
            return
        try:
            env, missing = compute_all(self.defs)
        except (ValueError, NameError, ZeroDivisionError, TypeError) as exc:
            self.total_label.configure(text="")
            self.status.config(text=str(exc), foreground="red")
            return
        except OverflowError:
            self.total_label.configure(text="")
            self.status.config(text="Error: resultado demasiado grande", foreground="red")
            return
        def_entries = list(self.defs.items())
        query = self.def_search_var.get().strip().casefold()
        if query:
            def_entries = [
                (name, formula)
                for name, formula in def_entries
                if query in name.casefold()
            ]
        sort_mode = self.def_sort_var.get()
        if sort_mode == "Nombre A → Z":
            def_entries.sort(key=lambda item: item[0].casefold())
        elif sort_mode == "Nombre Z → A":
            def_entries.sort(key=lambda item: item[0].casefold(), reverse=True)
        for idx, (name, formula) in enumerate(def_entries):
            tag = "odd" if idx % 2 else "even"
            self.def_tree.insert(
                "", tk.END, values=(display_formula(name, formula),), tags=(tag,)
            )
        for name, formula in self.defs.items():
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
            debe, haber, saldo = split_debe_haber_saldo(value, self.decimals)
            guide_highlight_visible = (
                self.guide_window is None or self.guide_step <= 3
            )
            row_tag = (
                "guide_highlight"
                if row_id == self._guide_result_row and guide_highlight_visible
                else tag
            )
            self.res_tree.insert(
                "",
                tk.END,
                iid=str(row_id),
                values=(detail, debe, haber, saldo, "⧉"),
                tags=(row_tag,),
            )
        total_debe = sum(
            value for _detail, value in self.rows.values() if value > 0
        )
        total_haber = sum(
            -value for _detail, value in self.rows.values() if value < 0
        )
        total_saldo = total_debe - total_haber
        self.total_label.configure(
            text=(
                f"Debe: {format_number(total_debe, self.decimals)}"
                f"   |   Haber: {format_number(total_haber, self.decimals)}"
                f"   |   Saldo: {format_number(total_saldo, self.decimals)}"
            )
        )
        if missing:
            first = next(iter(missing))
            deps = missing[first]
            msg = f"Falta definir: {', '.join(deps)}" if deps else f"Dependencia circular en: {first}"
            self.status.config(text=msg, foreground="orange")
        else:
            self.status.config(text="", foreground=PALETTES[self.palette_name]["fg"])

    def delete_selected_rows(self, _event=None):
        """Elimina las filas seleccionadas de la tabla de resultados."""
        try:
            selected = self.res_tree.selection()
        except Exception:
            selected = ()
        if not selected:
            return "break"
        selected_ids = set()
        for item in selected:
            try:
                selected_ids.add(int(item))
            except (TypeError, ValueError):
                pass
        if not selected_ids:
            return "break"
        if self._guide_result_row in selected_ids:
            self._guide_result_row = None
        for row_id in selected_ids:
            self.rows.pop(row_id, None)
            self.amount_ids = [rid for rid in self.amount_ids if rid != row_id]
            for name, rid in list(self.row_names.items()):
                if rid == row_id:
                    self.row_names.pop(name, None)
                    self.hidden_defs.add(name)
        self.refresh()
        self.save_history()
        return "break"

    def clear_amounts(self):
        self._guide_result_row = None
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
    if ctk is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Falta CustomTkinter",
            "Se necesita el paquete 'customtkinter' para mostrar la interfaz.\n"
            "Instalalo con: pip install customtkinter",
        )
        root.destroy()
        return
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")
    root = ctk.CTk()
    app = CalculatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
