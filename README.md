# Calculadora Contable

Aplicación de escritorio en Python (CustomTkinter + Tkinter) para definir fórmulas,
realizar cálculos contables y consultar cotizaciones.

## Generar el ejecutable / instalador con PyInstaller

La configuración de compilación está en `calculadora.spec`. El ejecutable se genera
sin ventana de consola porque el spec usa `console=False`.

### Requisitos

- Windows con **Python 3.13** instalado (se recomienda el instalador oficial o la
  versión de Microsoft Store).
- Tener instalados en ese Python:

```bat
py -3.13 -m pip install customtkinter openpyxl pyinstaller
```

- Usar `calculadora.spec` como fuente de verdad de la compilación.
- No compilar con el `.venv` local si apunta a Python 3.8 mediante `uv`: eso puede
  generar un ejecutable que falla al iniciar con `Failed to load Python DLL` /
  `python38.dll`.

### Opción con `uv`

Si usás `uv`, podés compilar en un entorno aislado con Python 3.13 y las
dependencias necesarias sin tocar el `.venv` del proyecto (en este repo
`.python-version` fija Python 3.8, que no debe usarse para el ejecutable):

```bat
uv python install 3.13
uv run --no-project --python 3.13 --with customtkinter --with openpyxl --with pyinstaller python -m PyInstaller --clean --noconfirm calculadora.spec
```

El primer comando solo es necesario si `uv` todavía no tiene descargado Python
3.13. `--no-project` evita usar el proyecto/`.venv` con Python 3.8 y `--with`
instala `customtkinter`, `openpyxl` y `pyinstaller` en el entorno temporal de
compilación. El resultado queda igualmente en `dist/calculadora/`.

### Comando de compilación

Desde `cmd.exe` o PowerShell, ubicado en la raíz del proyecto:

```bat
pyinstaller --clean --noconfirm calculadora.spec
```

Si `pyinstaller` no está en el `PATH`, ejecutarlo con el Python 3.13:

```bat
py -3.13 -m PyInstaller --clean --noconfirm calculadora.spec
```

o directamente:

```bat
python3.13.exe -m PyInstaller --clean --noconfirm calculadora.spec
```

Desde WSL, sin activar el `.venv` de Python 3.8:

```bash
cmd.exe /c "cd /d C:\Users\Acer\Documents\calculadora_contable && python3.13.exe -m PyInstaller --clean --noconfirm calculadora.spec"
```

### Salida esperada

- Ejecutable: `dist/calculadora/calculadora.exe`
- Dependencias y recursos: `dist/calculadora/_internal/`
- Debe existir `dist/calculadora/_internal/python313.dll` (no `python38.dll`).
- El log de PyInstaller debe indicar el bootloader `runw.exe` (modo sin consola).
- Al abrir `calculadora.exe` no debe mostrarse ninguna consola ni el error
  `Failed to load Python DLL`.

### Verificación rápida

```bash
ls -l dist/calculadora/calculadora.exe
find dist/calculadora -maxdepth 2 -iname "python*.dll"
```

Antes de distribuir, probar `calculadora.exe` en la máquina destino verificando que
la interfaz abre sin consola y que `formulas.json` e `historial.json` se crean junto
al ejecutable o en la ubicación esperada por la aplicación.

### Armar un instalador para distribuir

Si se empaqueta con Inno Setup, NSIS, MSIX u otra herramienta, incluir **toda la
carpeta** `dist/calculadora/` (el `.exe` y `_internal/`), no solo `calculadora.exe`.
Mantener `console=False` en `calculadora.spec`; si se cambia a `True`, el ejecutable
mostrará una ventana de consola.

`formulas.json` e `historial.json` están ignorados por Git y son datos de usuario;
no hace falta incluirlos en el instalador, salvo que se quieran distribuir como
plantillas vacías.

Para más detalle del proceso de generación, ver `specs/generacion_ejecutable.md`.
