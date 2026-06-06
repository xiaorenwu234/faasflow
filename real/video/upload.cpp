#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
}

char* read_input(const char* key) {
    int ptr = py_read(key, strlen(key));
    if (ptr == 0) return NULL;
    return (char*)ptr; // Malloc'd by wasm_vm using instance exports
}

int main() {
    // 1. Read Inputs
    char* video_name = read_input("video_name");
    char* user_name = read_input("user_name");
    char* segment_time_str = read_input("segment_time");
    
    if (!video_name || !user_name) {
        printf("Error: Missing inputs\n");
        return 1;
    }

    // 2. Simulate "Upload" -> Save inputs as "Object"
    // In simulation without CouchDB, we just pass them to output.
    // Also "generate preview".
    
    char preview_name[256];
    snprintf(preview_name, sizeof(preview_name), "preview_%s.gif", video_name);

    // Simulate preview generation (dummy file write?)
    // In this environment, we can write to mapped files if we want, or just pretend.
    // Let's assume we map /work to a local dir.
    // We won't actually run ffmpeg.

    // 3. Construct Output JSON
    // Output: { "video_name": "...", "user_name": "...", "segment_time": ..., "output_prefix": "new", "preview_name": "..." }
    
    char* json_output = (char*)malloc(2048);
    // Simple manual JSON construction
    snprintf(json_output, 2048, 
        "{"
        "\"video_name\": \"%s\", "
        "\"user_name\": \"%s\", "
        "\"segment_time\": %s, "
        "\"output_prefix\": \"new\", "
        "\"preview_name\": \"%s\""
        "}",
        video_name, user_name, segment_time_str ? segment_time_str : "10", preview_name
    );

    // 4. Write output to host
    py_write("upload_result", json_output, 13, strlen(json_output));

    free(video_name);
    free(user_name);
    if (segment_time_str) free(segment_time_str);
    free(json_output);
    return 0;
}
