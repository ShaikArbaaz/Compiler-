from __future__ import annotations

import os
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, TextIO

from dslc.ast_nodes import (
    BoolNode,
    ExpressionStatementNode,
    FunctionDefinitionNode,
    NumberNode,
    PrintNode,
    ProgramNode,
    VariableDeclarationNode,
    VariableNode,
)
from dslc.errors import CompilerError, DSLCompilerError, SourceSpan
from dslc.jit import execute_ir
from dslc.optimizer import ASTOptimizer
from dslc.pipeline import (
    CompilationArtifact,
    analyze_program,
    compile_program,
    parse_source,
    write_ir,
)
from dslc.semantic import VariableSymbol
from dslc.type_system import BOOL_TYPE, FunctionSymbol, INT_TYPE

try:
    import readline  # type: ignore
except ImportError:
    readline = None


SYNTHETIC_SPAN = SourceSpan(line=1, column=1, end_column=1)
SNAPSHOT_START = 2147483647
SNAPSHOT_END = 2147483646
SNAPSHOT_INT_TAG = 0
SNAPSHOT_BOOL_TAG = 1

HELP_TEXT = """DSL REPL

Commands:
  help          Show this help text
  clear         Clear the terminal
  exit | quit   Exit the REPL

How to use it:
  Enter DSL code and submit an empty line to execute it.
  Variables and functions persist across snippets.
  A single value-producing expression like `x + 5;` prints automatically.

Example:
  let x: int = 10;
  x + 5;

Supported syntax:
  let declarations, assignments, fn definitions, print(...)
  if / else, while, return, break, continue
  int, bool, arithmetic, comparisons, &&, ||, !
"""


@dataclass
class SessionVariable:
    name: str
    type_name: str
    value: int | bool


def discover_backend_path(explicit_backend: Path | None = None) -> Path | None:
    if explicit_backend is not None:
        return explicit_backend

    backend_name = "dsl_backend.exe" if os.name == "nt" else "dsl_backend"
    candidates = [
        Path("build") / "backend-mingw" / backend_name,
        Path("build") / "backend" / backend_name,
        Path("build") / backend_name,
    ]

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def enable_history_support() -> None:
    if readline is None:
        return
    readline.set_history_length(1000)


class DSLRepl:
    def __init__(
        self,
        *,
        module_name: str = "dsl_module",
        optimize: bool = False,
        ir_output_path: Path | None = None,
        dump_callback: Callable[[CompilationArtifact], None] | None = None,
        stdout: TextIO | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self.module_name = module_name
        self.optimize = optimize
        self.ir_output_path = ir_output_path
        self.dump_callback = dump_callback
        self.stdout = stdout or sys.stdout
        self.stderr = stderr or sys.stderr
        self.variables: OrderedDict[str, SessionVariable] = OrderedDict()
        self.functions: OrderedDict[str, FunctionDefinitionNode] = OrderedDict()
        self.snippet_index = 0

        enable_history_support()

    def run(self) -> int:
        self.write_line(
            "DSL REPL. Submit an empty line to execute. Type 'help' for commands."
        )
        buffer: list[str] = []

        while True:
            prompt = "DSL > " if not buffer else "... "
            try:
                line = input(prompt)
            except EOFError:
                self.write_line("")
                break

            command = self.handle_command(line, buffer_active=bool(buffer))
            if command == "exit":
                break
            if command == "handled":
                continue

            if line.strip() == "" and not buffer:
                continue

            if line.strip() == "":
                source = "\n".join(buffer)
                buffer.clear()
                self.execute_source(source)
                continue

            buffer.append(line)

        return 0

    def handle_command(self, raw_line: str, *, buffer_active: bool) -> str | None:
        if buffer_active:
            return None

        command = raw_line.strip().lower()
        if command in {"exit", "quit", ".exit", ".quit"}:
            return "exit"
        if command in {"help", ".help"}:
            self.write_line(HELP_TEXT)
            return "handled"
        if command in {"clear", ".clear"}:
            os.system("cls" if os.name == "nt" else "clear")
            return "handled"
        return None

    def execute_source(self, source: str) -> bool:
        source = source.rstrip()
        if not source:
            return True

        self.snippet_index += 1
        source_name = f"<repl:{self.snippet_index}>"

        try:
            tokens, snippet_program = parse_source(source, source_name=source_name)
            analyzer = analyze_program(
                snippet_program,
                source_text=source,
                source_name=source_name,
                initial_variables=self.variable_types(),
                initial_functions=self.function_symbols(),
            )

            execution_program = self.build_execution_program(
                snippet_program,
                analyzer=analyzer,
                final_variables=analyzer.global_variables,
            )
            artifact = compile_program(
                execution_program,
                source_text=source,
                source_name=source_name,
                module_name=self.module_name,
                generate_ir=True,
                optimize=self.optimize,
            )

            if self.dump_callback is not None:
                self.dump_callback(
                    CompilationArtifact(
                        tokens=tokens,
                        ast=snippet_program,
                        optimized_ast=(
                            ASTOptimizer().optimize(snippet_program)
                            if self.optimize
                            else snippet_program
                        ),
                        ir_text=artifact.ir_text,
                        unoptimized_ir_text=artifact.unoptimized_ir_text,
                        optimization_steps=artifact.optimization_steps,
                    )
                )

            if self.ir_output_path is not None:
                write_ir(artifact.ir_text or "", self.ir_output_path)
            result = execute_ir(
                artifact.ir_text or "",
                module_name=self.module_name,
            )
            user_lines, snapshot_values = self.parse_snapshot_output(
                result.stdout,
                list(analyzer.global_variables.values()),
            )

            self.emit_user_output(user_lines)
            if result.stderr.strip():
                self.write_error(result.stderr.rstrip())

            self.commit_state(
                snippet_program,
                analyzer.global_variables,
                snapshot_values,
            )
            return True
        except CompilerError as exc:
            self.write_error(exc.render(use_color=True))
            return False
        except DSLCompilerError as exc:
            self.write_error(f"\033[31merror\033[0m {exc}")
            return False

    def build_execution_program(
        self,
        snippet_program: ProgramNode,
        *,
        analyzer,
        final_variables: Mapping[str, VariableSymbol],
    ) -> ProgramNode:
        return ProgramNode(
            functions=[*self.functions.values(), *snippet_program.functions],
            statements=[
                *self.build_prelude_statements(),
                *self.build_execution_statements(snippet_program, analyzer),
                *self.build_snapshot_statements(final_variables),
            ],
            span=snippet_program.span,
        )

    def build_execution_statements(
        self,
        snippet_program: ProgramNode,
        analyzer,
    ) -> list:
        if self.should_auto_print_expression(snippet_program, analyzer):
            expression_statement = snippet_program.statements[0]
            return [
                PrintNode(
                    expression=expression_statement.expression,
                    span=expression_statement.span,
                )
            ]
        return list(snippet_program.statements)

    def should_auto_print_expression(
        self,
        snippet_program: ProgramNode,
        analyzer,
    ) -> bool:
        if snippet_program.functions or len(snippet_program.statements) != 1:
            return False

        statement = snippet_program.statements[0]
        if not isinstance(statement, ExpressionStatementNode):
            return False

        return analyzer.statement_types.get(id(statement)) in {INT_TYPE, BOOL_TYPE}

    def build_prelude_statements(self) -> list[VariableDeclarationNode]:
        return [
            VariableDeclarationNode(
                name=variable.name,
                annotation=variable.type_name,
                value=self.literal_node(variable.type_name, variable.value),
                span=SYNTHETIC_SPAN,
            )
            for variable in self.variables.values()
        ]

    def build_snapshot_statements(
        self,
        final_variables: Mapping[str, VariableSymbol],
    ) -> list[PrintNode]:
        statements: list[PrintNode] = [self.synthetic_print_number(SNAPSHOT_START)]

        for symbol in final_variables.values():
            tag = SNAPSHOT_BOOL_TAG if symbol.type_name == BOOL_TYPE else SNAPSHOT_INT_TAG
            statements.append(self.synthetic_print_number(tag))
            statements.append(
                PrintNode(
                    expression=VariableNode(name=symbol.name, span=SYNTHETIC_SPAN),
                    span=SYNTHETIC_SPAN,
                )
            )

        statements.append(self.synthetic_print_number(len(final_variables)))
        statements.append(self.synthetic_print_number(SNAPSHOT_END))
        return statements

    def parse_snapshot_output(
        self,
        stdout: str,
        final_symbols: list[VariableSymbol],
    ) -> tuple[list[str], list[int | bool]]:
        lines = stdout.splitlines()
        if len(lines) < 2:
            raise DSLCompilerError("REPL execution did not return a state snapshot")

        if lines[-1] != str(SNAPSHOT_END):
            raise DSLCompilerError("REPL output is missing the snapshot footer")

        try:
            count = int(lines[-2])
        except ValueError as exc:
            raise DSLCompilerError("REPL returned an invalid snapshot count") from exc

        if count != len(final_symbols):
            raise DSLCompilerError(
                "REPL snapshot count does not match the active variable set"
            )

        cursor = len(lines) - 3
        values: list[int | bool] = []
        for symbol in reversed(final_symbols):
            if cursor < 1:
                raise DSLCompilerError("REPL snapshot ended unexpectedly")

            raw_value = lines[cursor]
            raw_tag = lines[cursor - 1]
            cursor -= 2

            expected_tag = (
                str(SNAPSHOT_BOOL_TAG)
                if symbol.type_name == BOOL_TYPE
                else str(SNAPSHOT_INT_TAG)
            )
            if raw_tag != expected_tag:
                raise DSLCompilerError(
                    f"REPL snapshot type mismatch for variable {symbol.name!r}"
                )

            values.append(self.parse_snapshot_value(symbol, raw_value))

        if cursor < 0 or lines[cursor] != str(SNAPSHOT_START):
            raise DSLCompilerError("REPL output is missing the snapshot header")

        values.reverse()
        return lines[:cursor], values

    def parse_snapshot_value(
        self,
        symbol: VariableSymbol,
        raw_value: str,
    ) -> int | bool:
        if symbol.type_name == BOOL_TYPE:
            if raw_value == "true":
                return True
            if raw_value == "false":
                return False
            raise DSLCompilerError(
                f"REPL snapshot for variable {symbol.name!r} is not a valid bool"
            )

        if symbol.type_name == INT_TYPE:
            try:
                return int(raw_value)
            except ValueError as exc:
                raise DSLCompilerError(
                    f"REPL snapshot for variable {symbol.name!r} is not a valid int"
                ) from exc

        raise DSLCompilerError(
            f"REPL cannot persist values of unsupported type {symbol.type_name!r}"
        )

    def commit_state(
        self,
        snippet_program: ProgramNode,
        final_variables: Mapping[str, VariableSymbol],
        snapshot_values: list[int | bool],
    ) -> None:
        for function in snippet_program.functions:
            self.functions[function.name] = function

        updated_variables: OrderedDict[str, SessionVariable] = OrderedDict()
        for symbol, value in zip(final_variables.values(), snapshot_values):
            updated_variables[symbol.name] = SessionVariable(
                name=symbol.name,
                type_name=symbol.type_name,
                value=value,
            )
        self.variables = updated_variables

    def variable_types(self) -> dict[str, str]:
        return {
            name: variable.type_name
            for name, variable in self.variables.items()
        }

    def function_symbols(self) -> dict[str, FunctionSymbol]:
        return {
            name: FunctionSymbol(
                name=name,
                parameter_names=tuple(
                    parameter.name for parameter in function.parameters
                ),
                parameter_types=tuple(
                    parameter.type_name for parameter in function.parameters
                ),
                return_type=function.return_type,
            )
            for name, function in self.functions.items()
        }

    def literal_node(self, type_name: str, value: int | bool):
        if type_name == BOOL_TYPE:
            return BoolNode(value=bool(value), span=SYNTHETIC_SPAN)
        return NumberNode(value=int(value), span=SYNTHETIC_SPAN)

    def synthetic_print_number(self, value: int) -> PrintNode:
        return PrintNode(
            expression=NumberNode(value=value, span=SYNTHETIC_SPAN),
            span=SYNTHETIC_SPAN,
        )

    def emit_user_output(self, lines: list[str]) -> None:
        if not lines:
            return
        self.write_line("\n".join(lines))

    def write_line(self, message: str) -> None:
        self.stdout.write(f"{message}\n")
        self.stdout.flush()

    def write_error(self, message: str) -> None:
        self.stderr.write(f"{message}\n")
        self.stderr.flush()
