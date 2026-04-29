from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from dslc.errors import SourceSpan


class TokenType(str, Enum):
    FN = "FN"
    LET = "LET"
    RETURN = "RETURN"
    BREAK = "BREAK"
    CONTINUE = "CONTINUE"
    PRINT = "PRINT"
    IF = "IF"
    ELSE = "ELSE"
    WHILE = "WHILE"
    TRUE = "TRUE"
    FALSE = "FALSE"
    TYPE_INT = "TYPE_INT"
    TYPE_BOOL = "TYPE_BOOL"
    TYPE_VOID = "TYPE_VOID"
    IDENTIFIER = "IDENTIFIER"
    NUMBER = "NUMBER"
    COLON = "COLON"
    COMMA = "COMMA"
    ASSIGN = "ASSIGN"
    EQ = "EQ"
    NE = "NE"
    LT = "LT"
    LTE = "LTE"
    GT = "GT"
    GTE = "GTE"
    PLUS = "PLUS"
    MINUS = "MINUS"
    STAR = "STAR"
    SLASH = "SLASH"
    AND = "AND"
    OR = "OR"
    NOT = "NOT"
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACE = "LBRACE"
    RBRACE = "RBRACE"
    SEMICOLON = "SEMICOLON"
    EOF = "EOF"


TOKEN_DISPLAY = {
    TokenType.FN: "fn",
    TokenType.LET: "let",
    TokenType.RETURN: "return",
    TokenType.BREAK: "break",
    TokenType.CONTINUE: "continue",
    TokenType.PRINT: "print",
    TokenType.IF: "if",
    TokenType.ELSE: "else",
    TokenType.WHILE: "while",
    TokenType.TRUE: "true",
    TokenType.FALSE: "false",
    TokenType.TYPE_INT: "int",
    TokenType.TYPE_BOOL: "bool",
    TokenType.TYPE_VOID: "void",
    TokenType.COLON: ":",
    TokenType.COMMA: ",",
    TokenType.ASSIGN: "=",
    TokenType.EQ: "==",
    TokenType.NE: "!=",
    TokenType.LT: "<",
    TokenType.LTE: "<=",
    TokenType.GT: ">",
    TokenType.GTE: ">=",
    TokenType.PLUS: "+",
    TokenType.MINUS: "-",
    TokenType.STAR: "*",
    TokenType.SLASH: "/",
    TokenType.AND: "&&",
    TokenType.OR: "||",
    TokenType.NOT: "!",
    TokenType.LPAREN: "(",
    TokenType.RPAREN: ")",
    TokenType.LBRACE: "{",
    TokenType.RBRACE: "}",
    TokenType.SEMICOLON: ";",
}


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: object
    lexeme: str
    line: int
    column: int
    length: int

    @property
    def span(self) -> SourceSpan:
        return SourceSpan(
            line=self.line,
            column=self.column,
            end_column=self.column + max(1, self.length) - 1,
        )

    def __str__(self) -> str:
        return f"{self.type.value}({self.lexeme!r}) at {self.line}:{self.column}"
