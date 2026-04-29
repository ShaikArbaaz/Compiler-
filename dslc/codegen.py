from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
from dslc.errors import CodegenError, make_diagnostic
from dslc.type_system import BOOL_TYPE, INT_TYPE, VOID_TYPE

try:
    from llvmlite import binding, ir
except ImportError:
    binding = None
    ir = None


@dataclass
class TypedValue:
    type_name: str
    value: Any


@dataclass
class VariableBinding:
    type_name: str
    pointer: Any


@dataclass
class FunctionBinding:
    name: str
    parameter_types: tuple[str, ...]
    return_type: str
    function: Any


def has_llvmlite() -> bool:
    return binding is not None and ir is not None


class LLVMCodeGenerator:
    def __init__(
        self,
        *,
        module_name: str = "dsl_module",
        source_text: str,
        source_name: str = "<input>",
        inline_functions: set[str] | None = None,
    ) -> None:
        self.module_name = module_name
        self.source_text = source_text
        self.source_name = source_name
        self.inline_functions = set(inline_functions or set())
        self.module: Any = None
        self.builder: Any = None
        self.current_function: Any = None
        self.current_return_type: str | None = None
        self.current_function_name: str | None = None
        self.print_function: Any = None
        self.print_bool_function: Any = None
        self.variable_scopes: list[dict[str, VariableBinding]] = []
        self.function_bindings: dict[str, FunctionBinding] = {}
        self.loop_stack: list[tuple[Any, Any]] = []
        self.block_index = 0

    def build(self, program: ProgramNode) -> str:
        if not has_llvmlite():
            self.raise_error(
                program.span,
                "llvmlite is required for LLVM IR generation. Use the Conda Python environment for full compilation.",
            )

        binding.initialize_native_target()
        binding.initialize_native_asmprinter()

        self.module = ir.Module(name=self.module_name)
        self.module.triple = binding.get_default_triple()
        self.block_index = 0

        int_type = ir.IntType(32)
        bool_type = ir.IntType(1)
        self.print_function = ir.Function(
            self.module,
            ir.FunctionType(ir.VoidType(), [int_type]),
            name="print_i32",
        )
        self.print_bool_function = ir.Function(
            self.module,
            ir.FunctionType(ir.VoidType(), [bool_type]),
            name="print_bool",
        )

        self.declare_functions(program)
        self.emit_program(program)

        ir_text = str(self.module)
        self.verify(ir_text)
        return ir_text

    def declare_functions(self, program: ProgramNode) -> None:
        for function in program.functions:
            function_type = ir.FunctionType(
                self.llvm_type(function.return_type),
                [self.llvm_type(parameter.type_name) for parameter in function.parameters],
            )
            llvm_function = ir.Function(self.module, function_type, name=function.name)
            if function.name in self.inline_functions:
                llvm_function.attributes.add("alwaysinline")
            self.function_bindings[function.name] = FunctionBinding(
                name=function.name,
                parameter_types=tuple(
                    parameter.type_name for parameter in function.parameters
                ),
                return_type=function.return_type,
                function=llvm_function,
            )

    def emit_program(self, program: ProgramNode):
        for function in program.functions:
            self.emit_function_definition(function)

        main_type = ir.FunctionType(ir.IntType(32), [])
        main_function = ir.Function(self.module, main_type, name="main")
        self.begin_function(main_function, INT_TYPE, "main")
        for statement in program.statements:
            if self.builder.block.is_terminated:
                break
            statement.emit(self)
        if not self.builder.block.is_terminated:
            self.builder.ret(ir.Constant(ir.IntType(32), 0))
        return None

    def emit_function_definition(self, node: FunctionDefinitionNode):
        binding_info = self.function_bindings[node.name]
        llvm_function = binding_info.function
        self.begin_function(llvm_function, binding_info.return_type, binding_info.name)

        for argument, parameter in zip(llvm_function.args, node.parameters):
            argument.name = parameter.name
            pointer = self.create_alloca(parameter.type_name, parameter.name)
            self.builder.store(argument, pointer)
            self.current_scope()[parameter.name] = VariableBinding(
                type_name=parameter.type_name,
                pointer=pointer,
            )

        node.body.emit(self)
        if not self.builder.block.is_terminated:
            if binding_info.return_type == VOID_TYPE:
                self.builder.ret_void()
            else:
                self.builder.ret(self.default_ir_value(binding_info.return_type))
        return None

    def begin_function(self, function: Any, return_type: str, function_name: str) -> None:
        entry_block = function.append_basic_block(name="entry")
        self.builder = ir.IRBuilder(entry_block)
        self.current_function = function
        self.current_return_type = return_type
        self.current_function_name = function_name
        self.variable_scopes = [{}]
        self.loop_stack = []

    def verify(self, ir_text: str) -> None:
        module = binding.parse_assembly(ir_text)
        module.verify()

    def emit_number(self, node: NumberNode):
        return TypedValue(INT_TYPE, ir.Constant(ir.IntType(32), node.value))

    def emit_bool(self, node: BoolNode):
        return TypedValue(BOOL_TYPE, ir.Constant(ir.IntType(1), int(node.value)))

    def emit_variable(self, node: VariableNode):
        binding_info = self.resolve_variable(node.name)
        if binding_info is None:
            self.raise_error(node.span, f"Variable {node.name!r} is not allocated")
        return TypedValue(
            binding_info.type_name,
            self.builder.load(binding_info.pointer, name=f"{node.name}_value"),
        )

    def emit_call(self, node: CallNode):
        binding_info = self.function_bindings.get(node.name)
        if binding_info is None:
            self.raise_error(node.span, f"Function {node.name!r} is not defined")
        arguments = [argument.emit(self) for argument in node.arguments]
        result = self.builder.call(
            binding_info.function,
            [argument.value for argument in arguments],
            name="" if binding_info.return_type == VOID_TYPE else f"{node.name}_call",
        )
        if binding_info.return_type == VOID_TYPE:
            return TypedValue(VOID_TYPE, None)
        return TypedValue(binding_info.return_type, result)

    def emit_unary(self, node: UnaryOpNode):
        operand = node.operand.emit(self)
        if node.operator == "-":
            return TypedValue(
                INT_TYPE,
                self.builder.neg(operand.value, name="negtmp"),
            )
        if node.operator == "!":
            return TypedValue(
                BOOL_TYPE,
                self.builder.not_(operand.value, name="nottmp"),
            )
        self.raise_error(node.span, f"Unsupported unary operator {node.operator!r}")

    def emit_binary(self, node: BinaryOpNode):
        left = node.left.emit(self)
        right = node.right.emit(self)
        operator = node.operator

        if operator == "+":
            return TypedValue(
                INT_TYPE, self.builder.add(left.value, right.value, name="addtmp")
            )
        if operator == "-":
            return TypedValue(
                INT_TYPE, self.builder.sub(left.value, right.value, name="subtmp")
            )
        if operator == "*":
            return TypedValue(
                INT_TYPE, self.builder.mul(left.value, right.value, name="multmp")
            )
        if operator == "/":
            return TypedValue(
                INT_TYPE, self.builder.sdiv(left.value, right.value, name="divtmp")
            )
        if operator in {"<", "<=", ">", ">="}:
            return TypedValue(
                BOOL_TYPE,
                self.builder.icmp_signed(operator, left.value, right.value, name="cmptmp"),
            )
        if operator in {"==", "!="}:
            return TypedValue(
                BOOL_TYPE,
                self.builder.icmp_signed(operator, left.value, right.value, name="eqtmp"),
            )
        if operator == "&&":
            return TypedValue(
                BOOL_TYPE, self.builder.and_(left.value, right.value, name="andtmp")
            )
        if operator == "||":
            return TypedValue(
                BOOL_TYPE, self.builder.or_(left.value, right.value, name="ortmp")
            )
        self.raise_error(node.span, f"Unsupported binary operator {operator!r}")

    def emit_variable_declaration(self, node: VariableDeclarationNode):
        value = node.value.emit(self)
        type_name = node.annotation or value.type_name
        if type_name == VOID_TYPE:
            self.raise_error(node.span, f"Variable {node.name!r} cannot have type 'void'")
        if node.name in self.current_scope():
            self.raise_error(node.span, f"Variable {node.name!r} is already declared")
        pointer = self.create_alloca(type_name, node.name)
        self.current_scope()[node.name] = VariableBinding(type_name=type_name, pointer=pointer)
        self.builder.store(value.value, pointer)
        return value

    def emit_assignment(self, node: AssignmentNode):
        value = node.value.emit(self)
        binding_info = self.resolve_variable(node.name)
        if binding_info is None:
            self.raise_error(node.span, f"Variable {node.name!r} must be declared first")
        self.builder.store(value.value, binding_info.pointer)
        return value

    def emit_print(self, node: PrintNode):
        value = node.expression.emit(self)
        if value.type_name == INT_TYPE:
            self.builder.call(self.print_function, [value.value])
            return None
        if value.type_name == BOOL_TYPE:
            self.builder.call(self.print_bool_function, [value.value])
            return None
        self.raise_error(
            node.span,
            f"print does not support values of type {value.type_name!r}",
        )
        return None

    def emit_expression_statement(self, node: ExpressionStatementNode):
        node.expression.emit(self)
        return None

    def emit_block(self, node: BlockNode):
        self.push_scope()
        try:
            for statement in node.statements:
                if self.builder.block.is_terminated:
                    break
                statement.emit(self)
        finally:
            self.pop_scope()
        return None

    def emit_if(self, node: IfNode):
        condition = node.condition.emit(self)
        then_block = self.current_function.append_basic_block(
            name=self.new_block_name("if_then")
        )
        merge_block = self.current_function.append_basic_block(
            name=self.new_block_name("if_end")
        )

        if node.else_branch is not None:
            else_block = self.current_function.append_basic_block(
                name=self.new_block_name("if_else")
            )
            self.builder.cbranch(condition.value, then_block, else_block)
        else:
            else_block = None
            self.builder.cbranch(condition.value, then_block, merge_block)

        self.builder.position_at_end(then_block)
        node.then_branch.emit(self)
        if not self.builder.block.is_terminated:
            self.builder.branch(merge_block)

        if else_block is not None and node.else_branch is not None:
            self.builder.position_at_end(else_block)
            node.else_branch.emit(self)
            if not self.builder.block.is_terminated:
                self.builder.branch(merge_block)

        self.builder.position_at_end(merge_block)
        return None

    def emit_while(self, node: WhileNode):
        condition_block = self.current_function.append_basic_block(
            name=self.new_block_name("while_cond")
        )
        body_block = self.current_function.append_basic_block(
            name=self.new_block_name("while_body")
        )
        end_block = self.current_function.append_basic_block(
            name=self.new_block_name("while_end")
        )

        self.builder.branch(condition_block)

        self.builder.position_at_end(condition_block)
        condition = node.condition.emit(self)
        self.builder.cbranch(condition.value, body_block, end_block)

        self.builder.position_at_end(body_block)
        self.loop_stack.append((condition_block, end_block))
        try:
            node.body.emit(self)
        finally:
            self.loop_stack.pop()
        if not self.builder.block.is_terminated:
            self.builder.branch(condition_block)

        self.builder.position_at_end(end_block)
        return None

    def emit_return(self, node: ReturnNode):
        if node.expression is None:
            self.builder.ret_void()
            return None
        value = node.expression.emit(self)
        self.builder.ret(value.value)
        return None

    def emit_break(self, node: BreakNode):
        if not self.loop_stack:
            self.raise_error(node.span, "break is only valid inside a loop")
        _, break_target = self.loop_stack[-1]
        self.builder.branch(break_target)
        return None

    def emit_continue(self, node: ContinueNode):
        if not self.loop_stack:
            self.raise_error(node.span, "continue is only valid inside a loop")
        continue_target, _ = self.loop_stack[-1]
        self.builder.branch(continue_target)
        return None

    def push_scope(self) -> None:
        self.variable_scopes.append({})

    def pop_scope(self) -> None:
        self.variable_scopes.pop()

    def current_scope(self) -> dict[str, VariableBinding]:
        return self.variable_scopes[-1]

    def resolve_variable(self, name: str) -> VariableBinding | None:
        for scope in reversed(self.variable_scopes):
            binding_info = scope.get(name)
            if binding_info is not None:
                return binding_info
        return None

    def create_alloca(self, type_name: str, name: str):
        with self.builder.goto_entry_block():
            return self.builder.alloca(self.llvm_type(type_name), name=name)

    def llvm_type(self, type_name: str):
        if type_name == INT_TYPE:
            return ir.IntType(32)
        if type_name == BOOL_TYPE:
            return ir.IntType(1)
        if type_name == VOID_TYPE:
            return ir.VoidType()
        self.raise_error(None, f"Unsupported LLVM type {type_name!r}")

    def default_ir_value(self, type_name: str):
        if type_name == INT_TYPE:
            return ir.Constant(ir.IntType(32), 0)
        if type_name == BOOL_TYPE:
            return ir.Constant(ir.IntType(1), 0)
        self.raise_error(
            None,
            f"Unsupported default value type {type_name!r}",
        )

    def new_block_name(self, prefix: str) -> str:
        self.block_index += 1
        return f"{prefix}{self.block_index}"

    def raise_error(self, span, message: str):
        if span is None:
            diagnostic = make_diagnostic(
                phase="codegen",
                message=message,
                source_name=self.source_name,
                source_text=self.source_text,
                line=1,
                column=1,
            )
        else:
            diagnostic = make_diagnostic(
                phase="codegen",
                message=message,
                source_name=self.source_name,
                source_text=self.source_text,
                line=span.line,
                column=span.column,
                end_column=span.end_column,
            )
        raise CodegenError([diagnostic])


def create_codegen(
    *,
    module_name: str = "dsl_module",
    source_text: str,
    source_name: str = "<input>",
    inline_functions: set[str] | None = None,
):
    return LLVMCodeGenerator(
        module_name=module_name,
        source_text=source_text,
        source_name=source_name,
        inline_functions=inline_functions,
    )
