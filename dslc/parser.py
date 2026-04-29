from __future__ import annotations

from dataclasses import dataclass
from difflib import get_close_matches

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
    ParameterNode,
    PrintNode,
    ProgramNode,
    ReturnNode,
    UnaryOpNode,
    VariableDeclarationNode,
    VariableNode,
    WhileNode,
)
from dslc.errors import DiagnosticBag, ParserError, SourceSpan
from dslc.tokens import TOKEN_DISPLAY, Token, TokenType


STATEMENT_KEYWORDS = [
    "let",
    "print",
    "if",
    "while",
    "return",
    "break",
    "continue",
    "fn",
]
TYPE_KEYWORDS = ["int", "bool", "void"]


class _ParseAbort(Exception):
    pass


class Parser:
    def __init__(
        self,
        tokens: list[Token],
        *,
        source_text: str,
        source_name: str = "<input>",
    ) -> None:
        self.tokens = tokens
        self.position = 0
        self.source_text = source_text
        self.source_name = source_name
        self.diagnostics = DiagnosticBag(
            phase="parser", source_name=source_name, source_text=source_text
        )

    def parse(self) -> ProgramNode:
        functions: list[FunctionDefinitionNode] = []
        statements = []
        start_token = self.current()

        while self.current().type != TokenType.EOF:
            try:
                if self.current().type == TokenType.FN:
                    functions.append(self.parse_function_definition())
                else:
                    statements.append(self.parse_statement())
            except _ParseAbort:
                self.synchronize_top_level()

        self.diagnostics.raise_if_any(ParserError)
        return ProgramNode(
            functions=functions,
            statements=statements,
            span=self.span_from(start_token, self.current()),
        )

    def parse_function_definition(self) -> FunctionDefinitionNode:
        fn_token = self.expect(TokenType.FN)
        name_token = self.expect(TokenType.IDENTIFIER)
        self.expect(TokenType.LPAREN)

        parameters: list[ParameterNode] = []
        if self.current().type != TokenType.RPAREN:
            while True:
                param_name = self.expect(TokenType.IDENTIFIER)
                self.expect(TokenType.COLON)
                param_type = self.parse_type_name()
                parameters.append(
                    ParameterNode(
                        name=str(param_name.value),
                        type_name=param_type,
                        span=self.span_from(param_name),
                    )
                )
                if self.current().type != TokenType.COMMA:
                    break
                self.advance()

        self.expect(TokenType.RPAREN)
        self.expect(TokenType.COLON)
        return_type = self.parse_type_name()
        body = self.parse_block()

        return FunctionDefinitionNode(
            name=str(name_token.value),
            parameters=parameters,
            return_type=return_type,
            body=body,
            span=self.span_from(fn_token, self.last_consumed()),
        )

    def parse_statement(self):
        current = self.current()

        if current.type == TokenType.LET:
            return self.parse_variable_declaration()

        if current.type == TokenType.PRINT:
            return self.parse_print()

        if current.type == TokenType.IF:
            return self.parse_if()

        if current.type == TokenType.WHILE:
            return self.parse_while()

        if current.type == TokenType.RETURN:
            return self.parse_return()

        if current.type == TokenType.BREAK:
            token = self.expect(TokenType.BREAK)
            self.expect(TokenType.SEMICOLON)
            return BreakNode(span=self.span_from(token, self.last_consumed()))

        if current.type == TokenType.CONTINUE:
            token = self.expect(TokenType.CONTINUE)
            self.expect(TokenType.SEMICOLON)
            return ContinueNode(span=self.span_from(token, self.last_consumed()))

        if current.type == TokenType.LBRACE:
            return self.parse_block()

        if current.type == TokenType.IDENTIFIER and self.peek().type == TokenType.ASSIGN:
            return self.parse_assignment()

        if current.type in {
            TokenType.IDENTIFIER,
            TokenType.NUMBER,
            TokenType.TRUE,
            TokenType.FALSE,
            TokenType.LPAREN,
            TokenType.MINUS,
            TokenType.NOT,
        }:
            return self.parse_expression_statement()

        hint = None
        if current.type == TokenType.IDENTIFIER and current.lexeme:
            suggestion = self.suggest(current.lexeme, STATEMENT_KEYWORDS)
            if suggestion is not None:
                hint = f"Did you mean '{suggestion}'?"
        self.report_current("Unexpected token at the start of a statement", hint=hint)
        raise _ParseAbort

    def parse_variable_declaration(self) -> VariableDeclarationNode:
        let_token = self.expect(TokenType.LET)
        name_token = self.expect(TokenType.IDENTIFIER)
        annotation = None
        if self.current().type == TokenType.COLON:
            self.advance()
            annotation = self.parse_type_name()
        self.expect(TokenType.ASSIGN)
        value = self.parse_expression()
        self.expect(TokenType.SEMICOLON)
        return VariableDeclarationNode(
            name=str(name_token.value),
            annotation=annotation,
            value=value,
            span=self.span_from(let_token, self.last_consumed()),
        )

    def parse_assignment(self) -> AssignmentNode:
        name_token = self.expect(TokenType.IDENTIFIER)
        self.expect(TokenType.ASSIGN)
        value = self.parse_expression()
        self.expect(TokenType.SEMICOLON)
        return AssignmentNode(
            name=str(name_token.value),
            value=value,
            span=self.span_from(name_token, self.last_consumed()),
        )

    def parse_print(self) -> PrintNode:
        print_token = self.expect(TokenType.PRINT)
        self.expect(TokenType.LPAREN)
        expression = self.parse_expression()
        self.expect(TokenType.RPAREN)
        self.expect(TokenType.SEMICOLON)
        return PrintNode(
            expression=expression,
            span=self.span_from(print_token, self.last_consumed()),
        )

    def parse_return(self) -> ReturnNode:
        token = self.expect(TokenType.RETURN)
        expression = None
        if self.current().type != TokenType.SEMICOLON:
            expression = self.parse_expression()
        self.expect(TokenType.SEMICOLON)
        return ReturnNode(
            expression=expression,
            span=self.span_from(token, self.last_consumed()),
        )

    def parse_expression_statement(self) -> ExpressionStatementNode:
        expression = self.parse_expression()
        end_token = self.expect(TokenType.SEMICOLON)
        return ExpressionStatementNode(
            expression=expression,
            span=self.span_from_token_span(expression.span, end_token.span),
        )

    def parse_if(self) -> IfNode:
        if_token = self.expect(TokenType.IF)
        self.expect(TokenType.LPAREN)
        condition = self.parse_expression()
        self.expect(TokenType.RPAREN)
        then_branch = self.parse_block()

        else_branch = None
        if self.current().type == TokenType.ELSE:
            self.advance()
            else_branch = self.parse_block()

        return IfNode(
            condition=condition,
            then_branch=then_branch,
            else_branch=else_branch,
            span=self.span_from(if_token, self.last_consumed()),
        )

    def parse_while(self) -> WhileNode:
        while_token = self.expect(TokenType.WHILE)
        self.expect(TokenType.LPAREN)
        condition = self.parse_expression()
        self.expect(TokenType.RPAREN)
        body = self.parse_block()
        return WhileNode(
            condition=condition,
            body=body,
            span=self.span_from(while_token, self.last_consumed()),
        )

    def parse_block(self) -> BlockNode:
        lbrace = self.expect(TokenType.LBRACE)
        statements = []
        while self.current().type not in {TokenType.RBRACE, TokenType.EOF}:
            try:
                statements.append(self.parse_statement())
            except _ParseAbort:
                self.synchronize_block()
        end_token = self.expect(TokenType.RBRACE)
        return BlockNode(
            statements=statements,
            span=self.span_from(lbrace, end_token),
        )

    def parse_type_name(self) -> str:
        current = self.current()
        if current.type == TokenType.TYPE_INT:
            self.advance()
            return "int"
        if current.type == TokenType.TYPE_BOOL:
            self.advance()
            return "bool"
        if current.type == TokenType.TYPE_VOID:
            self.advance()
            return "void"

        hint = None
        if current.type == TokenType.IDENTIFIER and current.lexeme:
            suggestion = self.suggest(current.lexeme, TYPE_KEYWORDS)
            if suggestion is not None:
                hint = f"Did you mean '{suggestion}'?"
        self.report_current("Expected a type name", hint=hint)
        raise _ParseAbort

    def parse_expression(self):
        return self.parse_logical_or()

    def parse_logical_or(self):
        node = self.parse_logical_and()
        while self.current().type == TokenType.OR:
            operator = self.advance()
            right = self.parse_logical_and()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_logical_and(self):
        node = self.parse_equality()
        while self.current().type == TokenType.AND:
            operator = self.advance()
            right = self.parse_equality()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_equality(self):
        node = self.parse_comparison()
        while self.current().type in {TokenType.EQ, TokenType.NE}:
            operator = self.advance()
            right = self.parse_comparison()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_comparison(self):
        node = self.parse_additive()
        while self.current().type in {
            TokenType.LT,
            TokenType.LTE,
            TokenType.GT,
            TokenType.GTE,
        }:
            operator = self.advance()
            right = self.parse_additive()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_additive(self):
        node = self.parse_term()
        while self.current().type in {TokenType.PLUS, TokenType.MINUS}:
            operator = self.advance()
            right = self.parse_term()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_term(self):
        node = self.parse_unary()
        while self.current().type in {TokenType.STAR, TokenType.SLASH}:
            operator = self.advance()
            right = self.parse_unary()
            node = BinaryOpNode(
                left=node,
                operator=operator.lexeme,
                right=right,
                span=self.span_from_token_span(node.span, right.span),
            )
        return node

    def parse_unary(self):
        current = self.current()
        if current.type in {TokenType.MINUS, TokenType.NOT}:
            operator = self.advance()
            operand = self.parse_unary()
            return UnaryOpNode(
                operator=operator.lexeme,
                operand=operand,
                span=self.span_from(operator, self.last_consumed()),
            )
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        while self.current().type == TokenType.LPAREN:
            if not isinstance(node, VariableNode):
                self.report_current("Only named functions can be called")
                raise _ParseAbort

            call_start = node.span
            self.advance()
            arguments = []
            if self.current().type != TokenType.RPAREN:
                while True:
                    arguments.append(self.parse_expression())
                    if self.current().type != TokenType.COMMA:
                        break
                    self.advance()
            end_token = self.expect(TokenType.RPAREN)
            node = CallNode(
                name=node.name,
                arguments=arguments,
                span=self.span_from_token_span(call_start, end_token.span),
            )
        return node

    def parse_primary(self):
        current = self.current()

        if current.type == TokenType.NUMBER:
            token = self.advance()
            return NumberNode(value=int(token.value), span=token.span)

        if current.type in {TokenType.TRUE, TokenType.FALSE}:
            token = self.advance()
            return BoolNode(value=bool(token.value), span=token.span)

        if current.type == TokenType.IDENTIFIER:
            token = self.advance()
            return VariableNode(name=str(token.value), span=token.span)

        if current.type == TokenType.LPAREN:
            self.advance()
            node = self.parse_expression()
            self.expect(TokenType.RPAREN)
            return node

        self.report_current("Unexpected token in expression")
        raise _ParseAbort

    def current(self) -> Token:
        return self.tokens[self.position]

    def peek(self, offset: int = 1) -> Token:
        index = self.position + offset
        if index >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[index]

    def advance(self) -> Token:
        token = self.current()
        self.position += 1
        return token

    def expect(self, expected_type: TokenType) -> Token:
        token = self.current()
        if token.type != expected_type:
            expected_text = TOKEN_DISPLAY.get(expected_type, expected_type.value.lower())
            found_text = token.lexeme or token.type.value
            hint = None
            if token.type == TokenType.IDENTIFIER:
                suggestion = self.suggest(token.lexeme, [expected_text])
                if suggestion is not None:
                    hint = f"Did you mean '{suggestion}'?"
            self.diagnostics.add(
                f"Expected '{expected_text}' but found '{found_text}'",
                line=token.line,
                column=token.column,
                end_column=token.column + max(1, token.length) - 1,
                hint=hint,
            )
            raise _ParseAbort
        self.position += 1
        return token

    def last_consumed(self) -> Token:
        index = max(0, self.position - 1)
        return self.tokens[index]

    def report_current(self, message: str, *, hint: str | None = None) -> None:
        token = self.current()
        self.diagnostics.add(
            message,
            line=token.line,
            column=token.column,
            end_column=token.column + max(1, token.length) - 1,
            hint=hint,
        )

    def synchronize_top_level(self) -> None:
        while self.current().type != TokenType.EOF:
            if self.current().type == TokenType.SEMICOLON:
                self.advance()
                return
            if self.current().type in {TokenType.FN, TokenType.LET, TokenType.RBRACE}:
                return
            self.advance()

    def synchronize_block(self) -> None:
        while self.current().type not in {
            TokenType.EOF,
            TokenType.RBRACE,
            TokenType.SEMICOLON,
        }:
            self.advance()
        if self.current().type == TokenType.SEMICOLON:
            self.advance()

    def suggest(self, word: str, options: list[str]) -> str | None:
        matches = get_close_matches(word, options, n=1, cutoff=0.6)
        return matches[0] if matches else None

    def span_from(self, start: Token, end: Token | None = None) -> SourceSpan:
        end_token = end or start
        return SourceSpan(
            line=start.line,
            column=start.column,
            end_column=end_token.column + max(1, end_token.length) - 1,
        )

    def span_from_token_span(
        self, start_span: SourceSpan, end_span: SourceSpan
    ) -> SourceSpan:
        return SourceSpan(
            line=start_span.line,
            column=start_span.column,
            end_column=end_span.end_column,
        )
