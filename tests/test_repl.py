from __future__ import annotations

import io
import unittest
from unittest.mock import patch

from dslc.ast_nodes import VariableDeclarationNode
from dslc.jit import JITExecutionResult
from dslc.pipeline import CompilationArtifact
from dslc.repl import DSLRepl, HELP_TEXT


def jit_output(*lines: str) -> JITExecutionResult:
    return JITExecutionResult(
        stdout="\n".join(lines) + ("\n" if lines else ""),
        stderr="",
        returncode=0,
        engine="orc-jit",
    )


class ReplTests(unittest.TestCase):
    def make_repl(self) -> tuple[DSLRepl, io.StringIO, io.StringIO]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        repl = DSLRepl(
            stdout=stdout,
            stderr=stderr,
        )
        return repl, stdout, stderr

    def fake_artifact(self, program) -> CompilationArtifact:
        return CompilationArtifact(
            tokens=[],
            ast=program,
            optimized_ast=program,
            ir_text="; mock ir",
            unoptimized_ir_text="; mock ir",
        )

    def test_variables_persist_between_snippets(self) -> None:
        repl, stdout, stderr = self.make_repl()
        compiled_programs = []

        def fake_compile_program(program, **kwargs):
            compiled_programs.append(program)
            return self.fake_artifact(program)

        with (
            patch("dslc.repl.compile_program", side_effect=fake_compile_program),
            patch("dslc.repl.write_ir"),
            patch(
                "dslc.repl.execute_ir",
                side_effect=[
                    jit_output(
                        "12",
                        "2147483647",
                        "0",
                        "12",
                        "1",
                        "2147483646",
                    ),
                    jit_output(
                        "17",
                        "2147483647",
                        "0",
                        "17",
                        "1",
                        "2147483646",
                    ),
                ],
            ),
        ):
            self.assertTrue(repl.execute_source("let x: int = 5 + 7;\nprint(x);"))
            self.assertTrue(repl.execute_source("x = x + 5;\nprint(x);"))

        self.assertEqual(stdout.getvalue(), "12\n17\n")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(repl.variables["x"].value, 17)
        self.assertEqual(len(compiled_programs), 2)
        self.assertIsInstance(compiled_programs[1].statements[0], VariableDeclarationNode)
        self.assertEqual(compiled_programs[1].statements[0].name, "x")

    def test_expression_result_is_auto_printed_but_declarations_and_assignments_are_not(
        self,
    ) -> None:
        repl, stdout, stderr = self.make_repl()
        compiled_programs = []

        def fake_compile_program(program, **kwargs):
            compiled_programs.append(program)
            return self.fake_artifact(program)

        with (
            patch("dslc.repl.compile_program", side_effect=fake_compile_program),
            patch("dslc.repl.write_ir"),
            patch(
                "dslc.repl.execute_ir",
                side_effect=[
                    jit_output(
                        "2147483647",
                        "0",
                        "10",
                        "1",
                        "2147483646",
                    ),
                    jit_output(
                        "2147483647",
                        "0",
                        "11",
                        "1",
                        "2147483646",
                    ),
                    jit_output(
                        "16",
                        "2147483647",
                        "0",
                        "11",
                        "1",
                        "2147483646",
                    ),
                ],
            ),
        ):
            self.assertTrue(repl.execute_source("let x: int = 10;"))
            self.assertTrue(repl.execute_source("x = x + 1;"))
            self.assertTrue(repl.execute_source("x + 5;"))

        self.assertEqual(stdout.getvalue(), "16\n")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(repl.variables["x"].value, 11)
        self.assertEqual(
            compiled_programs[2].statements[1].__class__.__name__,
            "PrintNode",
        )

    def test_functions_persist_between_snippets(self) -> None:
        repl, stdout, stderr = self.make_repl()
        compiled_programs = []

        def fake_compile_program(program, **kwargs):
            compiled_programs.append(program)
            return self.fake_artifact(program)

        with (
            patch("dslc.repl.compile_program", side_effect=fake_compile_program),
            patch("dslc.repl.write_ir"),
            patch(
                "dslc.repl.execute_ir",
                side_effect=[
                    jit_output("2147483647", "0", "2147483646"),
                    jit_output("5", "2147483647", "0", "2147483646"),
                ],
            ),
        ):
            self.assertTrue(
                repl.execute_source(
                    "fn add(a: int, b: int): int {\n"
                    "  return a + b;\n"
                    "}"
                )
            )
            self.assertTrue(repl.execute_source("print(add(2, 3));"))

        self.assertEqual(stdout.getvalue(), "5\n")
        self.assertEqual(stderr.getvalue(), "")
        self.assertEqual(len(compiled_programs[1].functions), 1)
        self.assertEqual(compiled_programs[1].functions[0].name, "add")

    def test_help_and_clear_commands(self) -> None:
        repl, stdout, _ = self.make_repl()

        self.assertEqual(repl.handle_command("help", buffer_active=False), "handled")
        self.assertIn("Variables and functions persist across snippets.", stdout.getvalue())
        self.assertIn("Supported syntax:", HELP_TEXT)

        with patch("dslc.repl.os.system") as clear_screen:
            self.assertEqual(repl.handle_command("clear", buffer_active=False), "handled")
            clear_screen.assert_called_once()

    def test_errors_do_not_reset_the_session(self) -> None:
        repl, stdout, stderr = self.make_repl()

        self.assertFalse(repl.execute_source("let x: int = ;"))
        self.assertEqual(repl.variables, {})
        self.assertIn("error[parser]", stderr.getvalue())

        with (
            patch("dslc.repl.compile_program", side_effect=lambda program, **kwargs: self.fake_artifact(program)),
            patch("dslc.repl.write_ir"),
            patch(
                "dslc.repl.execute_ir",
                return_value=jit_output(
                    "3",
                    "2147483647",
                    "0",
                    "3",
                    "1",
                    "2147483646",
                ),
            ),
        ):
            self.assertTrue(repl.execute_source("let x: int = 3;\nprint(x);"))

        self.assertEqual(repl.variables["x"].value, 3)
        self.assertIn("3\n", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
