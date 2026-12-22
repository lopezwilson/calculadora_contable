# Specs de generación del ejecutable / instalador

Esta sección documenta cómo compilar `calculadora.py` con PyInstaller para generar
`dist/calculadora/calculadora.exe` sin ventana de consola y cómo evitar problemas
conocidos al preparar futuros instaladores.

## Requisitos

- Windows con **Python 3.13** (instalación de Microsoft Store o equivalente) y los
  paquetes `customtkinter`, `openpyxl` y `pyinstaller` instalados en ese Python.
- Usar `calculadora.spec` como fuente de verdad de la compilación.
- `calculadora.spec` debe tener `console=False` en la sección `EXE(...)`. Esto hace
  que PyInstaller use el bootloader `runw.exe` y no abra una consola al iniciar.
- No usar el `.venv` local si apunta a Python 3.8 con `uv`: esa combinación generó
  un ejecutable que fallaba con `Failed to load Python DLL python38.dll`.

## Comando de compilación

Desde `cmd.exe` o PowerShell, ubicado en la raíz del proyecto:

```bat
pyinstaller --clean --noconfirm calculadora.spec
```

Con `uv`, usando un entorno aislado con Python 3.13 (sin tocar el `.venv`
del proyecto, que `.python-version` fija en 3.8):

```bat
uv python install 3.13
uv run --no-project --python 3.13 --with customtkinter --with openpyxl --with pyinstaller python -m PyInstaller --clean --noconfirm calculadora.spec
```

Si `pyinstaller` no está en el `PATH`, ejecutarlo con el Python 3.13 que tiene las
dependencias:

```bat
python3.13.exe -m PyInstaller --clean --noconfirm calculadora.spec
```

Desde WSL, sin activar el `.venv` de Python 3.8:

```bash
cmd.exe /c "cd /d C:\Users\Acer\Documents\calculadora_contable && python3.13.exe -m PyInstaller --clean --noconfirm calculadora.spec"
```

## Salida esperada

- Ejecutable: `dist/calculadora/calculadora.exe`
- Dependencias y recursos: `dist/calculadora/_internal/`
- Debe existir `dist/calculadora/_internal/python313.dll` (no `python38.dll`).
- El log de PyInstaller debe mostrar el bootloader `runw.exe` (modo sin consola).
- Al iniciar el `.exe` debe permanecer abierto sin mostrar el error
  `Failed to load Python DLL`.

## Verificación rápida

```bash
ls -l dist/calculadora/calculadora.exe
find dist/calculadora -maxdepth 2 -iname "python*.dll"
```

Antes de distribuir, probar `calculadora.exe` en la máquina destino verificando que
la interfaz abre sin consola y que se conservan `formulas.json` / `historial.json`
junto al ejecutable o en la ubicación esperada por la app.

## Notas para instaladores futuros

- Si se agrega un instalador (Inno Setup, NSIS, MSIX, etc.), empaquetar la carpeta
  completa `dist/calculadora/` (el `.exe` y `_internal/`), no solo el `.exe`.
- Mantener `console=False` en `calculadora.spec`; si se cambia a `True`, el
  ejecutable mostrará una consola.
- Si se actualiza Python o una dependencia, reconstruir con `--clean` y verificar
  que el DLL de Python incluido coincida con la versión usada en la compilación.
- `formulas.json` e `historial.json` están ignorados por Git; no incluirlos como
  archivos versionados del instalador salvo como plantillas vacías si el producto lo
  requiere.
