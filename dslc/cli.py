from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from dslc.errors import CompilerError, DSLCompilerError
from dslc.jit import execute_ir
from dslc.pipeline import CompilationArtifact, compile_source, run_backend, write_ir
from dslc.repl import DSLRepl, discover_backend_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Compile the custom DSL into LLVM IR, optimize it, and run it through the in-memory JIT or native backend."
    )
    parser.add_argument(
        "source",
        nargs="?",
        type=Path,
        help="Path to the .dsl source file",
    )
    parser.add_argument(
        "--module-name", default="dsl_module", help="LLVM module name to emit"
    )
    parser.add_argument(
        "--emit-llvm",
        type=Path,
        default=None,
        help="Path to the output .ll file (default: build/<source>.ll or build/repl.ll)",
    )
    parser.add_argument(
        "--dump-tokens", action="store_true", help="Print the token stream"
    )
    parser.add_argument("--dump-ast", action="store_true", help="Print the AST as JSON")
    parser.add_argument(
        "--dump-optimized-ast",
        action="store_true",
        help="Print the optimized AST as JSON",
    )
    parser.add_argument("--dump-ir", action="store_true", help="Print the final LLVM IR")
    parser.add_argument(
        "--dump-unoptimized-ir",
        action="store_true",
        help="Print the LLVM IR before LLVM optimization passes",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print tokens, AST, optimized AST, and LLVM IR",
    )
    parser.add_argument(
        "--optimize",
        action="store_true",
        help="Run AST simplification and LLVM optimization passes",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run lexing, parsing, and semantic checks without emitting IR",
    )
    parser.add_argument(
        "--backend",
        type=Path,
        default=None,
        help="Path to the compiled C backend executable",
    )
    parser.add_argument(
        "--emit-exe",
        type=Path,
        default=None,
        help="Optional native executable output path",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Execute through the in-memory LLVM JIT or run the native executable",
    )
    parser.add_argument(
        "--repl",
        action="store_true",
        help="Run the compiler in interactive REPL mode",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    if args.repl:
        return run_repl(args)

    if args.source is None:
        parser.error("a source path is required unless --repl is used")

    source_path: Path = args.source

    try:
        source = source_path.read_text(encoding="utf-8")
        artifact = compile_source(
            source,
            source_name=str(source_path),
            module_name=args.module_name,
            generate_ir=not args.check_only,
            optimize=args.optimize,
        )

        maybe_dump_artifact(artifact, args)

        if args.check_only:
            print("Frontend validation completed successfully.")
            return 0

        output_path = args.emit_llvm or Path("build") / f"{source_path.stem}.ll"
        should_write_ir = args.emit_llvm is not None or (not args.execute and args.emit_exe is None)
        if should_write_ir:
            write_ir(artifact.ir_text or "", output_path)
            print(f"Wrote LLVM IR to {output_path}")

        if args.execute and args.emit_exe is None:
            execute_ir(
                artifact.ir_text or "",
                module_name=args.module_name,
                stdout=sys.stdout,
            )

        if args.emit_exe:
            backend_path = discover_backend_path(args.backend)
            if backend_path is None:
                raise DSLCompilerError(
                    "--backend is required when using --emit-exe"
                )

            project_root = Path(__file__).resolve().parents[1]
            runtime_source = project_root / "backend" / "runtime_print.c"
            if args.emit_llvm is not None:
                ir_path = output_path
                temp_ir_path = None
            else:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    suffix=".ll",
                    delete=False,
                    encoding="utf-8",
                ) as temp_file:
                    temp_ir_path = Path(temp_file.name)
                    temp_file.write(artifact.ir_text or "")
                ir_path = temp_ir_path

            try:
                run_backend(
                    backend_path,
                    ir_path,
                    runtime_source=runtime_source,
                    emit_exe=args.emit_exe,
                    execute=args.execute,
                )
            finally:
                if temp_ir_path is not None and temp_ir_path.exists():
                    temp_ir_path.unlink(missing_ok=True)

        return 0
    except CompilerError as exc:
        print(exc.render(use_color=True))
        return 1
    except DSLCompilerError as exc:
        print(f"\033[31merror\033[0m {exc}")
        return 1
    except FileNotFoundError as exc:
        print(f"\033[31mfile error\033[0m {exc}")
        return 1


def run_repl(args) -> int:
    if args.check_only:
        print("\033[31merror\033[0m --check-only is not supported in REPL mode")
        return 1
    if args.emit_exe is not None:
        print("\033[31merror\033[0m --emit-exe is not supported in REPL mode")
        return 1

    repl = DSLRepl(
        module_name=args.module_name,
        optimize=args.optimize,
        ir_output_path=args.emit_llvm,
        dump_callback=lambda artifact: maybe_dump_artifact(artifact, args),
    )
    return repl.run()


def maybe_dump_artifact(artifact: CompilationArtifact, args) -> None:
    dump_tokens = args.dump_tokens or args.debug
    dump_ast = args.dump_ast or args.debug
    dump_optimized_ast = args.dump_optimized_ast or args.debug
    dump_unoptimized_ir = args.dump_unoptimized_ir or args.debug
    dump_ir = args.dump_ir or args.debug

    if dump_tokens:
        for token in artifact.tokens:
            print(token)

    if dump_ast:
        print(json.dumps(artifact.ast.to_dict(), indent=2))

    if dump_optimized_ast and artifact.optimized_ast is not None:
        print(json.dumps(artifact.optimized_ast.to_dict(), indent=2))

    if artifact.optimization_steps and (args.optimize or args.debug):
        print("Optimization steps:")
        for step in artifact.optimization_steps:
            print(f"- {step}")

    if dump_unoptimized_ir and artifact.unoptimized_ir_text is not None:
        print(artifact.unoptimized_ir_text)

    if dump_ir and artifact.ir_text is not None:
        print(artifact.ir_text)


if __name__ == "__main__":
    raise SystemExit(main())
