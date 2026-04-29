from __future__ import annotations

import io
import unittest

from dslc.codegen import has_llvmlite
from dslc.jit import execute_ir
from dslc.pipeline import compile_source


@unittest.skipUnless(has_llvmlite(), "llvmlite is not available")
class JITTests(unittest.TestCase):
    def test_execute_ir_runs_in_memory_and_captures_output(self) -> None:
        artifact = compile_source(
            "let x: int = 5 + 7; print(x); print(true);",
            source_name="<test>",
            generate_ir=True,
            optimize=True,
        )

        stream = io.StringIO()
        result = execute_ir(artifact.ir_text or "", stdout=stream)

        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.engine, "orc-jit")
        self.assertEqual(result.stdout, "12\ntrue\n")
        self.assertEqual(stream.getvalue(), "12\ntrue\n")

    def test_compile_source_records_optimization_steps(self) -> None:
        artifact = compile_source(
            """
            fn add_one(value: int): int {
              return value + 1;
            }

            let x: int = add_one(4);
            if (false) {
              print(99);
            } else {
              print(x);
            }
            """,
            source_name="<test>",
            generate_ir=True,
            optimize=True,
        )

        self.assertTrue(artifact.optimization_steps)
        self.assertTrue(
            any("alwaysinline" in step for step in artifact.optimization_steps)
        )
        self.assertTrue(
            any("LLVM pass: always inliner" == step for step in artifact.optimization_steps)
        )


if __name__ == "__main__":
    unittest.main()
