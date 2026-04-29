from __future__ import annotations

import re
from typing import Iterable

from dslc.errors import DiagnosticBag, LexerError
from dslc.tokens import Token, TokenType


TOKEN_SPECIFICATION: tuple[tuple[str, str], ...] = (
    ("COMMENT", r"//[^\r\n]*"),
    ("NUMBER", r"\d+"),
    ("IDENTIFIER", r"[A-Za-z_][A-Za-z0-9_]*"),
    ("AND", r"&&"),
    ("OR", r"\|\|"),
    ("EQ", r"=="),
    ("NE", r"!="),
    ("LTE", r"<="),
    ("GTE", r">="),
    ("ASSIGN", r"="),
    ("LT", r"<"),
    ("GT", r">"),
    ("NOT", r"!"),
    ("PLUS", r"\+"),
    ("MINUS", r"-"),
    ("STAR", r"\*"),
    ("SLASH", r"/"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("LBRACE", r"\{"),
    ("RBRACE", r"\}"),
    ("COLON", r":"),
    ("COMMA", r","),
    ("SEMICOLON", r";"),
    ("NEWLINE", r"\r?\n"),
    ("SKIP", r"[ \t]+"),
    ("MISMATCH", r"."),
)

MASTER_PATTERN = re.compile(
    "|".join(f"(?P<{name}>{pattern})" for name, pattern in TOKEN_SPECIFICATION)
)

KEYWORDS = {
    "fn": TokenType.FN,
    "let": TokenType.LET,
    "return": TokenType.RETURN,
    "break": TokenType.BREAK,
    "continue": TokenType.CONTINUE,
    "print": TokenType.PRINT,
    "if": TokenType.IF,
    "else": TokenType.ELSE,
    "while": TokenType.WHILE,
    "true": TokenType.TRUE,
    "false": TokenType.FALSE,
    "int": TokenType.TYPE_INT,
    "bool": TokenType.TYPE_BOOL,
    "void": TokenType.TYPE_VOID,
}


class Lexer:
    def __init__(self, source: str, *, source_name: str = "<input>") -> None:
        self.source = source
        self.source_name = source_name
        self.diagnostics = DiagnosticBag(
            phase="lexer", source_name=source_name, source_text=source
        )

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []
        line = 1
        line_start = 0

        for match in MASTER_PATTERN.finditer(self.source):
            kind = match.lastgroup
            lexeme = match.group()
            start = match.start()
            column = start - line_start + 1

            if kind in {"SKIP", "COMMENT"}:
                continue

            if kind == "NEWLINE":
                line += 1
                line_start = match.end()
                continue

            if kind == "MISMATCH":
                hint = None
                if lexeme == "&":
                    hint = "Use '&&' for logical and."
                elif lexeme == "|":
                    hint = "Use '||' for logical or."
                self.diagnostics.add(
                    f"Unexpected character {lexeme!r}",
                    line=line,
                    column=column,
                    end_column=column,
                    hint=hint,
                )
                continue

            if kind == "IDENTIFIER":
                token_type = KEYWORDS.get(lexeme, TokenType.IDENTIFIER)
                value = self.identifier_value(token_type, lexeme)
                tokens.append(
                    Token(
                        token_type,
                        value,
                        lexeme,
                        line,
                        column,
                        len(lexeme),
                    )
                )
                continue

            if kind == "NUMBER":
                tokens.append(
                    Token(
                        TokenType.NUMBER,
                        int(lexeme),
                        lexeme,
                        line,
                        column,
                        len(lexeme),
                    )
                )
                continue

            token_type = TokenType[kind]
            tokens.append(
                Token(token_type, lexeme, lexeme, line, column, len(lexeme))
            )

        eof_column = max(1, len(self.source[line_start:]) + 1)
        tokens.append(Token(TokenType.EOF, None, "", line, eof_column, 1))
        self.diagnostics.raise_if_any(LexerError)
        return tokens

    def identifier_value(self, token_type: TokenType, lexeme: str):
        if token_type == TokenType.TRUE:
            return True
        if token_type == TokenType.FALSE:
            return False
        return lexeme


def tokenize(source: str, *, source_name: str = "<input>") -> Iterable[Token]:
    return Lexer(source, source_name=source_name).tokenize()
