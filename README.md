# Project Goal
- Implementar en `calculadora.py` que `iva = monto / 11` (sin `lambda`) funcione como función, permitiendo `impuesto = iva(110000)` en el campo "Calcular" de Resultados y que muestre el monto en la lista.

## Constraints & Preferences
- Los usuarios definen fórmulas simplificadas sin lambda: `ips = salario * 9%`, `aguinaldo = salario / 12`, `iva = monto / 11`.
- La pestaña **Resultados** muestra **solo montos** (sin definiciones de fórmulas) y sirve como control/totalizador de montos.
- Los cálculos en "Calcular" (Resultados) deben agregarse a la lista de montos.
- Formato de montos: separador de miles + 2 decimales (`10,800.00`).
- Se permite agregar fórmulas con dependencias pendientes (ej. `ips = salario * 9%` antes de definir `salario` muestra `Falta: salario`).
- `%` sin espacio = porcentaje (`9%` → 0.09); `%` con espacio = módulo (`10 % 3` → 1).

## Progress
### Done
- Lambdas: `UserFunction` (bind/__call__), `Formula` namedtuple (kind/params/body), `parse_formula` detecta `lambda p1, p2: expr`.
- Parser resuelve entorno primero (permite sombrear `pi`, `e`), `parse_args` extraído, coma añadida al tokenizador.
- `format_number` con `f"{value:,.2f}"` (miles + 2 decimales).
- Dos pestañas `ttk.Notebook`: **Resultados** (primera) y **Definición** (segunda).
- Pestaña Resultados: campo "Calcular", botón `=`, botón "Limpiar montos", tabla `res_tree` de columna única "Monto", `total_label`.
- Campo de cálculo acepta definiciones con `=` (comparte helper `add_definition`) o expresiones sueltas.
- `order_definitions`/`compute_all` devuelven `(env, missing)` sin rechazar deps faltantes; GUI muestra `Falta: x` / `ciclo`.
- `add_formula` → `add_definition` (helper compartido), valida sintaxis con `tokenize` siempre.
- `amounts` lista para cálculos sueltos; `refresh` muestra fórmulas numéricas + `amounts` en `res_tree`; `clear_amounts` y `clear_all` limpian montos.
- `%` postfijo en `factor` (sin espacio previo), módulo binario intacto; `space_before` agregado al tokenize.
- **Nuevo**: helper `formula_params_deps(formula, all_names)` determina parámetros/deps:
  - `func` (lambda): params explícitos; deps = referencias menos params.
  - `var` (no lambda): nombres referenciados que no existen como otra fórmula se convierten en parámetros implícitos; deps = resto.
- **Nuevo**: `order_definitions` y `compute_all` actualizados para usar `formula_params_deps`.
  - En `compute_all`, una fórmula `var` con parámetros implícitos se convierte en `UserFunction` (params ordenados alfabéticamente); sin params se evalúa como valor.
  - `missing` se calcula sobre las deps (ya excluidos los params implícitos).
- **Verificado con simulación (core)**: objetivo `iva = monto / 11` + `iva(110000)` → `10,000.00`; `impuesto = iva(110000)` → valor `10000.0`; porcentaje constante `iva = 9%` → `0.09`; lambda explícita OK; circular `a=b+1;b=a+1` → `missing['a']=[]`; multi-param `total = a + b` → `total(3,4)=7`; `pi`/módulo OK.
- **Verificado con simulación (GUI)**: `add_definition("iva = monto / 11")` → defs; `do_calc("impuesto = iva(110000)")` → agregada y evaluada (10000.0, aparece como monto en `res_tree`); `do_calc("iva(110000)")` → `amounts=[('iva(110000)', 10000.0)]`; `refresh()` sin errores.
- **Nuevo**: pestaña Resultados con columna **Detalle** a la izquierda de **Monto** (`res_tree` columns `("detalle","monto")`). Detalle para definiciones numéricas = `name = body`; para cálculos sueltos = texto evaluado (`self.amounts` ahora guarda tuplas `(detail, value)`).
- **Nuevo**: persistencia de fórmulas en `formulas.json` (junto al script). `save_defs()` escribe líneas `display_formula` en JSON tras cada mutación (agregar/eliminar/limpiar); `load_defs()` las recarga al iniciar (omite líneas inválidas, valida con `compute_all`).
- **Verificado (simulación)**: guardado/recarga round-trip preserva lambdas, funciones implícitas y valores (`impuesto`); nueva sesión puede calcular; `clear_all` guarda `[]`.
- **Nuevo**: opción de orden en Resultados — `ttk.Combobox` "Orden:" con "Más viejo → más nuevo" (default) / "Más nuevo → más viejo". Verificado con simulación (ASC/DESC).
- **Nuevo (refactor)**: IDs cronológicos por fila. `self.rows` = dict `id → (detail, value)`, `self.row_names` = `name → id`, `self.amount_ids` = ids de cálculos sueltos, `self.next_id` contador. `add_row()` asigna ID incremental. `refresh` actualiza en sitio el valor de filas de definiciones numéricas, crea fila nueva cuando una definición se vuelve numérica, elimina la fila si deja de serlo, y ordena por ID (asc/desc). El total suma los valores de `self.rows`.
  - Ordena cronológicamente entremezclando definiciones y cálculos sueltos (id0=amount, id1=def, id2=amount, id3=def).
- **Corregido**: "Limpiar montos" ahora vacía TODA la lista de Resultados (decisión del usuario). Elimina cálculos sueltos (`amount_ids`) y marca las definiciones con valor numérico como ocultas (`hidden_defs`) para que `refresh` no las vuelva a mostrar. Las definiciones se mantienen en la pestaña Definición; nuevas definiciones sí muestran su monto; `clear_all` limpia `hidden_defs`. Verificado con simulación.
- **Nuevo**: persistencia del historial de Resultados en `historial.json` (además de `formulas.json`). `save_history()` guarda las filas con id/detalle/valor/tipo (`def` con nombre o `calc`); `load_history()` restaura `rows`, `row_names`, `amount_ids`, `next_id` y computa `hidden_defs` (defs numéricas sin fila en el historial) para que Resultados recupere EXACTAMENTE los cálculos aplicados, no se reconstruya desde fórmulas. Verificado con simulación en 4 sesiones (incluye cálculos sueltos y estado tras "Limpiar montos").
- **Corregido**: aplicar fórmula guardada `ips9 = salario * 9%` con `ips9(200000)`. Antes, si `salario` estaba definido, `ips9` se volvía valor y la llamada fallaba ("no es una función"). Nueva regla en `formula_params_deps`: en una fórmula `var`, todo nombre libre que NO se use como llamada a función (ej. `salario` en `salario * 9%`) es **parámetro implícito**, sin importar si está definido; los nombres llamados (ej. `iva` en `iva(110000)`) son dependencias. Se agregó helper `name_is_called`.
  - `ips9(200000)` → `18,000.00` con o sin `salario` definido.
  - Cambio de comportamiento: `aguinaldo = salario / 12` con `salario` definido ahora es función (`aguinaldo(300000)`), ya no muestra valor automáticamente. `impuesto = iva(110000)` sigue siendo valor.
- **Nuevo**: rediseño visual del GUI (tema claro moderno, acento índigo). `setup_styles` configura tema `clam`, paleta (BG `#f1f5f9`, acento `#4f46e5`, superficie `#fff`, borde `#e2e8f0`), estilos de pestañas, botones (Accent/Danger/Secondary), entradas, combobox y Treeview. Layout: barra de encabezado índigo con título, ventana 740x640, filas rayadas en ambas tablas (`odd`/`even`), tarjeta de Total sobre fondo `#eef2ff`, barra de estado inferior estilo `tk.Label`. `py_compile` OK y simulación GUI OK.
- **Nuevo**: historial de cálculos en el campo "Calcular" (Resultados). El campo pasa de `ttk.Entry` a `ttk.Combobox` editable (`Calc.TCombobox`): la flechita ↓ abre un desplegable con los valores calculados **en orden cronológico** (como fueron calculados). Además, teclas ↑/↓ recorren el historial sin abrir el desplegable (↓ avanza de más viejo a más nuevo y al llegar al final limpia el campo; ↑ recorre hacia atrás desde el más reciente). `do_calc` registra cada cálculo exitoso (expresiones y definiciones escritas en ese campo) en `self.calc_history`; la selección del desplegable solo rellena el campo y se re-ejecuta con `=`/Enter. Persistencia en `historial.json` (nuevo formato `{"entries": [...], "history": [...]}`, retrocompatible con el formato lista previo). `clear_all` resetea el historial; "Limpiar montos" lo conserva. Verificado con simulación (stubs) en `/tmp/opencode/test_history.py`.
- **Nuevo**: buscador modal de definiciones desde Resultados con `Ctrl+K`. Filtra por nombre o contenido, permite navegar con ↑/↓ y Enter inserta el nombre de la fórmula seleccionada en el campo "Calcular" sin ejecutarla automáticamente; también acepta doble clic y Escape para cerrar. El atajo solo actúa cuando está activa la pestaña Resultados. Verificado con stubs en `/tmp/opencode/test_formula_search.py`.
- **Nuevo**: selección asistida de fórmulas con parámetros desde el buscador `Ctrl+K`. Si la fórmula seleccionada es una función (por ejemplo `ips9 = salario * 9%`), Enter abre un formulario con un campo por parámetro (`salario`), valida que todos sean expresiones numéricas, construye la llamada (`ips9(200000)`), la inserta en `Calcular` y ejecuta automáticamente. Fórmulas sin parámetros mantienen la inserción directa. Escape cancela el formulario. Verificado con stubs en `/tmp/opencode/test_formula_parameters.py`.
- **Corregido**: los parámetros implícitos ahora conservan el orden en que aparecen en la fórmula, en lugar de ordenarse alfabéticamente. Por ejemplo, `costoventa = venta - costo` solicita primero `venta` y luego `costo`, y la llamada conserva ese orden.
- **Corregido**: el buscador determina si debe abrir el formulario de parámetros directamente desde la definición seleccionada, sin depender de que `compute_all` haya resuelto todo el entorno previamente. Esto permite abrir formularios de uno o varios parámetros aunque exista otra dependencia pendiente.
- **Mejorado**: después de confirmar los parámetros y ejecutar el cálculo, el foco vuelve automáticamente al campo `Calcular` y el cursor queda listo para ingresar otro cálculo, sin necesidad de hacer clic.
- **Corregido**: la restauración directa del foco podía ser sobrescrita por Tkinter al terminar el evento `Enter` de una ventana modal. Ahora se usa `root.after_idle` para enfocar `Calcular` después de cerrar el formulario y completar el ciclo del evento.
- **Reforzado**: para entornos Windows donde `after_idle` todavía puede perder ante la restauración del foco de la ventana modal, `_focus_calc` usa `focus_force()` y se programa una segunda llamada 50 ms después del cálculo.
- **Nuevo**: configuración editable de decimales en Resultados mediante `ttk.Spinbox` (0 a 10), con valor inicial `2`. `format_number` recibe la precisión y se aplica a filas, total y mensajes de cálculo; al cambiar el control se refresca la vista inmediatamente. La preferencia se persiste en `historial.json` como `decimals` y se restaura al iniciar; el formato anterior sin esta clave mantiene 2 decimales.
- **Nuevo**: importación de fórmulas desde Excel en la pestaña Definición mediante el botón `Importar Excel`. Lee archivos `.xlsx/.xlsm` con `openpyxl` en modo `read_only`, espera las columnas `nombre de formula` y `definicion de formula` (acepta acentos), valida cada fila con el parser existente, incorpora las fórmulas válidas junto con las existentes, actualiza la vista y persiste en `formulas.json`. Las filas inválidas se omiten y se informa la cantidad importada. Dependencia agregada: `openpyxl>=3.1`.
- **Nuevo**: botón `Descargar plantilla` en Definición. Genera un `.xlsx` con una hoja `Formulas`, encabezados `nombre de formula` y `definicion de formula`, anchos de columna y la primera fila congelada, listo para completar e importar.
- **Nuevo**: selector `Paleta` en Resultados con cinco opciones (`Índigo`, `Verde`, `Azul`, `Ámbar`, `Rosa`). El cambio se aplica en vivo a fondos, encabezado, botones, tablas, total y barra de estado, y se persiste en `historial.json`; historiales anteriores mantienen `Índigo`.

### In Progress
- (none)

### Blocked
- (none)

## Key Decisions
- Resuelta la ambigüedad `iva = monto / 11` vs `ips = salario * 9%`: cualquier nombre referenciado en una fórmula `var` que **no exista como otra fórmula definida** se trata como parámetro implícito de función.
  - Consecuencia 1: `ips = salario * 9%` sin `salario` definido → función implícita con parámetro `salario`.
  - Consecuencia 2: si `salario = 100000` SÍ está definida, `ips` es una dependencia y se evalúa como valor (no función).
  - Referenciar una función implícita dentro de otra requiere llamarla: `neto = salario - impuesto(salario)` (probado: `impuesto(salario)` funciona; `neto` sin llamada da error).
- Montos siempre con formato `,:.2f` (miles y punto decimal).
- Resultados muestra solo montos, no fórmulas; definiciones viven en la pestaña Definición.
- Permitir agregar fórmulas incompletas (deps pendientes) en lugar de rechazarlas.
- `%` sin espacio = porcentaje; con espacio = módulo (mantener compatibilidad).

## Next Steps
1. Probar manualmente en la GUI real (requiere tkinter instalado): guardar `ips9 = salario * 9%` → en Resultados `ips9(200000)` → debe mostrar `18,000.00`; reiniciar y confirmar historial + fórmulas.
2. Opcional: si el usuario define `salario = 300000` y quiere `ips9` como valor automático además de la llamada, se podría añadir una forma explícita (ej. distinguir "definir valor" vs "definir función").
3. Opcional: botón "Guardar" explícito en la GUI.

## Critical Context
- Caso objetivo del usuario: escribe en campo "Calcular" de Resultados `impuesto = iva(110000)` con `iva = monto / 11` definida antes; espera ver `10,000.00` en la lista de montos.
- `formula_params_deps` excluye `formula.params` solo en caso `func`; en `var` calcula `params = deps - all_names` y luego `deps -= params`.
- `UserFunction` recibe `name`, `param_list` en el orden de aparición de los parámetros (y en el orden explícito del lambda) y `formula.body`; `.bind(env)` copia el entorno por dict y `__call__` inyecta los argumentos.
- `env` se construye en orden topológico: cada entrada puede ser valor numérico o `UserFunction` ligado.
- `order_definitions` usa `known` (nombres ya ordenados) para decidir si una fórmula está lista; si no hay progreso, devuelve `pending`.
- `missing[name]` contiene dependencias no resueltas (ni en `env` ni pendientes); lista vacía implica ciclo.
- Entorno de prueba: tkinter no disponible en shell → stubs Fake para simular GUI (en `/tmp/opencode/test_gui.py`) y tests de lógica core (`/tmp/opencode/test_calc.py`).

## Relevant Files
- `/mnt/c/Users/wilson/Documents/japroba/calculadora.py`: archivo único de la app (parser, GUI, lógica). Zonas relevantes: `UserFunction` (~48), `formula_params_deps` (~255), `order_definitions`/`compute_all` (~271-318), `Parser.unary/parse_args` (~141-189), `tokenize` (~192), `parse_formula` (~208), `display_formula` (~329), `CalculatorApp` (~337).
