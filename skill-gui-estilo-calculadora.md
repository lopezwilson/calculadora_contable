---
name: gui-estilo-calculadora
description: Replica el estilo visual de la GUI de Calculadora de Fórmulas (Fluent claro moderno, Python + CustomTkinter + ttk.Treeview) en otro proyecto. Usar cuando se pida crear o restilizar una interfaz de escritorio con esta misma apariencia, paleta, tipografía, componentes y comportamiento de paletas.
---

# Skill: replicar el estilo GUI de Calculadora de Fórmulas

Aplica esta guía para que otra aplicación de escritorio en Python (Tkinter) se vea y se comporte visualmente igual que `calculadora.py` de este repositorio.

Fuente de verdad en este repo: `calculadora.py` (constantes ~línea 658, `setup_styles` ~733, `CalculatorApp.__init__`/layout ~856-1315, helpers `_ctk_*` ~1316-1439, `apply_palette` ~2071).

---

## 1. Filosofía visual

- **Fluent claro moderno (Windows 11)**, inspirado en la Calculadora nativa de Windows en modo claro.
- Superficies neutras claras (`#f3f3f3` de fondo, `#ffffff` en controles y tablas, bordes `#e0e0e0`), texto principal casi negro (`#1b1b1b`) y secundario gris (`#605e5c`).
- El color solo aparece como **acento**: botón primario, pestaña activa, checkbox, slider, selección de tabla, total. El resto es neutro.
- **Controles redondeados** con CustomTkinter (`corner_radius=8`, tarjetas `10`) sobre una base Tk/ttk estilizada.
- **Tablas nativas `ttk.Treeview`** (CustomTkinter no trae grilla) estilizadas con tema `clam`, filas rayadas y encabezado plano.
- **Sin franjas de color en el encabezado**: el header comparte el fondo `bg`; solo tipografía y controles.
- Interfaz en español, limpia, con jerarquía clara: título de sección `Segoe UI 16 bold`, etiquetas auxiliares `Segoe UI 12` en color `muted`, ayudas y barra de estado `Segoe UI 10`.

---

## 2. Dependencias y arranque

```toml
# pyproject.toml
dependencies = ["customtkinter>=5", "ttkthemes"]  # customtkinter es obligatorio
```

```python
import customtkinter as ctk

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

root = ctk.CTk()
root.title("Mi Aplicación")
root.geometry("820x680")
root.minsize(540, 620)
# La raíz CTk usa fg_color, no bg:
root.configure(fg_color=BG_COLOR)
```

Notas:
- `ctk.set_appearance_mode("light")` y tema `"blue"` siempre al inicio.
- Para empaquetar con PyInstaller usar `collect_data_files("customtkinter")` en el `.spec`.
- Los widgets CTk se configuran con `.configure(...)`, no `.config(...)`.
- Si `customtkinter` falta, mostrar un `messagebox.showerror` claro con el comando de instalación y salir.

---

## 3. Tokens de diseño (copiar tal cual)

```python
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
        "accent": "#0067c0", "accent_dark": "#005da6",
        "accent_soft": "#e5f1fb", "accent_light": "#0067c0",
    },
    "Índigo": {
        **_LIGHT_SURFACE,
        "accent": "#4f46e5", "accent_dark": "#4338ca",
        "accent_soft": "#eef2ff", "accent_light": "#4f46e5",
    },
    "Verde": {
        **_LIGHT_SURFACE,
        "accent": "#16a34a", "accent_dark": "#15803d",
        "accent_soft": "#e6f4ea", "accent_light": "#15803d",
    },
    "Azul": {
        **_LIGHT_SURFACE,
        "accent": "#2563eb", "accent_dark": "#1d4ed8",
        "accent_soft": "#dbeafe", "accent_light": "#2563eb",
    },
    "Ámbar": {
        **_LIGHT_SURFACE,
        "accent": "#d97706", "accent_dark": "#b45309",
        "accent_soft": "#fef3c7", "accent_light": "#b45309",
    },
    "Rosa": {
        **_LIGHT_SURFACE,
        "accent": "#db2777", "accent_dark": "#be185d",
        "accent_soft": "#fce7f3", "accent_light": "#be185d",
    },
}
```

Reglas de color:
- **Todas las paletas comparten superficies claras**; solo cambia el acento (`accent`, `accent_dark`, `accent_soft`, `accent_light`).
- Fondo general `bg`; tarjetas/entradas/tablas `surface`; bordes de 1 px `border`.
- Filas de tabla: alternar `odd` (`#f9f9f9`) y `even` (`#ffffff`).
- Hover de botón secundario y combos: `#f3f2f1`.
- Éxito con `SUCCESS` (`#0f7b0f`). Error/peligro: texto `#c50f1f`, fondo `#fde7e9`/`#fadadd`, borde `#f3b7be` (variante suave: `#fecaca`, hover `#fee2e2`).
- Selección de tabla: fondo `accent`, texto `#ffffff`.
- Resaltado de guía/temporal: fondo `#ffcdd2`, texto `#b71c1c`.
- En modo oscuro futuro: mantener `accent_light` para textos de acento sobre fondos oscuros y `hover` para botones secundarios.

---

## 4. Tipografía

- Familia única: **`Segoe UI`** (en Windows; Tk cae a una sans si no existe).
- Escala usada:
  - Título de app/encabezado: `("Segoe UI", 16, "bold")`.
  - Título de sección/pestaña: `("Segoe UI", 16, "bold")`.
  - Cuerpo/etiquetas CTk: `("Segoe UI", 12)`; botones `("Segoe UI", 12)`.
  - Entrada principal: `13-14`; etiquetas auxiliares de formulario: `12`.
  - Ayudas, barra de estado y texto ttk base: `("Segoe UI", 10)`.
  - Encabezado de `Treeview`: `("Segoe UI", 10, "bold")`; filas `10` (ajustable 8-11 según ancho).
  - Total: `("Segoe UI", 15, "bold")` (baja a 13/11 en ventanas angostas).
  - Título de pestaña (segmented): `("Segoe UI", 12, "bold")`.
- No usar fuentes monoespaciadas (Consolas) en la UI; todo Segoe UI.
- Texto ttk base: `style.configure(".", font=("Segoe UI", 10))`.

---

## 5. Estructura de ventana y layout

Ventana de referencia: `820x680`, mínimo `540x620`. Padding lateral de contenido `12-14 px`.

De arriba a abajo:

1. **Header** (`CTkFrame`, `fg_color=BG_COLOR`, `corner_radius=0`, `height=58`, `pack(fill=X)` con `pack_propagate(False)`):
   - Izquierda: título `16 bold` (`padx=(18, 8)`), subtítulo muted al lado.
   - Derecha: controles secundarios/checkbox (ej. «Siempre visible») con `padx=(18)`.
   - **No** usar banda de color de acento; fondo igual a `BG_COLOR`.

2. **Tabview** (`CTkTabview`) ocupando el centro:
   ```python
   tabview = ctk.CTkTabview(
       root,
       fg_color="transparent",
       segmented_button_fg_color=c["surface"],
       segmented_button_selected_color=c["accent"],
       segmented_button_selected_hover_color=c["accent_dark"],
       segmented_button_unselected_color=c["surface"],
       segmented_button_unselected_hover_color=c["hover"],
       text_color=c["fg"],
       segmented_button_font=("Segoe UI", 12, "bold"),
   )
   tabview.pack(fill="both", expand=True, padx=12, pady=(10, 0))
   tab = tabview.add("Resultados")
   ```
   - Dentro de cada pestaña usar `CTkFrame(parent, fg_color="transparent")` para filas.
   - Filas de herramientas: `pack(fill=X, padx=14, pady=...)`; el campo principal crece con `fill=X, expand=True`.
   - Título de sección de la pestaña como `CTkLabel` `16 bold` alineado a la izquierda.
   - Las tablas van dentro de un frame transparente con `ttk.Treeview` a la izquierda (`fill=BOTH, expand=True`) y `ttk.Scrollbar` a la derecha (`fill=Y`).
   - **Importante**: dar a las tablas un `height` bajo (3-5 filas); la tabla se expande con el espacio real y así el `CTkTabview` no exprime los elementos inferiores.

3. **Tarjeta de resumen/total** (`CTkFrame` fuera del tabview, empaquetada abajo con `side="bottom"`):
   ```python
   card = ctk.CTkFrame(root, fg_color=c["accent_soft"], corner_radius=10)
   card.pack(fill="x", side="bottom", padx=12, pady=(8, 10))
   label = ctk.CTkLabel(card, text="", fg_color="transparent",
                        text_color=c.get("accent_light", c["accent_dark"]),
                        font=("Segoe UI", 15, "bold"), anchor="e")
   label.pack(fill="x", padx=14, pady=10)
   ```
   - Fondo `accent_soft`, texto de acento, alineado a la derecha, una línea.

4. **Barra de estado** (`tk.Frame`/`tk.Label` clásicos, `side="bottom"`, debajo de la tarjeta):
   ```python
   status_frame = tk.Frame(root, bg="#eef2f7", height=30)
   status_frame.pack(fill="x", side="bottom")
   status_frame.pack_propagate(False)
   status = tk.Label(status_frame, text="", anchor="w", bg="#eef2f7",
                     fg=FG, font=("Segoe UI", 10), padx=12)
   status.pack(fill="both", expand=True)
   ```
   - Mensajes de acción/estado (éxitos, errores, info). En éxito usar `SUCCESS`.

Orden de empaquetado: header arriba, tabview al centro con `expand=True`, y **primero estado, luego tarjeta** con `side="bottom"` para que la tarjeta quede encima de la barra de estado. Así nunca se ocultan al cambiar de pestaña o achicar.

---

## 6. Recetas de widgets

### 6.1 Botones CTk (3 variantes)

```python
def make_button(parent, text, command, kind="accent", width=None, height=36):
    c = PALETTES[palette_name]
    if kind == "danger":
        kw = dict(fg_color=DANGER_SOFT, hover_color="#fadadd",
                  text_color="#c50f1f", border_color="#f3b7be", border_width=1)
    elif kind == "secondary":
        kw = dict(fg_color=c["surface"], hover_color=c["hover"],
                  text_color=c["fg"], border_color=c["border"], border_width=1)
    else:  # accent (primario)
        kw = dict(fg_color=c["accent"], hover_color=c["accent_dark"],
                  text_color="#ffffff", border_width=0)
    return ctk.CTkButton(parent, text=text, command=command,
                         width=width or 140, height=height,
                         corner_radius=8, font=("Segoe UI", 12), **kw)
```

- Alturas: `38` en la fila principal, `32-36` en filas secundarias.
- Primario (acento azul/índigo) para la acción principal; secundario blanco con borde para acciones neutras; peligro rosa suave para borrar/limpiar.
- Registrar referencias en listas (`_accent_buttons`, `_secondary_buttons`, `_danger_buttons`) para recolorear al cambiar de paleta.

### 6.2 Entrada CTkEntry

```python
entry = ctk.CTkEntry(
    parent, textvariable=var,
    height=38, width=140,
    corner_radius=8, border_width=1,
    fg_color=c["surface"], border_color=c["border"],
    text_color=c["fg"], font=("Segoe UI", 13),
    justify="left",
)
```

- Altura estándar `38` (principal), `32-36` (filtros/secundarias); fuente 13-14; alineación derecha para importes.

### 6.3 Combo CTkComboBox

```python
combo = ctk.CTkComboBox(
    parent, values=list(values), variable=var,
    state="readonly" | "normal", width=200, height=34,
    corner_radius=8, border_width=1,
    fg_color=c["surface"], border_color=c["border"],
    button_color=c["surface"], button_hover_color=c["hover"],
    dropdown_fg_color=c["surface"], dropdown_text_color=c["fg"],
    text_color=c["fg"],
    font=("Segoe UI", 12), dropdown_font=("Segoe UI", 12),
    command=callback,
)
```

- Para historial tecleable usar `state="normal"` y enlazar `<Return>`, `<Up>`, `<Down>` en la entry interna (`combo._entry` o `combo.entry`).
- Los callbacks de `CTkComboBox` reciben el valor elegido como primer argumento.

### 6.4 Etiquetas

- Etiqueta principal: `CTkLabel(text_color=c["fg"], font=...)`.
- Etiqueta auxiliar/muted: `CTkLabel(text_color=c["muted"], font=("Segoe UI", 12))`.
- Ayudas y textos largos: muted `Segoe UI 12` con `anchor="w"`, `justify="left"`, `wraplength=...`.
- Registrar en `_fg_labels` / `_muted_labels` para recolorear.

### 6.5 Checkbox / Slider

```python
ctk.CTkCheckBox(parent, text="Siempre visible", variable=var, command=cb,
    fg_color=c["accent"], hover_color=c["accent_dark"],
    border_color=c["border"], checkmark_color="#ffffff",
    text_color=c["fg"], corner_radius=4, font=("Segoe UI", 12))

ctk.CTkSlider(parent, from_=0, to=80, variable=var, command=cb,
    width=180,
    progress_color=c["accent"], button_color=c["accent"],
    button_hover_color=c["accent_dark"], fg_color=c["border"])
```

### 6.6 Ventanas modales (CTkToplevel)

```python
win = ctk.CTkToplevel(root)
win.title("Buscar fórmula")
win.geometry("620x420")
win.minsize(480, 280)
win.transient(root)                    # no modal bloqueante salvo grab_set
win.protocol("WM_DELETE_WINDOW", cerrar)
# body = CTkFrame(win, fg_color="transparent"); pack(fill=BOTH, expand=True, padx=14, pady=14)
# título 16 bold + subtítulo muted + entrada 14 + tabla
```

- Para formularios con muchos campos: ventana de 480 px de ancho, altura adaptativa con tope ~640 px o el de la pantalla, contenido en `CTkScrollableFrame`, pie fijo con mensaje de error + botones **Calcular** (accent) y **Cancelar** (secondary).
- Enter avanza de campo / confirma; Ctrl+Enter confirma; Escape cancela.
- Al cerrar una modal, devolver el foco con `after_idle` (y si hace falta `focus_force`).
- Centrar/dirigir ventanas respecto a la raíz usando `winfo_rootx/y/width/height` acotando a la pantalla.

---

## 7. Estilo ttk (tablas, combos nativos, spinbox)

Configurar SIEMPRE el tema `clam` (permite colores personalizados) sobre la raíz:

```python
def setup_styles(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=BG_COLOR, foreground=FG, font=("Segoe UI", 10))
    style.configure("TFrame", background=BG_COLOR)
    style.configure("TLabel", background=BG_COLOR, foreground=FG)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Section.TLabel", font=("Segoe UI", 12, "bold"))

    style.configure("TNotebook", background=BG_COLOR, borderwidth=0)
    style.configure("TNotebook.Tab", background="#e2e8f0", foreground=FG,
                    padding=(20, 10), font=("Segoe UI", 10, "bold"))
    style.map("TNotebook.Tab",
              background=[("selected", SURFACE)], foreground=[("selected", ACCENT)])

    style.configure("Treeview",
        background=SURFACE, fieldbackground=SURFACE, foreground=FG,
        rowheight=32, font=("Segoe UI", 10),
        bordercolor=BORDER, borderwidth=1)
    style.configure("Treeview.Heading",
        background="#f3f3f3", foreground=FG,
        font=("Segoe UI", 10, "bold"), relief="flat", padding=(8, 8))
    style.map("Treeview",
        background=[("selected", ACCENT)], foreground=[("selected", "#ffffff")])

    style.configure("TSpinbox", fieldbackground=SURFACE, foreground=FG,
                    arrowcolor=ACCENT, bordercolor=BORDER,
                    font=("Segoe UI", 10))
```

Uso de tablas:

```python
tree = ttk.Treeview(parent, columns=("detalle", "debe", "haber", "saldo"),
                    show="headings", height=5, selectmode="extended")
tree.heading("detalle", text="Detalle")
tree.column("detalle", width=280, minwidth=130, stretch=True, anchor="w")
tree.heading("debe", text="Debe")
tree.column("debe", width=130, minwidth=88, stretch=True, anchor="e")
# ...
scroll = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
tree.configure(yscrollcommand=scroll.set)
tree.pack(side="left", fill="both", expand=True)
scroll.pack(side="right", fill="y")
tree.tag_configure("odd", background="#f9f9f9")
tree.tag_configure("even", background=SURFACE)
```

- Alternar `tags=("odd" if idx % 2 else "even",)` al insertar filas.
- Columnas numéricas alineadas al este (`anchor="e"`), texto al oeste (`anchor="w"`), iconos centrados.
- **Fuente adaptable por ancho** (`<Configure>`): ≥620 px → 11 pt; ≥520 → 10; ≥430 → 9; resto → 8. Reconfigurar `Treeview` en `ttk.Style` (afecta a todas las tablas).
- **Totales legibles siempre**: etiqueta del total adapta tamaño (15/13/11) y `wraplength` al ancho real en `<Configure>`.

---

## 8. Sistema de paletas en vivo (recolorear)

Arquitectura usada en la app: cada paleta define solo los tokens de acento sobre las mismas superficies claras; el cambio se aplica en vivo y se persiste.

1. Guardar referencias de todos los controles CTk en listas al crearlos:
   `_accent_buttons`, `_secondary_buttons`, `_danger_buttons`, `_muted_labels`, `_fg_labels`, `_ctk_entries`, `_ctk_combos`.
2. `apply_palette(name)`:
   - Validar el nombre; si no existe, caer a `"Windows 11"`.
   - Reconfigurar `ttk.Style` (fondo, TLabel, TNotebook, Treeview, heading, selección, Spinbox).
   - Reconfigurar `root`, header, checkbox topmost, tarjeta de total (fondo `accent_soft`, texto `accent_light`/`accent_dark`).
   - Iterar las listas de controles y aplicar `fg_color`, `hover_color`, `text_color`, `border_color`, `bg_color`/`fg_color="transparent"` según corresponda.
   - Actualizar la barra de estado si es un widget tk clásico.
3. Persistir la paleta elegida (en esta app, dentro de `historial.json` como `"palette": nombre`), con fallback a `"Windows 11"` en datos viejos.
4. Los `CTkComboBox` pasan su valor como primer argumento posicional al `command`, por lo que el handler debe aceptar `_event=None` y, si es un `str` presente en `PALETTES`, actualizar la variable.

---

## 9. Patrones de usabilidad asociados al estilo

- **Atajo de búsqueda**: `Ctrl+K` abre un buscador modal con tabla de resultados (filas rayadas), filtro en vivo, Enter inserta en el campo principal.
- **Historial en el campo**: `CTkComboBox` editable con desplegable cronológico; ↑/↓ recorren sin abrir el desplegable; Enter ejecuta.
- **Barra de estado** para confirmaciones y errores en lugar de popups agresivos.
- **Confirmaciones destructivas** con `messagebox.askyesno` antes de limpiar todo.
- **Primeros pasos / guía**: ventana lateral (`CTkToplevel`) con pasos, tarjetas de ejemplo y controles Anterior/Siguiente.
- **Preferencias persistentes** (JSON): decimales, paleta, topmost, transparencia, último estado.
- **Transparencia**: slider 0-80 %, `root.attributes("-alpha", 1 - pct/100)`; «Siempre visible»: `root.attributes("-topmost", bool)`.

---

## 10. Esqueleto mínimo reutilizable

```python
import tkinter as tk
import customtkinter as ctk
from tkinter import ttk

class App:
    def __init__(self, root):
        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")
        self.palette_name = "Windows 11"
        self._accent_buttons, self._secondary_buttons = [], []
        self._danger_buttons, self._muted_labels, self._fg_labels = [], [], []
        self._ctk_entries, self._ctk_combos = [], []

        self.root = root
        root.title("Mi Aplicación")
        root.geometry("820x680")
        root.minsize(540, 620)
        root.configure(fg_color=BG_COLOR)
        setup_styles(root)

        c = PALETTES[self.palette_name]
        header = ctk.CTkFrame(root, fg_color=BG_COLOR, corner_radius=0, height=58)
        header.pack(fill="x"); header.pack_propagate(False)
        ctk.CTkLabel(header, text="Mi Aplicación",
                     text_color=c["fg"], font=("Segoe UI", 16, "bold")
                     ).pack(side="left", padx=(18, 8), pady=16)
        ctk.CTkLabel(header, text="Descripción breve",
                     text_color=c["muted"], font=("Segoe UI", 12)
                     ).pack(side="left", pady=19)

        tabs = ctk.CTkTabview(root, fg_color="transparent",
            segmented_button_fg_color=c["surface"],
            segmented_button_selected_color=c["accent"],
            segmented_button_selected_hover_color=c["accent_dark"],
            segmented_button_unselected_color=c["surface"],
            segmented_button_unselected_hover_color=c["hover"],
            text_color=c["fg"],
            segmented_button_font=("Segoe UI", 12, "bold"))
        tabs.pack(fill="both", expand=True, padx=12, pady=(10, 0))
        tab = tabs.add("Principal")

        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=(10, 6))
        ctk.CTkLabel(row, text="Sección", text_color=c["fg"],
                     font=("Segoe UI", 16, "bold")).pack(side="left")
        entry = make_entry(row, c); entry.pack(side="left", fill="x", expand=True, padx=(10, 8))
        make_button(row, "Acción", lambda: None, "accent", width=90, height=38).pack(side="left")

        body = ctk.CTkFrame(tab, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        tree = ttk.Treeview(body, columns=("detalle", "valor"), show="headings",
                            height=5, selectmode="extended")
        tree.heading("detalle", text="Detalle")
        tree.column("detalle", width=300, anchor="w")
        tree.heading("valor", text="Valor")
        tree.column("valor", width=140, anchor="e")
        tree.tag_configure("odd", background="#f9f9f9")
        tree.tag_configure("even", background=SURFACE)
        sb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        status_frame = tk.Frame(root, bg="#eef2f7", height=30)
        status_frame.pack(fill="x", side="bottom"); status_frame.pack_propagate(False)
        tk.Label(status_frame, text="Listo", anchor="w", bg="#eef2f7",
                 fg=FG, font=("Segoe UI", 10), padx=12).pack(fill="both", expand=True)

        card = ctk.CTkFrame(root, fg_color=c["accent_soft"], corner_radius=10)
        card.pack(fill="x", side="bottom", padx=12, pady=(8, 10))
        ctk.CTkLabel(card, text="Total: 0.00", fg_color="transparent",
                     text_color=c["accent_light"], font=("Segoe UI", 15, "bold"),
                     anchor="e").pack(fill="x", padx=14, pady=10)
```

(Definir `make_entry`, `make_button` y `setup_styles` con las recetas de las secciones 6-7.)

---

## 11. Lista de verificación al portar el estilo

- [ ] `customtkinter` en modo `light` y tema `blue`; raíz `ctk.CTk` con `fg_color=BG_COLOR`.
- [ ] Constantes y `PALETTES` copiadas exactamente; todas las paletas con superficies claras.
- [ ] Tema ttk `clam` + estilos `Treeview`/heading/selección/Spinbox configurados.
- [ ] Header sin banda de color, título `Segoe UI 16 bold`, subtítulo muted.
- [ ] `CTkTabview` con botones segmentados en `surface`/`accent`.
- [ ] Botones con `corner_radius=8`: primario acento, secundario blanco con borde, peligro rosa suave.
- [ ] Entradas/combos `corner_radius=8`, borde `#e0e0e0`, fondo blanco, fuente Segoe UI.
- [ ] Tablas `ttk.Treeview` con `rowheight=32`, filas `odd`/`even`, columnas numéricas a la derecha.
- [ ] Tarjeta de total `accent_soft` con `corner_radius=10` y texto de acento bold, fuera del tabview.
- [ ] Barra de estado inferior `#eef2f7`, `Segoe UI 10`.
- [ ] Controles CTk registrados en listas y `apply_palette` recolorea todo en vivo.
- [ ] Ventana inicial ~820×680, mínimo ~540×620; padding laterales 12-14 px.
- [ ] Textos en español, ayudas en color muted, sin fuentes monoespaciadas.
