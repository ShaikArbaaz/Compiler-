cmake_minimum_required(VERSION 3.20)
project(dsl_backend C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

find_package(LLVM REQUIRED CONFIG)

message(STATUS "Found LLVM ${LLVM_PACKAGE_VERSION}")
message(STATUS "Using LLVMConfig.cmake from ${LLVM_DIR}")

add_executable(dsl_backend
  ir_backend.c
  runtime_print.c
)

target_include_directories(dsl_backend PRIVATE ${LLVM_INCLUDE_DIRS})
add_definitions(${LLVM_DEFINITIONS})

if(MSVC)
  target_compile_definitions(dsl_backend PRIVATE _CRT_SECURE_NO_WARNINGS)
endif()
