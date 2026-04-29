from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import TextIO

from dslc.codegen import has_llvmlite
from dslc.errors import DSLCompilerError

try:
    from llvmlite import binding
except ImportError:
    binding = None


_LLVM_INITIALIZED = False


@dataclass
class JITExecutionResult:
    stdout: str
    stderr: str
    returncode: int
    engine: str


class _OutputSink:
    def __init__(self, stream: TextIO | None = None) -> None:
        self.stream = stream
        self.lines: list[str] = []

    def emit_line(self, text: str) -> None:
        self.lines.append(text)
        if self.stream is not None:
            self.stream.write(f"{text}\n")
            self.stream.flush()

    @property
    def text(self) -> str:
        if not self.lines:
            return ""
        return "\n".join(self.lines) + "\n"


class _JITRuntime:
    def __init__(self, sink: _OutputSink) -> None:
        self.sink = sink

        @ctypes.CFUNCTYPE(None, ctypes.c_int)
        def print_i32(value: int) -> None:
            self.sink.emit_line(str(int(value)))

        @ctypes.CFUNCTYPE(None, ctypes.c_bool)
        def print_bool(value: bool) -> None:
            self.sink.emit_line("true" if bool(value) else "false")

        self.print_i32 = print_i32
        self.print_bool = print_bool

    def imported_symbols(self) -> dict[str, int]:
        return {
            "print_i32": ctypes.cast(self.print_i32, ctypes.c_void_p).value,
            "print_bool": ctypes.cast(self.print_bool, ctypes.c_void_p).value,
        }


def ensure_jit_available() -> None:
    if not has_llvmlite() or binding is None:
        raise DSLCompilerError(
            "llvmlite is required for in-memory JIT execution. "
            "Use the Conda Python environment for full compilation."
        )


def initialize_llvm() -> None:
    global _LLVM_INITIALIZED
    ensure_jit_available()
    if _LLVM_INITIALIZED:
        return

    binding.initialize_native_target()
    binding.initialize_native_asmprinter()
    if hasattr(binding, "check_jit_execution"):
        binding.check_jit_execution()
    _LLVM_INITIALIZED = True


def execute_ir(
    ir_text: str,
    *,
    entry_point: str = "main",
    module_name: str = "dsl_module",
    stdout: TextIO | None = None,
) -> JITExecutionResult:
    initialize_llvm()
    sink = _OutputSink(stdout)
    runtime = _JITRuntime(sink)

    try:
        if hasattr(binding, "create_lljit_compiler") and hasattr(binding, "JITLibraryBuilder"):
            return _execute_with_orc(
                ir_text,
                runtime,
                sink,
                entry_point=entry_point,
                module_name=module_name,
            )
        return _execute_with_mcjit(
            ir_text,
            runtime,
            sink,
            entry_point=entry_point,
        )
    except RuntimeError as exc:
        raise DSLCompilerError(f"JIT execution failed: {exc}") from exc


def _execute_with_orc(
    ir_text: str,
    runtime: _JITRuntime,
    sink: _OutputSink,
    *,
    entry_point: str,
    module_name: str,
) -> JITExecutionResult:
    target_machine = binding.Target.from_default_triple().create_target_machine()
    jit = binding.create_lljit_compiler(target_machine)
    library = binding.JITLibraryBuilder()
    library.add_ir(ir_text)
    for name, address in runtime.imported_symbols().items():
        library.import_symbol(name, address)
    library.export_symbol(entry_point)
    tracker = library.link(jit, module_name)
    try:
        address = tracker[entry_point]
    except KeyError as exc:
        raise DSLCompilerError(
            f"Unable to find function {entry_point!r} in JIT module"
        ) from exc
    if address == 0:
        raise DSLCompilerError(f"Unable to find function {entry_point!r} in JIT module")

    entry = ctypes.CFUNCTYPE(ctypes.c_int)(address)
    exit_code = int(entry())
    return JITExecutionResult(
        stdout=sink.text,
        stderr="",
        returncode=exit_code,
        engine="orc-jit",
    )


def _execute_with_mcjit(
    ir_text: str,
    runtime: _JITRuntime,
    sink: _OutputSink,
    *,
    entry_point: str,
) -> JITExecutionResult:
    target_machine = binding.Target.from_default_triple().create_target_machine()
    engine = binding.create_mcjit_compiler(binding.parse_assembly(""), target_machine)
    for name, address in runtime.imported_symbols().items():
        binding.add_symbol(name, address)

    module = binding.parse_assembly(ir_text)
    module.verify()
    engine.add_module(module)
    engine.finalize_object()
    engine.run_static_constructors()

    address = engine.get_function_address(entry_point)
    if address == 0:
        raise DSLCompilerError(f"Unable to find function {entry_point!r} in JIT module")

    entry = ctypes.CFUNCTYPE(ctypes.c_int)(address)
    exit_code = int(entry())
    engine.run_static_destructors()

    return JITExecutionResult(
        stdout=sink.text,
        stderr="",
        returncode=exit_code,
        engine="mcjit",
    )
