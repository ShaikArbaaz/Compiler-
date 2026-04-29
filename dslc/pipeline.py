from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from dslc.ast_nodes import ProgramNode
from dslc.codegen import create_codegen
from dslc.lexer import Lexer
from dslc.optimizer import ASTOptimizer, optimize_ir_with_report, select_inlineable_functions
from dslc.parser import Parser
from dslc.semantic import SemanticAnalyzer
from dslc.type_system import FunctionSymbol


@dataclass
class CompilationArtifact:
    tokens: list
    ast: object
    optimized_ast: object | None = None
    ir_text: str | None = None
    unoptimized_ir_text: str | None = None
    optimization_steps: list[str] = field(default_factory=list)


def parse_source(
    source: str,
    *,
    source_name: str = "<input>",
) -> tuple[list, ProgramNode]:
    tokens = Lexer(source, source_name=source_name).tokenize()
    ast = Parser(tokens, source_text=source, source_name=source_name).parse()
    return tokens, ast


def analyze_program(
    program: ProgramNode,
    *,
    source_text: str,
    source_name: str = "<input>",
    initial_variables: Mapping[str, str] | None = None,
    initial_functions: Mapping[str, FunctionSymbol] | None = None,
) -> SemanticAnalyzer:
    analyzer = SemanticAnalyzer(
        source_text=source_text,
        source_name=source_name,
        initial_variables=initial_variables,
        initial_functions=initial_functions,
    )
    analyzer.analyze(program)
    return analyzer


def compile_program(
    program: ProgramNode,
    *,
    source_text: str,
    source_name: str = "<input>",
    module_name: str = "dsl_module",
    generate_ir: bool = True,
    optimize: bool = False,
    tokens: list | None = None,
) -> CompilationArtifact:
    optimization_steps: list[str] = []
    optimized_ast = program
    inlineable_functions: set[str] = set()
    if optimize:
        optimizer = ASTOptimizer()
        optimized_ast = optimizer.optimize(program)
        optimization_steps.extend(optimizer.remarks)
        inlineable_functions = select_inlineable_functions(optimized_ast)
        for function_name in sorted(inlineable_functions):
            optimization_steps.append(
                f"Marked function {function_name!r} as alwaysinline for LLVM"
            )

    ir_text = None
    unoptimized_ir_text = None
    if generate_ir:
        generator = create_codegen(
            module_name=module_name,
            source_text=source_text,
            source_name=source_name,
            inline_functions=inlineable_functions,
        )
        unoptimized_ir_text = generator.build(optimized_ast)
        if optimize:
            ir_text, llvm_steps = optimize_ir_with_report(unoptimized_ir_text)
            optimization_steps.extend(llvm_steps)
        else:
            ir_text = unoptimized_ir_text

    return CompilationArtifact(
        tokens=tokens or [],
        ast=program,
        optimized_ast=optimized_ast,
        ir_text=ir_text,
        unoptimized_ir_text=unoptimized_ir_text,
        optimization_steps=optimization_steps,
    )


def compile_source(
    source: str,
    *,
    source_name: str = "<input>",
    module_name: str = "dsl_module",
    generate_ir: bool = True,
    optimize: bool = False,
) -> CompilationArtifact:
    tokens, ast = parse_source(source, source_name=source_name)
    analyze_program(ast, source_text=source, source_name=source_name)
    return compile_program(
        ast,
        source_text=source,
        source_name=source_name,
        module_name=module_name,
        generate_ir=generate_ir,
        optimize=optimize,
        tokens=tokens,
    )


def write_ir(ir_text: str, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(ir_text, encoding="utf-8")
    return output_path


def run_backend(
    backend_path: Path,
    ir_path: Path,
    *,
    runtime_source: Path,
    emit_exe: Path | None = None,
    execute: bool = False,
) -> None:
    if emit_exe is not None:
        emit_exe.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                str(backend_path),
                str(ir_path),
                "--emit-exe",
                str(emit_exe),
                "--runtime-source",
                str(runtime_source),
            ],
            check=True,
        )
        if execute:
            subprocess.run([str(emit_exe)], check=True)
        return

    if execute:
        subprocess.run([str(backend_path), str(ir_path), "--jit"], check=True)
