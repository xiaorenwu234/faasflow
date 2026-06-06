#include "helper.h"
#include <string.h>

int main() {
    char* text = read_input("extracted_text");
    if (text) {
        // Just identity for now as per python implementation fallback
        write_output("translated_text", text);
    }
    return 0;
}
