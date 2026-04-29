from __future__ import annotations

from dataclasses import dataclass, field

from dslc.errors import SourceSpan


class ASTNode:
    span: SourceSpan

    def emit(self, codegen: object):
        raise NotImplementedError

    def to_dict(self) -> dict[str, object]:
        raise NotImplementedError

    def span_dict(self) -> dict[str, int]:
        return self.span.to_dict()


@dataclass
class ParameterNode(ASTNode):
    name: str
    type_name: str
    span: SourceSpan

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "ParameterNode",
            "name": self.name,
            "type_name": self.type_name,
            "span": self.span_dict(),
        }


@dataclass
class ProgramNode(ASTNode):
    functions: list["FunctionDefinitionNode"] = field(default_factory=list)
    statements: list[ASTNode] = field(default_factory=list)
    span: SourceSpan = field(default_factory=lambda: SourceSpan(1, 1, 1))

    def emit(self, codegen: object):
        return codegen.emit_program(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "ProgramNode",
            "functions": [function.to_dict() for function in self.functions],
            "statements": [statement.to_dict() for statement in self.statements],
            "span": self.span_dict(),
        }


@dataclass
class BlockNode(ASTNode):
    statements: list[ASTNode] = field(default_factory=list)
    span: SourceSpan = field(default_factory=lambda: SourceSpan(1, 1, 1))

    def emit(self, codegen: object):
        return codegen.emit_block(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "BlockNode",
            "statements": [statement.to_dict() for statement in self.statements],
            "span": self.span_dict(),
        }


@dataclass
class FunctionDefinitionNode(ASTNode):
    name: str
    parameters: list[ParameterNode]
    return_type: str
    body: BlockNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_function_definition(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "FunctionDefinitionNode",
            "name": self.name,
            "parameters": [parameter.to_dict() for parameter in self.parameters],
            "return_type": self.return_type,
            "body": self.body.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class NumberNode(ASTNode):
    value: int
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_number(self)

    def to_dict(self) -> dict[str, object]:
        return {"type": "NumberNode", "value": self.value, "span": self.span_dict()}


@dataclass
class BoolNode(ASTNode):
    value: bool
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_bool(self)

    def to_dict(self) -> dict[str, object]:
        return {"type": "BoolNode", "value": self.value, "span": self.span_dict()}


@dataclass
class VariableNode(ASTNode):
    name: str
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_variable(self)

    def to_dict(self) -> dict[str, object]:
        return {"type": "VariableNode", "name": self.name, "span": self.span_dict()}


@dataclass
class CallNode(ASTNode):
    name: str
    arguments: list[ASTNode]
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_call(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "CallNode",
            "name": self.name,
            "arguments": [argument.to_dict() for argument in self.arguments],
            "span": self.span_dict(),
        }


@dataclass
class UnaryOpNode(ASTNode):
    operator: str
    operand: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_unary(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "UnaryOpNode",
            "operator": self.operator,
            "operand": self.operand.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class BinaryOpNode(ASTNode):
    left: ASTNode
    operator: str
    right: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_binary(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "BinaryOpNode",
            "operator": self.operator,
            "left": self.left.to_dict(),
            "right": self.right.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class VariableDeclarationNode(ASTNode):
    name: str
    annotation: str | None
    value: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_variable_declaration(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "VariableDeclarationNode",
            "name": self.name,
            "annotation": self.annotation,
            "value": self.value.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class AssignmentNode(ASTNode):
    name: str
    value: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_assignment(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "AssignmentNode",
            "name": self.name,
            "value": self.value.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class PrintNode(ASTNode):
    expression: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_print(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "PrintNode",
            "expression": self.expression.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class ExpressionStatementNode(ASTNode):
    expression: ASTNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_expression_statement(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "ExpressionStatementNode",
            "expression": self.expression.to_dict(),
            "span": self.span_dict(),
        }


@dataclass
class ReturnNode(ASTNode):
    expression: ASTNode | None
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_return(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "ReturnNode",
            "expression": (
                None if self.expression is None else self.expression.to_dict()
            ),
            "span": self.span_dict(),
        }


@dataclass
class BreakNode(ASTNode):
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_break(self)

    def to_dict(self) -> dict[str, object]:
        return {"type": "BreakNode", "span": self.span_dict()}


@dataclass
class ContinueNode(ASTNode):
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_continue(self)

    def to_dict(self) -> dict[str, object]:
        return {"type": "ContinueNode", "span": self.span_dict()}


@dataclass
class IfNode(ASTNode):
    condition: ASTNode
    then_branch: BlockNode
    else_branch: BlockNode | None
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_if(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "IfNode",
            "condition": self.condition.to_dict(),
            "then_branch": self.then_branch.to_dict(),
            "else_branch": (
                None if self.else_branch is None else self.else_branch.to_dict()
            ),
            "span": self.span_dict(),
        }


@dataclass
class WhileNode(ASTNode):
    condition: ASTNode
    body: BlockNode
    span: SourceSpan

    def emit(self, codegen: object):
        return codegen.emit_while(self)

    def to_dict(self) -> dict[str, object]:
        return {
            "type": "WhileNode",
            "condition": self.condition.to_dict(),
            "body": self.body.to_dict(),
            "span": self.span_dict(),
        }
