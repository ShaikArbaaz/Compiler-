#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <llvm-c/Analysis.h>
#include <llvm-c/Core.h>
#include <llvm-c/ExecutionEngine.h>
#include <llvm-c/IRReader.h>
#include <llvm-c/Support.h>
#include <llvm-c/Target.h>
#include <llvm-c/TargetMachine.h>

void print_i32(int value);
void print_bool(_Bool value);
static void fail_with_message(const char *message);
static void fail_with_llvm_message(const char *prefix, char *message);
static int run_linker_process(
    const char *compiler_path,
    const char *object_path,
    const char *runtime_source,
    const char *output_path
);

typedef struct LLVMApi {
    HMODULE handle;
    void (*p_LLVMDisposeMessage)(char *);
    LLVMBool (*p_LLVMCreateMemoryBufferWithContentsOfFile)(
        const char *,
        LLVMMemoryBufferRef *,
        char **
    );
    LLVMBool (*p_LLVMParseIRInContext)(
        LLVMContextRef,
        LLVMMemoryBufferRef,
        LLVMModuleRef *,
        char **
    );
    void (*p_LLVMDisposeMemoryBuffer)(LLVMMemoryBufferRef);
    LLVMBool (*p_LLVMVerifyModule)(LLVMModuleRef, LLVMVerifierFailureAction, char **);
    void (*p_LLVMLinkInMCJIT)(void);
    void (*p_LLVMInitializeX86TargetInfo)(void);
    void (*p_LLVMInitializeX86Target)(void);
    void (*p_LLVMInitializeX86TargetMC)(void);
    void (*p_LLVMInitializeX86AsmParser)(void);
    void (*p_LLVMInitializeX86AsmPrinter)(void);
    void (*p_LLVMAddSymbol)(const char *, void *);
    LLVMBool (*p_LLVMCreateExecutionEngineForModule)(
        LLVMExecutionEngineRef *,
        LLVMModuleRef,
        char **
    );
    LLVMValueRef (*p_LLVMGetNamedFunction)(LLVMModuleRef, const char *);
    void (*p_LLVMDisposeExecutionEngine)(LLVMExecutionEngineRef);
    LLVMGenericValueRef (*p_LLVMRunFunction)(
        LLVMExecutionEngineRef,
        LLVMValueRef,
        unsigned,
        LLVMGenericValueRef *
    );
    unsigned long long (*p_LLVMGenericValueToInt)(LLVMGenericValueRef, int);
    void (*p_LLVMDisposeGenericValue)(LLVMGenericValueRef);
    char *(*p_LLVMGetDefaultTargetTriple)(void);
    LLVMBool (*p_LLVMGetTargetFromTriple)(const char *, LLVMTargetRef *, char **);
    LLVMTargetMachineRef (*p_LLVMCreateTargetMachine)(
        LLVMTargetRef,
        const char *,
        const char *,
        const char *,
        LLVMCodeGenOptLevel,
        LLVMRelocMode,
        LLVMCodeModel
    );
    void (*p_LLVMSetTarget)(LLVMModuleRef, const char *);
    LLVMTargetDataRef (*p_LLVMCreateTargetDataLayout)(LLVMTargetMachineRef);
    char *(*p_LLVMCopyStringRepOfTargetData)(LLVMTargetDataRef);
    void (*p_LLVMSetDataLayout)(LLVMModuleRef, const char *);
    LLVMBool (*p_LLVMTargetMachineEmitToFile)(
        LLVMTargetMachineRef,
        LLVMModuleRef,
        char *,
        LLVMCodeGenFileType,
        char **
    );
    void (*p_LLVMDisposeTargetData)(LLVMTargetDataRef);
    void (*p_LLVMDisposeTargetMachine)(LLVMTargetMachineRef);
    LLVMContextRef (*p_LLVMContextCreate)(void);
    void (*p_LLVMContextDispose)(LLVMContextRef);
    void (*p_LLVMDisposeModule)(LLVMModuleRef);
} LLVMApi;

static LLVMApi llvm_api = {0};

#define LLVMDisposeMessage llvm_api.p_LLVMDisposeMessage
#define LLVMCreateMemoryBufferWithContentsOfFile \
    llvm_api.p_LLVMCreateMemoryBufferWithContentsOfFile
#define LLVMParseIRInContext llvm_api.p_LLVMParseIRInContext
#define LLVMDisposeMemoryBuffer llvm_api.p_LLVMDisposeMemoryBuffer
#define LLVMVerifyModule llvm_api.p_LLVMVerifyModule
#define LLVMLinkInMCJIT llvm_api.p_LLVMLinkInMCJIT
#define LLVMInitializeX86TargetInfo llvm_api.p_LLVMInitializeX86TargetInfo
#define LLVMInitializeX86Target llvm_api.p_LLVMInitializeX86Target
#define LLVMInitializeX86TargetMC llvm_api.p_LLVMInitializeX86TargetMC
#define LLVMInitializeX86AsmParser llvm_api.p_LLVMInitializeX86AsmParser
#define LLVMInitializeX86AsmPrinter llvm_api.p_LLVMInitializeX86AsmPrinter
#define LLVMAddSymbol llvm_api.p_LLVMAddSymbol
#define LLVMCreateExecutionEngineForModule \
    llvm_api.p_LLVMCreateExecutionEngineForModule
#define LLVMGetNamedFunction llvm_api.p_LLVMGetNamedFunction
#define LLVMDisposeExecutionEngine llvm_api.p_LLVMDisposeExecutionEngine
#define LLVMRunFunction llvm_api.p_LLVMRunFunction
#define LLVMGenericValueToInt llvm_api.p_LLVMGenericValueToInt
#define LLVMDisposeGenericValue llvm_api.p_LLVMDisposeGenericValue
#define LLVMGetDefaultTargetTriple llvm_api.p_LLVMGetDefaultTargetTriple
#define LLVMGetTargetFromTriple llvm_api.p_LLVMGetTargetFromTriple
#define LLVMCreateTargetMachine llvm_api.p_LLVMCreateTargetMachine
#define LLVMSetTarget llvm_api.p_LLVMSetTarget
#define LLVMCreateTargetDataLayout llvm_api.p_LLVMCreateTargetDataLayout
#define LLVMCopyStringRepOfTargetData llvm_api.p_LLVMCopyStringRepOfTargetData
#define LLVMSetDataLayout llvm_api.p_LLVMSetDataLayout
#define LLVMTargetMachineEmitToFile llvm_api.p_LLVMTargetMachineEmitToFile
#define LLVMDisposeTargetData llvm_api.p_LLVMDisposeTargetData
#define LLVMDisposeTargetMachine llvm_api.p_LLVMDisposeTargetMachine
#define LLVMContextCreate llvm_api.p_LLVMContextCreate
#define LLVMContextDispose llvm_api.p_LLVMContextDispose
#define LLVMDisposeModule llvm_api.p_LLVMDisposeModule

#define LOAD_LLVM_SYMBOL(field, symbol)                                            \
    do {                                                                           \
        llvm_api.field = (void *)GetProcAddress(llvm_api.handle, #symbol);         \
        if (llvm_api.field == NULL) {                                              \
            fprintf(stderr, "Unable to load LLVM symbol %s\n", #symbol);           \
            exit(EXIT_FAILURE);                                                    \
        }                                                                          \
    } while (0)

static void load_llvm_api(void) {
    if (llvm_api.handle != NULL) {
        return;
    }

    llvm_api.handle = LoadLibraryA("LLVM-C.dll");
    if (llvm_api.handle == NULL) {
        fail_with_message(
            "Unable to load LLVM-C.dll. Add the Conda Library\\bin directory to PATH."
        );
    }

    LOAD_LLVM_SYMBOL(p_LLVMDisposeMessage, LLVMDisposeMessage);
    LOAD_LLVM_SYMBOL(
        p_LLVMCreateMemoryBufferWithContentsOfFile,
        LLVMCreateMemoryBufferWithContentsOfFile
    );
    LOAD_LLVM_SYMBOL(p_LLVMParseIRInContext, LLVMParseIRInContext);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeMemoryBuffer, LLVMDisposeMemoryBuffer);
    LOAD_LLVM_SYMBOL(p_LLVMVerifyModule, LLVMVerifyModule);
    LOAD_LLVM_SYMBOL(p_LLVMLinkInMCJIT, LLVMLinkInMCJIT);
    LOAD_LLVM_SYMBOL(p_LLVMInitializeX86TargetInfo, LLVMInitializeX86TargetInfo);
    LOAD_LLVM_SYMBOL(p_LLVMInitializeX86Target, LLVMInitializeX86Target);
    LOAD_LLVM_SYMBOL(p_LLVMInitializeX86TargetMC, LLVMInitializeX86TargetMC);
    LOAD_LLVM_SYMBOL(p_LLVMInitializeX86AsmParser, LLVMInitializeX86AsmParser);
    LOAD_LLVM_SYMBOL(p_LLVMInitializeX86AsmPrinter, LLVMInitializeX86AsmPrinter);
    LOAD_LLVM_SYMBOL(p_LLVMAddSymbol, LLVMAddSymbol);
    LOAD_LLVM_SYMBOL(
        p_LLVMCreateExecutionEngineForModule,
        LLVMCreateExecutionEngineForModule
    );
    LOAD_LLVM_SYMBOL(p_LLVMGetNamedFunction, LLVMGetNamedFunction);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeExecutionEngine, LLVMDisposeExecutionEngine);
    LOAD_LLVM_SYMBOL(p_LLVMRunFunction, LLVMRunFunction);
    LOAD_LLVM_SYMBOL(p_LLVMGenericValueToInt, LLVMGenericValueToInt);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeGenericValue, LLVMDisposeGenericValue);
    LOAD_LLVM_SYMBOL(p_LLVMGetDefaultTargetTriple, LLVMGetDefaultTargetTriple);
    LOAD_LLVM_SYMBOL(p_LLVMGetTargetFromTriple, LLVMGetTargetFromTriple);
    LOAD_LLVM_SYMBOL(p_LLVMCreateTargetMachine, LLVMCreateTargetMachine);
    LOAD_LLVM_SYMBOL(p_LLVMSetTarget, LLVMSetTarget);
    LOAD_LLVM_SYMBOL(p_LLVMCreateTargetDataLayout, LLVMCreateTargetDataLayout);
    LOAD_LLVM_SYMBOL(
        p_LLVMCopyStringRepOfTargetData,
        LLVMCopyStringRepOfTargetData
    );
    LOAD_LLVM_SYMBOL(p_LLVMSetDataLayout, LLVMSetDataLayout);
    LOAD_LLVM_SYMBOL(p_LLVMTargetMachineEmitToFile, LLVMTargetMachineEmitToFile);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeTargetData, LLVMDisposeTargetData);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeTargetMachine, LLVMDisposeTargetMachine);
    LOAD_LLVM_SYMBOL(p_LLVMContextCreate, LLVMContextCreate);
    LOAD_LLVM_SYMBOL(p_LLVMContextDispose, LLVMContextDispose);
    LOAD_LLVM_SYMBOL(p_LLVMDisposeModule, LLVMDisposeModule);
}

static int debug_enabled(void) {
    const char *value = getenv("DSL_BACKEND_DEBUG");
    return value != NULL && value[0] != '\0' && strcmp(value, "0") != 0;
}

static void debug_log(const char *message) {
    if (debug_enabled()) {
        fprintf(stderr, "[dsl_backend] %s\n", message);
    }
}

static void fail_with_message(const char *message) {
    fprintf(stderr, "%s\n", message);
    exit(EXIT_FAILURE);
}

static void fail_with_llvm_message(const char *prefix, char *message) {
    fprintf(stderr, "%s: %s\n", prefix, message);
    LLVMDisposeMessage(message);
    exit(EXIT_FAILURE);
}

static LLVMModuleRef load_module(LLVMContextRef context, const char *path) {
    LLVMMemoryBufferRef buffer = NULL;
    LLVMModuleRef module = NULL;
    char *error = NULL;

    debug_log("Loading IR file into memory buffer");
    if (LLVMCreateMemoryBufferWithContentsOfFile(path, &buffer, &error) != 0) {
        fail_with_llvm_message("Unable to read LLVM IR file", error);
    }

    debug_log("Parsing IR module");
    if (LLVMParseIRInContext(context, buffer, &module, &error) != 0) {
        LLVMDisposeMemoryBuffer(buffer);
        fail_with_llvm_message("Unable to parse LLVM IR", error);
    }

    /*
     * LLVMParseIRInContext() may retain references tied to the parsing buffer.
     * Avoid disposing the buffer manually in this short-lived CLI process.
     */
    return module;
}

static void verify_module(LLVMModuleRef module) {
    char *error = NULL;
    debug_log("Verifying IR module");
    if (LLVMVerifyModule(module, LLVMReturnStatusAction, &error) != 0) {
        fail_with_llvm_message("Module verification failed", error);
    }
}

static int run_jit(LLVMModuleRef module) {
    LLVMExecutionEngineRef engine = NULL;
    LLVMValueRef main_function = NULL;
    LLVMGenericValueRef result = NULL;
    char *error = NULL;
    int exit_code = 0;

    debug_log("Initializing MCJIT");
    LLVMLinkInMCJIT();
    LLVMInitializeX86TargetInfo();
    LLVMInitializeX86Target();
    LLVMInitializeX86TargetMC();
    LLVMInitializeX86AsmPrinter();
    LLVMInitializeX86AsmParser();

    debug_log("Registering print_i32 symbol");
    LLVMAddSymbol("print_i32", (void *)&print_i32);
    debug_log("Registering print_bool symbol");
    LLVMAddSymbol("print_bool", (void *)&print_bool);

    debug_log("Creating execution engine");
    if (LLVMCreateExecutionEngineForModule(&engine, module, &error) != 0) {
        fail_with_llvm_message("Unable to create execution engine", error);
    }

    debug_log("Looking up main");
    main_function = LLVMGetNamedFunction(module, "main");
    if (main_function == NULL) {
        LLVMDisposeExecutionEngine(engine);
        fail_with_message("Unable to find function 'main' in the LLVM module");
    }

    debug_log("Running main");
    result = LLVMRunFunction(engine, main_function, 0, NULL);
    exit_code = (int)LLVMGenericValueToInt(result, 0);
    debug_log("main returned");

    LLVMDisposeGenericValue(result);
    /*
     * The CLI exits immediately after execution. Skipping explicit engine
     * teardown avoids mixed-toolchain shutdown crashes on Windows.
     */
    return exit_code;
}

static char *make_object_path(const char *exe_path) {
    const char *suffix = ".obj";
    size_t length = strlen(exe_path) + strlen(suffix) + 1;
    char *buffer = (char *)malloc(length);
    if (buffer == NULL) {
        fail_with_message("Unable to allocate memory for object path");
    }

    snprintf(buffer, length, "%s%s", exe_path, suffix);
    return buffer;
}

static void emit_object_file(LLVMModuleRef module, const char *object_path) {
    char *triple = NULL;
    LLVMTargetRef target = NULL;
    LLVMTargetMachineRef target_machine = NULL;
    LLVMTargetDataRef target_data = NULL;
    char *data_layout = NULL;
    char *error = NULL;

    debug_log("Initializing native target for object emission");
    LLVMInitializeX86TargetInfo();
    LLVMInitializeX86Target();
    LLVMInitializeX86TargetMC();
    LLVMInitializeX86AsmPrinter();
    LLVMInitializeX86AsmParser();

    debug_log("Creating target machine");
    triple = LLVMGetDefaultTargetTriple();
    if (LLVMGetTargetFromTriple(triple, &target, &error) != 0) {
        LLVMDisposeMessage(triple);
        fail_with_llvm_message("Unable to resolve native target", error);
    }

    target_machine = LLVMCreateTargetMachine(
        target,
        triple,
        "",
        "",
        LLVMCodeGenLevelDefault,
        LLVMRelocDefault,
        LLVMCodeModelDefault
    );

    if (target_machine == NULL) {
        LLVMDisposeMessage(triple);
        fail_with_message("Unable to create LLVM target machine");
    }

    LLVMSetTarget(module, triple);
    target_data = LLVMCreateTargetDataLayout(target_machine);
    data_layout = LLVMCopyStringRepOfTargetData(target_data);
    LLVMSetDataLayout(module, data_layout);

    debug_log("Emitting object file");
    if (LLVMTargetMachineEmitToFile(
            target_machine,
            module,
            (char *)object_path,
            LLVMObjectFile,
            &error) != 0) {
        LLVMDisposeMessage(data_layout);
        LLVMDisposeTargetData(target_data);
        LLVMDisposeTargetMachine(target_machine);
        LLVMDisposeMessage(triple);
        fail_with_llvm_message("Unable to emit object file", error);
    }

    LLVMDisposeMessage(data_layout);
    LLVMDisposeTargetData(target_data);
    LLVMDisposeTargetMachine(target_machine);
    LLVMDisposeMessage(triple);
}

static int run_linker_process(
    const char *compiler_path,
    const char *object_path,
    const char *runtime_source,
    const char *output_path
) {
    char command_line[4096];
    STARTUPINFOA startup_info;
    PROCESS_INFORMATION process_info;
    DWORD exit_code = 1;

    snprintf(
        command_line,
        sizeof(command_line),
        "\"%s\" \"%s\" \"%s\" -o \"%s\"",
        compiler_path,
        object_path,
        runtime_source,
        output_path
    );

    ZeroMemory(&startup_info, sizeof(startup_info));
    startup_info.cb = sizeof(startup_info);
    ZeroMemory(&process_info, sizeof(process_info));

    if (!CreateProcessA(
            compiler_path,
            command_line,
            NULL,
            NULL,
            FALSE,
            0,
            NULL,
            NULL,
            &startup_info,
            &process_info)) {
        return 1;
    }

    WaitForSingleObject(process_info.hProcess, INFINITE);
    if (!GetExitCodeProcess(process_info.hProcess, &exit_code)) {
        exit_code = 1;
    }

    CloseHandle(process_info.hThread);
    CloseHandle(process_info.hProcess);
    return (int)exit_code;
}

static int link_executable(
    const char *object_path,
    const char *output_path,
    const char *runtime_source
) {
    char command[4096];
    char compiler_path[MAX_PATH];
    int status = 0;

    if (SearchPathA(
            NULL,
            "x86_64-w64-mingw32-gcc.exe",
            NULL,
            MAX_PATH,
            compiler_path,
            NULL) != 0) {
        snprintf(command, sizeof(command), "%s", compiler_path);
        status = run_linker_process(
            compiler_path,
            object_path,
            runtime_source,
            output_path
        );
        if (status == 0) {
            return 0;
        }
    }

    if (SearchPathA(NULL, "gcc.exe", NULL, MAX_PATH, compiler_path, NULL) != 0) {
        snprintf(command, sizeof(command), "%s", compiler_path);
        status = run_linker_process(
            compiler_path,
            object_path,
            runtime_source,
            output_path
        );
    }

    if (status != 0) {
        fprintf(stderr, "Link command failed: %s\n", command);
    }

    return status;
}

static int emit_executable(
    LLVMModuleRef module,
    const char *output_path,
    const char *runtime_source
) {
    char *object_path = make_object_path(output_path);
    int status = 0;

    emit_object_file(module, object_path);
    status = link_executable(object_path, output_path, runtime_source);
    free(object_path);
    return status;
}

static void print_usage(const char *program_name) {
    fprintf(stderr, "Usage:\n");
    fprintf(stderr, "  %s <input.ll> --jit\n", program_name);
    fprintf(
        stderr,
        "  %s <input.ll> --emit-exe <output.exe> --runtime-source <runtime_print.c>\n",
        program_name
    );
}

int main(int argc, char **argv) {
    LLVMContextRef context = NULL;
    LLVMModuleRef module = NULL;
    int exit_code = EXIT_SUCCESS;

    if (argc < 3) {
        print_usage(argv[0]);
        return EXIT_FAILURE;
    }

    load_llvm_api();
    debug_log("Creating LLVM context");
    context = LLVMContextCreate();
    module = load_module(context, argv[1]);
    verify_module(module);

    if (strcmp(argv[2], "--jit") == 0) {
        exit_code = run_jit(module);
        return exit_code;
    }

    if (strcmp(argv[2], "--emit-exe") == 0) {
        if (argc < 6 || strcmp(argv[4], "--runtime-source") != 0) {
            print_usage(argv[0]);
            return EXIT_FAILURE;
        }

        exit_code = emit_executable(module, argv[3], argv[5]);
        return exit_code;
    }

    print_usage(argv[0]);
    return EXIT_FAILURE;
}
