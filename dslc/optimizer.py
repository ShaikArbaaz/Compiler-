from __future__ import annotations

from dataclasses import replace

from dslc.ast_nodes import (
    ASTNode,
    BinaryOpNode,
    BlockNode,
    BoolNode,
    BreakNode,
    ContinueNode,
    ExpressionStatementNode,
    FunctionDefinitionNode,
    IfNode,
    NumberNode,
    ProgramNode,
    ReturnNode,
    UnaryOpNode,
    VariableDeclarationNode,
    VariableNode,
    WhileNode,
)
from dslc.codegen import has_llvmlite

try:
    from llvmlite import binding
except ImportError:
    binding = None


class ASTOptimizer:
    def __init__(self) -> None:
        self.remarks: list[str] = []

    def optimize(self, program: ProgramNode) -> ProgramNode:
        self.remarks = []
        return ProgramNode(
            functions=[self.optimize_function(function) for function in program.functions],
            statements=self.optimize_statements(program.statements),
            span=program.span,
        )

    def optimize_function(self, node: FunctionDefinitionNode) -> FunctionDefinitionNode:
        return FunctionDefinitionNode(
            name=node.name,
            parameters=node.parameters,
            return_type=node.return_type,
            body=self.optimize_block(node.body),
            span=node.span,
        )

    def optimize_block(self, node: BlockNode) -> BlockNode:
        return BlockNode(
            statements=self.optimize_statements(node.statements),
            span=node.span,
        )

    def optimize_statements(self, statements: list[ASTNode]) -> list[ASTNode]:
        optimized: list[ASTNode] = []
        terminated = False

        for statement in statements:
            if terminated:
                break

            rewritten = self.optimize_statement(statement)
            if rewritten is None:
                continue

            if isinstance(rewritten, BlockNode):
                optimized.extend(rewritten.statements)
            else:
                optimized.append(rewritten)

            if isinstance(rewritten, (ReturnNode, BreakNode, ContinueNode)):
                terminated = True

        return optimized

    def optimize_statement(self, statement: ASTNode) -> ASTNode | None:
        if isinstance(statement, VariableDeclarationNode):
            return VariableDeclarationNode(
                name=statement.name,
                annotation=statement.annotation,
                value=self.optimize_expression(statement.value),
                span=statement.span,
            )

        if isinstance(statement, ExpressionStatementNode):
            expression = self.optimize_expression(statement.expression)
            if self.is_pure_expression(expression):
                self.remarks.append(
                    "Removed pure top-level expression with no observable effect"
                )
                return None
            return ExpressionStatementNode(expression=expression, span=statement.span)

        if isinstance(statement, IfNode):
            condition = self.optimize_expression(statement.condition)
            then_branch = self.optimize_block(statement.then_branch)
            else_branch = (
                None
                if statement.else_branch is None
                else self.optimize_block(statement.else_branch)
            )
            if isinstance(condition, BoolNode):
                self.remarks.append(
                    "Folded constant if-condition and removed dead branch"
                )
                return then_branch if condition.value else else_branch or BlockNode([], statement.span)
            return IfNode(
                condition=condition,
                then_branch=then_branch,
                else_branch=else_branch,
                span=statement.span,
            )

        if isinstance(statement, WhileNode):
            condition = self.optimize_expression(statement.condition)
            body = self.optimize_block(statement.body)
            if isinstance(condition, BoolNode) and not condition.value:
                self.remarks.append("Removed while-loop with constant false condition")
                return None
            return WhileNode(condition=condition, body=body, span=statement.span)

        if isinstance(statement, BlockNode):
            return self.optimize_block(statement)

        if hasattr(statement, "value"):
            return replace(statement, value=self.optimize_expression(statement.value))
        if hasattr(statement, "expression") and statement.expression is not None:
            return replace(statement, expression=self.optimize_expression(statement.expression))
        return statement

    def optimize_expression(self, expression: ASTNode) -> ASTNode:
        if isinstance(expression, UnaryOpNode):
            operand = self.optimize_expression(expression.operand)
            if isinstance(operand, NumberNode) and expression.operator == "-":
                self.remarks.append("Folded constant unary integer negation")
                return NumberNode(value=-operand.value, span=expression.span)
            if isinstance(operand, BoolNode) and expression.operator == "!":
                self.remarks.append("Folded constant unary boolean negation")
                return BoolNode(value=not operand.value, span=expression.span)
            return UnaryOpNode(operator=expression.operator, operand=operand, span=expression.span)

        if isinstance(expression, BinaryOpNode):
            left = self.optimize_expression(expression.left)
            right = self.optimize_expression(expression.right)
            folded = self.fold_binary(left, expression.operator, right, expression.span)
            if folded is not None:
                self.remarks.append(
                    f"Folded constant binary expression {expression.operator!r}"
                )
                return folded
            return BinaryOpNode(left=left, operator=expression.operator, right=right, span=expression.span)

        if hasattr(expression, "arguments"):
            return replace(
                expression,
                arguments=[self.optimize_expression(argument) for argument in expression.arguments],
            )

        return expression

    def fold_binary(
        self, left: ASTNode, operator: str, right: ASTNode, span
    ) -> ASTNode | None:
        if isinstance(left, NumberNode) and isinstance(right, NumberNode):
            if operator == "+":
                return NumberNode(left.value + right.value, span)
            if operator == "-":
                return NumberNode(left.value - right.value, span)
            if operator == "*":
                return NumberNode(left.value * right.value, span)
            if operator == "/" and right.value != 0:
                return NumberNode(left.value // right.value, span)
            if operator == "==":
                return BoolNode(left.value == right.value, span)
            if operator == "!=":
                return BoolNode(left.value != right.value, span)
            if operator == "<":
                return BoolNode(left.value < right.value, span)
            if operator == "<=":
                return BoolNode(left.value <= right.value, span)
            if operator == ">":
                return BoolNode(left.value > right.value, span)
            if operator == ">=":
                return BoolNode(left.value >= right.value, span)

        if isinstance(left, BoolNode) and isinstance(right, BoolNode):
            if operator == "&&":
                return BoolNode(left.value and right.value, span)
            if operator == "||":
                return BoolNode(left.value or right.value, span)
            if operator == "==":
                return BoolNode(left.value == right.value, span)
            if operator == "!=":
                return BoolNode(left.value != right.value, span)

        return None

    def is_pure_expression(self, expression: ASTNode) -> bool:
        return not hasattr(expression, "arguments")


def optimize_ir(ir_text: str, *, speed_level: int = 2) -> str:
    return optimize_ir_with_report(ir_text, speed_level=speed_level)[0]


def optimize_ir_with_report(
    ir_text: str,
    *,
    speed_level: int = 2,
) -> tuple[str, list[str]]:
    if not has_llvmlite() or binding is None:
        return ir_text, []

    binding.initialize_native_target()
    binding.initialize_native_asmprinter()
    llvm_module = binding.parse_assembly(ir_text)
    llvm_module.verify()

    target = binding.Target.from_default_triple()
    target_machine = target.create_target_machine()
    tuning = binding.create_pipeline_tuning_options(speed_level=speed_level, size_level=0)
    pass_builder = binding.create_pass_builder(target_machine, tuning)
    pass_manager = binding.create_new_module_pass_manager()
    report = [
        "LLVM pass: instruction combining",
        "LLVM pass: always inliner",
        "LLVM pass: partial inliner",
        "LLVM pass: new GVN",
        "LLVM pass: aggressive dead code elimination",
        "LLVM pass: dead code elimination",
        "LLVM pass: CFG simplification",
        "LLVM pass: constant merge",
    ]
    pass_manager.add_instruction_combine_pass()
    pass_manager.add_always_inliner_pass()
    pass_manager.add_partial_inliner_pass()
    pass_manager.add_new_gvn_pass()
    pass_manager.add_aggressive_dce_pass()
    pass_manager.add_dead_code_elimination_pass()
    pass_manager.add_simplify_cfg_pass()
    pass_manager.add_constant_merge_pass()
    pass_manager.run(llvm_module, pass_builder)
    return str(llvm_module), report


def select_inlineable_functions(program: ProgramNode) -> set[str]:
    return {
        function.name
        for function in program.functions
        if is_inlineable_function(function)
    }


def is_inlineable_function(function: FunctionDefinitionNode) -> bool:
    statements = function.body.statements
    if len(statements) != 1:
        return False
    statement = statements[0]
    if not isinstance(statement, ReturnNode) or statement.expression is None:
        return False
    return is_inlineable_expression(statement.expression)


def is_inlineable_expression(expression: ASTNode) -> bool:
    if isinstance(expression, (NumberNode, BoolNode, VariableNode)):
        return True
    if isinstance(expression, UnaryOpNode):
        return is_inlineable_expression(expression.operand)
    if isinstance(expression, BinaryOpNode):
        return is_inlineable_expression(expression.left) and is_inlineable_expression(
            expression.right
        )
    return False
