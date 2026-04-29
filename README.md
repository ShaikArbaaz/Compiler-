# Hybrid DSL Compiler

A small compiler for a custom DSL with:

- a Python frontend for lexing, parsing, semantic checks, optimization, and LLVM IR generation
- a C backend that loads LLVM IR, runs it with MCJIT, or emits a native `.exe`

This README is written as a terminal-first guide for running the project on Windows PowerShell.

## What You Can Run

- frontend validation only
- LLVM IR generation
- in-memory JIT execution (no backend required)
- native `.exe` generation
- frontend tests
- interactive REPL

## Project Layout

```text
dslc/                   Python frontend package
backend/                C backend using LLVM's C API
examples/basic.dsl      Simple example
examples/control_flow.dsl
examples/advanced.dsl   Functions + bools + break/continue
docs/grammar.ebnf       DSL grammar
tests/                  Frontend tests
```

## Terminal Steps

All commands below should be run from the project root:

```powershell
cd "C:\Users\muska\OneDrive\Documents\Compiler Design\Compiler"
```

### 1. Check Your Python

```powershell
python --version
```

Frontend-only commands work with plain Python. Full LLVM IR generation needs `llvmlite`.

If `python -m dslc ... --emit-llvm` says `llvmlite is required`, use the Conda Python that has LLVM support:

```powershell
C:\Users\muska\miniconda3\python.exe --version
```

### 2. Install `llvmlite` For Full Compilation

Frontend-only checks do not require extra packages.

If you want LLVM IR generation, JIT execution, or native `.exe` output, install `llvmlite` in the validated Conda Python:

```powershell
C:\Users\muska\miniconda3\python.exe -m pip install llvmlite
```

### 3. Run a Frontend-Only Check

This verifies lexing, parsing, and semantic analysis without generating LLVM IR:

```powershell
python -m dslc examples\basic.dsl --check-only
```

Expected result:

```text
Frontend validation completed successfully.
```

### 4. Run Frontend Tests

```powershell
python -m unittest tests.test_frontend
```

## Build The Backend

You only need this section if you want native `.exe` output.

### 5. Add LLVM To PATH

The backend loads `LLVM-C.dll` at runtime, so the Conda LLVM binaries need to be on `PATH`:

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
```

### 6. Configure The C Backend

```powershell
cmake -S backend -B build/backend-mingw -G "MinGW Makefiles" `
  -DCMAKE_C_COMPILER=C:/Users/muska/miniconda3/Library/bin/x86_64-w64-mingw32-gcc.exe `
  -DCMAKE_MAKE_PROGRAM=C:/MinGW/bin/mingw32-make.exe `
  -DLLVM_DIR=C:/Users/muska/miniconda3/Library/lib/cmake/llvm
```

### 7. Build The Backend

```powershell
cmake --build build/backend-mingw --config Release
```

This produces:

```text
build/backend-mingw/dsl_backend.exe
```

If that file already exists, you can skip steps 6 and 7.

## Run The Compiler

For the next commands, stay in the project root.

### 8. Emit LLVM IR

Use the Conda Python for full compilation:

```powershell
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl --emit-llvm build\advanced.ll
```

### 9. Execute With The Backend JIT

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl `
  --execute
```

This runs through an in-memory LLVM JIT (no `.ll` file required unless you pass `--emit-llvm`).

### 10. Build A Native `.exe`

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl `
  --emit-llvm build\advanced_native.ll `
  --backend build\backend-mingw\dsl_backend.exe `
  --emit-exe build\advanced.exe
```

### 11. Build And Run The Native `.exe`

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl `
  --emit-llvm build\advanced_native.ll `
  --backend build\backend-mingw\dsl_backend.exe `
  --emit-exe build\advanced.exe `
  --execute
```

## Useful Commands

### Dump Tokens, AST, Optimized AST, And IR

```powershell
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl `
  --debug `
  --optimize `
  --emit-llvm build\advanced_debug.ll
```

### Start The REPL

The REPL executes snippets immediately, keeps top-level variables and functions across entries, and auto-prints single value-producing expressions like `x + 5;`.

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
C:\Users\muska\miniconda3\python.exe -m dslc --repl
```

Inside the REPL:

```text
DSL > let x: int = 10;
...
DSL > x + 5;
...
15
DSL > help
DSL > clear
DSL > quit
```

You do not need `print(...)` for inputs like `x + 5;`.

### Use A Different Example

```powershell
python -m dslc examples\control_flow.dsl --check-only
python -m dslc examples\advanced.dsl --check-only
```

## Language Features

- `let` declarations with optional static typing
- type inference from expressions
- built-in types: `int`, `bool`, `void`
- user-defined functions
- arithmetic and comparisons
- `&&`, `||`, `!`
- `if`, `else`, `while`
- `return`, `break`, `continue`
- `print(...)`
- block scoping with `{ ... }`

The grammar is in [docs/grammar.ebnf](docs/grammar.ebnf).

## Example Output

The sample programs currently produce:

- `examples/basic.dsl` -> `42`
- `examples/control_flow.dsl` -> `18`
- `examples/advanced.dsl` -> prints `12` and then `true`

## Troubleshooting

### `llvmlite is required`

Use the Conda Python instead of plain `python`:

```powershell
C:\Users\muska\miniconda3\python.exe -m dslc examples\advanced.dsl --emit-llvm build\advanced.ll
```

### `Unable to load LLVM-C.dll`

Make sure this runs before backend/native commands:

```powershell
$env:PATH='C:\Users\muska\miniconda3\Library\bin;' + $env:PATH
```

### Backend executable not found

Build it first:

```powershell
cmake -S backend -B build/backend-mingw -G "MinGW Makefiles" `
  -DCMAKE_C_COMPILER=C:/Users/muska/miniconda3/Library/bin/x86_64-w64-mingw32-gcc.exe `
  -DCMAKE_MAKE_PROGRAM=C:/MinGW/bin/mingw32-make.exe `
  -DLLVM_DIR=C:/Users/muska/miniconda3/Library/lib/cmake/llvm
cmake --build build/backend-mingw --config Release
```
