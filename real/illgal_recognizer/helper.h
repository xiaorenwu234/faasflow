#ifndef HELPER_H
#define HELPER_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
    int py_exec(const char* cmd, int cmd_len);
}

static char* read_input(const char* key) {
    int ptr = py_read(key, strlen(key));
    if (ptr == 0) return NULL;
    return (char*)ptr;
}

static void write_output(const char* key, const char* value) {
    py_write(key, value, strlen(key), strlen(value));
}

#endif
