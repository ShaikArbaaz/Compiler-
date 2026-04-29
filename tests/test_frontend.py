from __future__ import annotations

import unittest

from dslc.codegen import has_llvmlite
from dslc.errors import CompilerError, ParserError, SemanticError
from dslc.lexer import Lexer
from dslc.parser import Parser
from dslc.pipeline import compile_source
from dslc.semantic import SemanticAnalyzer


SOURCE = """
fn add(a: int, b: int): int {
  return a + b;
}

fn show(value: int): void {
  print(value);
  return;
}

let x: int = add(4, 5);
show(x);
print(true);
"""

CONTROL_FLOW_SOURCE = """
fn is_even(n: int): bool {
  return (n / 2) * 2 == n;
}

let i: int = 0;
while (i < 5) {
  i = i + 1;
  if (i == 2) {
    continue;
  }
  if (i == 4) {
    break;
  }
  print(i);
}
print(is_even(4));
"""


def parse_source(source: str):
    tokens = Lexer(source, source_name="<test>").tokenize()
    return Parser(tokens, source_text=source, source_name="<test>").parse()


class FrontendTests(unittest.TestCase):
    def test_lexer_recognizes_functions_types_and_booleans(self) -> None:
        tokens = Lexer(
            "fn show(a: int): void { return; } let flag: bool = true;",
            source_name="<test>",
        ).tokenize()
        token_types = [token.type.value for token in tokens]

        self.assertIn("FN", token_types)
        self.assertIn("TYPE_INT", token_types)
        self.assertIn("TYPE_BOOL", token_types)
        self.assertIn("TYPE_VOID", token_types)
        self.assertIn("TRUE", token_types)
        self.assertIn("RETURN", token_types)

    def test_parser_builds_function_call_and_typed_decl_ast(self) -> None:
        program = parse_source(SOURCE)
        tree = program.to_dict()

        self.assertEqual(len(program.functions), 2)
        self.assertEqual(program.functions[0].name, "add")
        self.assertEqual(program.functions[1].return_type, "void")
        self.assertEqual(tree["statements"][0]["type"], "VariableDeclarationNode")
        self.assertEqual(tree["statements"][0]["annotation"], "int")
        self.assertEqual(tree["statements"][0]["value"]["type"], "CallNode")
        self.assertEqual(tree["statements"][1]["type"], "ExpressionStatementNode")

    def test_parser_reports_multiple_errors_with_keyword_hint(self) -> None:
        bad_source = """
        fn add(a: int): int {
          return a + ;
        }
        let x = 10
        pritn(x);
        """

        with self.assertRaises(ParserError) as ctx:
            parse_source(bad_source)

        rendered = ctx.exception.render(use_color=False)
        self.assertIn("Unexpected token in expression", rendered)
        self.assertIn("Expected ';' but found 'pritn'", rendered)

    def test_parser_supports_void_return_without_expression(self) -> None:
        program = parse_source(
            """
            fn noop(): void {
              return;
            }
            """
        )

        self.assertIsNone(program.functions[0].body.statements[0].expression)

    def test_semantic_rejects_type_mismatch_and_unknown_function_with_suggestion(
        self,
    ) -> None:
        bad_source = """
        fn add(a: int, b: int): int {
          return a + b;
        }
        let x: bool = add(true, 1);
        pritn(x);
        """

        tokens = Lexer(bad_source, source_name="<test>").tokenize()
        program = Parser(tokens, source_text=bad_source, source_name="<test>").parse()

        with self.assertRaises(SemanticError) as ctx:
            SemanticAnalyzer(source_text=bad_source, source_name="<test>").analyze(program)

        rendered = ctx.exception.render(use_color=False)
        self.assertIn("Expected argument of type 'int' but found 'bool'", rendered)
        self.assertIn("Did you mean 'print'?", rendered)

    def test_semantic_rejects_break_outside_loop(self) -> None:
        bad_source = """
        break;
        """
        program = parse_source(bad_source)

        with self.assertRaises(SemanticError) as ctx:
            SemanticAnalyzer(source_text=bad_source, source_name="<test>").analyze(program)

        self.assertIn("break is only valid inside a loop", ctx.exception.render(use_color=False))

    def test_semantic_rejects_void_variable_and_parameter_types(self) -> None:
        bad_source = """
        fn bad(value: void): void {
          return;
        }
        let x = bad();
        let y: void = 0;
        """
        tokens = Lexer(bad_source, source_name="<test>").tokenize()
        program = Parser(tokens, source_text=bad_source, source_name="<test>").parse()

        with self.assertRaises(SemanticError) as ctx:
            SemanticAnalyzer(source_text=bad_source, source_name="<test>").analyze(program)

        rendered = ctx.exception.render(use_color=False)
        self.assertIn("cannot have type 'void'", rendered)

    def test_semantic_rejects_return_value_from_void_function(self) -> None:
        bad_source = """
        fn noop(): void {
          return 1;
        }
        """
        program = parse_source(bad_source)

        with self.assertRaises(SemanticError) as ctx:
            SemanticAnalyzer(source_text=bad_source, source_name="<test>").analyze(program)

        self.assertIn("has return type 'void' and cannot return a value", ctx.exception.render(use_color=False))

    def test_pipeline_check_only_supports_functions_and_control_flow(self) -> None:
        artifact = compile_source(
            CONTROL_FLOW_SOURCE,
            source_name="<test>",
            generate_ir=False,
            optimize=True,
        )

        self.assertEqual(len(artifact.ast.functions), 1)
        self.assertIsNotNone(artifact.optimized_ast)

    @unittest.skipUnless(has_llvmlite(), "llvmlite is not available")
    def test_pipeline_emits_ir_for_functions_and_bool_values(self) -> None:
        artifact = compile_source(
            SOURCE,
            source_name="<test>",
            generate_ir=True,
            optimize=False,
        )

        self.assertIsNotNone(artifact.ir_text)
        self.assertTrue(
            "define i32 @add" in (artifact.ir_text or "")
            or 'define i32 @"add"' in (artifact.ir_text or "")
        )
        self.assertTrue(
            "call i32 @add" in (artifact.ir_text or "")
            or 'call i32 @"add"' in (artifact.ir_text or "")
        )
        self.assertTrue(
            "define void @show" in (artifact.ir_text or "")
            or 'define void @"show"' in (artifact.ir_text or "")
        )
        self.assertTrue(
            "call void @print_bool" in (artifact.ir_text or "")
            or 'call void @"print_bool"' in (artifact.ir_text or "")
        )

    @unittest.skipUnless(has_llvmlite(), "llvmlite is not available")
    def test_optimizer_folds_constants_and_eliminates_dead_branches(self) -> None:
        source = """
        let flag: bool = true && false;
        if (false) {
          print(999);
        } else {
          print(1 + 2);
        }
        """

        artifact = compile_source(
            source,
            source_name="<test>",
            generate_ir=True,
            optimize=True,
        )

        self.assertIsNotNone(artifact.optimized_ast)
        self.assertIn("call void @print_i32(i32 3)", artifact.ir_text or "")
        self.assertNotIn("999", artifact.ir_text or "")

    @unittest.skipUnless(has_llvmlite(), "llvmlite is not available")
    def test_control_flow_ir_contains_loops_and_bool_returns(self) -> None:
        artifact = compile_source(
            CONTROL_FLOW_SOURCE,
            source_name="<test>",
            generate_ir=True,
            optimize=True,
        )

        self.assertIn("define i1 @is_even", artifact.ir_text or "")
        self.assertIn("br i1", artifact.ir_text or "")
        self.assertIn("while_cond", artifact.ir_text or "")

    def test_diagnostic_render_contains_source_snippet_and_caret(self) -> None:
        bad_source = "let x: bool = 10;"
        program = parse_source(bad_source)

        with self.assertRaises(CompilerError) as ctx:
            SemanticAnalyzer(source_text=bad_source, source_name="<test>").analyze(program)

        rendered = ctx.exception.render(use_color=False)
        self.assertIn("let x: bool = 10;", rendered)
        self.assertIn("^", rendered)
        self.assertIn("<test>:1:1", rendered)


if __name__ == "__main__":
    unittest.main()
