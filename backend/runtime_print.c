#include <stdio.h>
#include <stdbool.h>

void print_i32(int value) {
    printf("%d\n", value);
}

void print_bool(bool value) {
    puts(value ? "true" : "false");
}
