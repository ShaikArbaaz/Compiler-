from __future__ import annotations

from dataclasses import dataclass


INT_TYPE = "int"
BOOL_TYPE = "bool"
VOID_TYPE = "void"
ERROR_TYPE = "<error>"

VALID_TYPE_NAMES = {INT_TYPE, BOOL_TYPE}
FUNCTION_RETURN_TYPES = {INT_TYPE, BOOL_TYPE, VOID_TYPE}


@dataclass(frozen=True)
class FunctionSymbol:
    name: str
    parameter_names: tuple[str, ...]
    parameter_types: tuple[str, ...]
    return_type: str


def is_valid_type_name(type_name: str) -> bool:
    return type_name in VALID_TYPE_NAMES


def is_valid_function_return_type(type_name: str) -> bool:
    return type_name in FUNCTION_RETURN_TYPES


def default_python_value(type_name: str):
    if type_name == INT_TYPE:
        return 0
    if type_name == BOOL_TYPE:
        return False
    return 0
