from __future__ import annotations

from dataclasses import dataclass, field


RED = "\033[31m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


@dataclass(frozen=True)
class SourceSpan:
    line: int
    column: int
    end_column: int | None = None

    @property
    def width(self) -> int:
        if self.end_column is None:
            return 1
        return max(1, self.end_column - self.column + 1)

    def to_dict(self) -> dict[str, int]:
        return {
            "line": self.line,
            "column": self.column,
            "end_column": self.end_column or self.column,
        }


@dataclass(frozen=True)
class Diagnostic:
    phase: str
    message: str
    span: SourceSpan
    source_name: str
    source_text: str
    hint: str | None = None
    note: str | None = None

    def render(self, *, use_color: bool = True) -> str:
        header_prefix = f"{BOLD}{RED}" if use_color else ""
        reset = RESET if use_color else ""
        lines = self.source_text.splitlines()
        source_line = (
            lines[self.span.line - 1]
            if 1 <= self.span.line <= len(lines)
            else ""
        )
        caret_padding = " " * max(0, self.span.column - 1)
        underline = "^" + "~" * max(0, self.span.width - 1)

        rendered = [
            (
                f"{header_prefix}error[{self.phase}]{reset} "
                f"{self.source_name}:{self.span.line}:{self.span.column}: {self.message}"
            ),
            f"{DIM if use_color else ''}   |{reset}",
            f"{DIM if use_color else ''}{self.span.line:>3} |{reset} {source_line}",
            f"{DIM if use_color else ''}   |{reset} {caret_padding}{RED if use_color else ''}{underline}{reset}",
        ]
        if self.hint:
            rendered.append(f"{DIM if use_color else ''}hint:{reset} {self.hint}")
        if self.note:
            rendered.append(f"{DIM if use_color else ''}note:{reset} {self.note}")
        return "\n".join(rendered)


class DSLCompilerError(Exception):
    """Base class for compiler failures."""


class CompilerError(DSLCompilerError):
    def __init__(self, phase: str, diagnostics: list[Diagnostic]) -> None:
        self.phase = phase
        self.diagnostics = diagnostics
        super().__init__(self.render())

    def render(self, *, use_color: bool = True) -> str:
        return "\n\n".join(
            diagnostic.render(use_color=use_color) for diagnostic in self.diagnostics
        )

    def __str__(self) -> str:
        return self.render()


class LexerError(CompilerError):
    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__("lexer", diagnostics)


class ParserError(CompilerError):
    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__("parser", diagnostics)


class SemanticError(CompilerError):
    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__("semantic", diagnostics)


class CodegenError(CompilerError):
    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        super().__init__("codegen", diagnostics)


def make_diagnostic(
    *,
    phase: str,
    message: str,
    source_name: str,
    source_text: str,
    line: int,
    column: int,
    end_column: int | None = None,
    hint: str | None = None,
    note: str | None = None,
) -> Diagnostic:
    return Diagnostic(
        phase=phase,
        message=message,
        span=SourceSpan(line=line, column=column, end_column=end_column),
        source_name=source_name,
        source_text=source_text,
        hint=hint,
        note=note,
    )


@dataclass
class DiagnosticBag:
    phase: str
    source_name: str
    source_text: str
    diagnostics: list[Diagnostic] = field(default_factory=list)

    def add(
        self,
        message: str,
        *,
        line: int,
        column: int,
        end_column: int | None = None,
        hint: str | None = None,
        note: str | None = None,
    ) -> None:
        self.diagnostics.append(
            make_diagnostic(
                phase=self.phase,
                message=message,
                source_name=self.source_name,
                source_text=self.source_text,
                line=line,
                column=column,
                end_column=end_column,
                hint=hint,
                note=note,
            )
        )

    def extend(self, diagnostics: list[Diagnostic]) -> None:
        self.diagnostics.extend(diagnostics)

    def raise_if_any(self, error_type: type[CompilerError]) -> None:
        if self.diagnostics:
            raise error_type(self.diagnostics)
