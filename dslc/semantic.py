from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches
from typing import Mapping

from dslc.ast_nodes import (
    AssignmentNode,
    BinaryOpNode,
    BlockNode,
    BoolNode,
    BreakNode,
    CallNode,
    ContinueNode,
    ExpressionStatementNode,
    FunctionDefinitionNode,
    IfNode,
    NumberNode,
    PrintNode,
    ProgramNode,
    ReturnNode,
    UnaryOpNode,
    VariableDeclarationNode,
    VariableNode,
    WhileNode,
)
from dslc.errors import DiagnosticBag, SemanticError
from dslc.type_system import (
    BOOL_TYPE,
    ERROR_TYPE,
    FunctionSymbol,
    INT_TYPE,
    VOID_TYPE,
)


@dataclass
class VariableSymbol:
    name: str
    type_name: str


class SemanticAnalyzer:
    def __init__(
        self,
        *,
        source_text: str,
        source_name: str = "<input>",
        initial_variables: Mapping[str, str] | None = None,
        initial_functions: Mapping[str, FunctionSymbol] | None = None,
    ) -> None:
        self.source_text = source_text
        self.source_name = source_name
        self.diagnostics = DiagnosticBag(
            phase="semantic", source_name=source_name, source_text=source_text
        )
        self.initial_variables = dict(initial_variables or {})
        self.initial_functions = dict(initial_functions or {})
        self.variable_scopes: list[dict[str, VariableSymbol]] = []
        self.functions: dict[str, FunctionSymbol] = {}
        self.global_variables: dict[str, VariableSymbol] = {}
        self.global_functions: dict[str, FunctionSymbol] = {}
        self.statement_types: dict[int, str] = {}
        self.current_return_type: str | None = None
        self.current_function_name: str | None = None
        self.loop_depth = 0

    def analyze(self, program: ProgramNode) -> None:
        self.collect_function_signatures(program)
        self.statement_types = {}
        self.variable_scopes = [
            {
                name: VariableSymbol(name=name, type_name=type_name)
                for name, type_name in self.initial_variables.items()
            }
        ]
        self.current_return_type = None
        self.current_function_name = None

        for statement in program.statements:
            self.visit_statement(statement)

        self.global_variables = dict(self.variable_scopes[0])
        self.global_functions = dict(self.functions)

        for function in program.functions:
            self.analyze_function(function)

        self.diagnostics.raise_if_any(SemanticError)

    def collect_function_signatures(self, program: ProgramNode) -> None:
        self.functions = dict(self.initial_functions)
        for function in program.functions:
            if function.name in {"main", "print", "print_i32", "print_bool"}:
                self.report(
                    function,
                    f"Function name {function.name!r} is reserved",
                )
                continue
            if function.name in self.functions:
                self.report(
                    function,
                    f"Function {function.name!r} is already declared",
                )
                continue

            parameter_names = [parameter.name for parameter in function.parameters]
            if len(parameter_names) != len(set(parameter_names)):
                self.report(
                    function,
                    f"Function {function.name!r} has duplicate parameter names",
                )

            for parameter in function.parameters:
                if parameter.type_name == VOID_TYPE:
                    self.report(
                        parameter,
                        f"Parameter {parameter.name!r} cannot have type 'void'",
                    )

            self.functions[function.name] = FunctionSymbol(
                name=function.name,
                parameter_names=tuple(parameter_names),
                parameter_types=tuple(
                    parameter.type_name for parameter in function.parameters
                ),
                return_type=function.return_type,
            )

    def analyze_function(self, function: FunctionDefinitionNode) -> None:
        signature = self.functions.get(function.name)
        if signature is None:
            return

        self.variable_scopes = [{}]
        self.current_return_type = signature.return_type
        self.current_function_name = signature.name
        self.loop_depth = 0

        for parameter in function.parameters:
            if parameter.name in self.current_scope():
                self.report(parameter, f"Parameter {parameter.name!r} is duplicated")
                continue
            self.current_scope()[parameter.name] = VariableSymbol(
                name=parameter.name, type_name=parameter.type_name
            )

        self.visit_statement(function.body)

        if signature.return_type != VOID_TYPE and not self.block_guarantees_return(function.body):
            self.report(
                function,
                (
                    f"Function {function.name!r} may exit without returning a value "
                    f"of type {signature.return_type!r}"
                ),
            )

    def visit_statement(self, node: object) -> None:
        if isinstance(node, VariableDeclarationNode):
            value_type = self.visit_expression(node.value)
            declared_type = node.annotation or value_type

            if declared_type == VOID_TYPE:
                self.report(node, f"Variable {node.name!r} cannot have type 'void'")
                return

            if node.annotation is not None and value_type != ERROR_TYPE:
                if node.annotation != value_type:
                    self.report(
                        node,
                        (
                            f"Cannot initialize variable {node.name!r} of type "
                            f"{node.annotation!r} with a value of type {value_type!r}"
                        ),
                    )

            if node.name in self.current_scope():
                self.report(node, f"Variable {node.name!r} is already declared here")
                return

            self.current_scope()[node.name] = VariableSymbol(
                name=node.name,
                type_name=declared_type,
            )
            return

        if isinstance(node, AssignmentNode):
            symbol = self.lookup_variable(node.name)
            value_type = self.visit_expression(node.value)
            if symbol is None:
                hint = self.closest_variable_hint(node.name)
                self.report(
                    node,
                    f"Variable {node.name!r} must be declared before assignment",
                    hint=hint,
                )
                return
            if value_type != ERROR_TYPE and symbol.type_name != value_type:
                self.report(
                    node,
                    (
                        f"Cannot assign a value of type {value_type!r} to variable "
                        f"{node.name!r} of type {symbol.type_name!r}"
                    ),
                )
            return

        if isinstance(node, PrintNode):
            value_type = self.visit_expression(node.expression)
            if value_type not in {INT_TYPE, BOOL_TYPE, ERROR_TYPE}:
                self.report(node, "print(...) only supports int and bool values")
            return

        if isinstance(node, ExpressionStatementNode):
            expression_type = self.visit_expression(node.expression)
            self.statement_types[id(node)] = expression_type
            return

        if isinstance(node, BlockNode):
            self.push_scope()
            try:
                for statement in node.statements:
                    self.visit_statement(statement)
            finally:
                self.pop_scope()
            return

        if isinstance(node, IfNode):
            condition_type = self.visit_expression(node.condition)
            if condition_type not in {BOOL_TYPE, ERROR_TYPE}:
                self.report(node.condition, "if conditions must have type 'bool'")
            self.visit_statement(node.then_branch)
            if node.else_branch is not None:
                self.visit_statement(node.else_branch)
            return

        if isinstance(node, WhileNode):
            condition_type = self.visit_expression(node.condition)
            if condition_type not in {BOOL_TYPE, ERROR_TYPE}:
                self.report(node.condition, "while conditions must have type 'bool'")

            self.loop_depth += 1
            try:
                self.visit_statement(node.body)
            finally:
                self.loop_depth -= 1
            return

        if isinstance(node, ReturnNode):
            if self.current_return_type is None:
                self.report(node, "return is only valid inside a function")
                return

            if self.current_return_type == VOID_TYPE:
                if node.expression is not None:
                    value_type = self.visit_expression(node.expression)
                    if value_type != ERROR_TYPE:
                        self.report(
                            node,
                            (
                                f"Function {self.current_function_name!r} has return "
                                f"type 'void' and cannot return a value"
                            ),
                        )
                return

            if node.expression is None:
                self.report(
                    node,
                    (
                        f"Function {self.current_function_name!r} must return a value "
                        f"of type {self.current_return_type!r}"
                    ),
                )
                return

            value_type = self.visit_expression(node.expression)
            if value_type != ERROR_TYPE and value_type != self.current_return_type:
                self.report(
                    node,
                    (
                        f"Function {self.current_function_name!r} must return "
                        f"{self.current_return_type!r}, not {value_type!r}"
                    ),
                )
            return

        if isinstance(node, BreakNode):
            if self.loop_depth == 0:
                self.report(node, "break is only valid inside a loop")
            return

        if isinstance(node, ContinueNode):
            if self.loop_depth == 0:
                self.report(node, "continue is only valid inside a loop")
            return

        self.report(node, f"Unsupported statement node {type(node).__name__}")

    def visit_expression(self, node: object) -> str:
        if isinstance(node, NumberNode):
            return INT_TYPE

        if isinstance(node, BoolNode):
            return BOOL_TYPE

        if isinstance(node, VariableNode):
            symbol = self.lookup_variable(node.name)
            if symbol is None:
                hint = self.closest_variable_hint(node.name)
                self.report(
                    node,
                    f"Variable {node.name!r} must be declared before use",
                    hint=hint,
                )
                return ERROR_TYPE
            return symbol.type_name

        if isinstance(node, CallNode):
            function = self.functions.get(node.name)
            if function is None:
                hint = self.closest_function_hint(node.name)
                self.report(
                    node,
                    f"Function {node.name!r} is not declared",
                    hint=hint,
                )
                for argument in node.arguments:
                    self.visit_expression(argument)
                return ERROR_TYPE

            if len(node.arguments) != len(function.parameter_types):
                self.report(
                    node,
                    (
                        f"Function {node.name!r} expects {len(function.parameter_types)} "
                        f"argument(s) but received {len(node.arguments)}"
                    ),
                )

            for argument, expected_type in zip(node.arguments, function.parameter_types):
                argument_type = self.visit_expression(argument)
                if argument_type != ERROR_TYPE and argument_type != expected_type:
                    self.report(
                        argument,
                        (
                            f"Expected argument of type {expected_type!r} but found "
                            f"{argument_type!r}"
                        ),
                    )

            for argument in node.arguments[len(function.parameter_types) :]:
                self.visit_expression(argument)

            return function.return_type

        if isinstance(node, UnaryOpNode):
            operand_type = self.visit_expression(node.operand)
            if node.operator == "-":
                if operand_type not in {INT_TYPE, ERROR_TYPE}:
                    self.report(node, "Unary '-' only supports values of type 'int'")
                    return ERROR_TYPE
                return INT_TYPE
            if node.operator == "!":
                if operand_type not in {BOOL_TYPE, ERROR_TYPE}:
                    self.report(node, "Unary '!' only supports values of type 'bool'")
                    return ERROR_TYPE
                return BOOL_TYPE
            self.report(node, f"Unsupported unary operator {node.operator!r}")
            return ERROR_TYPE

        if isinstance(node, BinaryOpNode):
            left_type = self.visit_expression(node.left)
            right_type = self.visit_expression(node.right)
            operator = node.operator

            if operator in {"+", "-", "*", "/"}:
                return self.require_binary_types(
                    node, left_type, right_type, INT_TYPE, result_type=INT_TYPE
                )

            if operator in {"<", "<=", ">", ">="}:
                return self.require_binary_types(
                    node, left_type, right_type, INT_TYPE, result_type=BOOL_TYPE
                )

            if operator in {"&&", "||"}:
                return self.require_binary_types(
                    node, left_type, right_type, BOOL_TYPE, result_type=BOOL_TYPE
                )

            if operator in {"==", "!="}:
                if left_type == ERROR_TYPE or right_type == ERROR_TYPE:
                    return ERROR_TYPE
                if left_type != right_type:
                    self.report(
                        node,
                        (
                            f"Operator {operator!r} requires both operands to have the "
                            f"same type, but found {left_type!r} and {right_type!r}"
                        ),
                    )
                    return ERROR_TYPE
                return BOOL_TYPE

            self.report(node, f"Unsupported binary operator {operator!r}")
            return ERROR_TYPE

        self.report(node, f"Unsupported expression node {type(node).__name__}")
        return ERROR_TYPE

    def require_binary_types(
        self,
        node: BinaryOpNode,
        left_type: str,
        right_type: str,
        expected: str,
        *,
        result_type: str,
    ) -> str:
        if left_type == ERROR_TYPE or right_type == ERROR_TYPE:
            return ERROR_TYPE
        if left_type != expected or right_type != expected:
            self.report(
                node,
                (
                    f"Operator {node.operator!r} requires operands of type "
                    f"{expected!r}, but found {left_type!r} and {right_type!r}"
                ),
            )
            return ERROR_TYPE
        return result_type

    def block_guarantees_return(self, block: BlockNode) -> bool:
        for statement in block.statements:
            if self.statement_guarantees_return(statement):
                return True
        return False

    def statement_guarantees_return(self, statement: object) -> bool:
        if isinstance(statement, ReturnNode):
            return True
        if isinstance(statement, BlockNode):
            return self.block_guarantees_return(statement)
        if isinstance(statement, IfNode):
            return (
                statement.else_branch is not None
                and self.block_guarantees_return(statement.then_branch)
                and self.block_guarantees_return(statement.else_branch)
            )
        return False

    def current_scope(self) -> dict[str, VariableSymbol]:
        return self.variable_scopes[-1]

    def push_scope(self) -> None:
        self.variable_scopes.append({})

    def pop_scope(self) -> None:
        self.variable_scopes.pop()

    def lookup_variable(self, name: str) -> VariableSymbol | None:
        for scope in reversed(self.variable_scopes):
            symbol = scope.get(name)
            if symbol is not None:
                return symbol
        return None

    def report(self, node: object, message: str, *, hint: str | None = None) -> None:
        span = getattr(node, "span")
        self.diagnostics.add(
            message,
            line=span.line,
            column=span.column,
            end_column=span.end_column,
            hint=hint,
        )

    def closest_variable_hint(self, name: str) -> str | None:
        names = []
        for scope in self.variable_scopes:
            names.extend(scope.keys())
        suggestion = self.closest_match(name, names)
        if suggestion is None:
            return None
        return f"Did you mean '{suggestion}'?"

    def closest_function_hint(self, name: str) -> str | None:
        suggestion = self.closest_match(name, list(self.functions.keys()) + ["print"])
        if suggestion is None:
            return None
        return f"Did you mean '{suggestion}'?"

    def closest_match(self, word: str, choices: list[str]) -> str | None:
        matches = get_close_matches(word, choices, n=1, cutoff=0.6)
        return matches[0] if matches else None
