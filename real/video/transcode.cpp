#include <stdio.h>
#include <stdlib.h>
#include <string.h>

extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
    int py_exec(const char* cmd, int cmd_len);
}

char* read_input(const char* key) {
    int ptr = py_read(key, strlen(key));
    if (ptr == 0) return NULL;
    return (char*)ptr;
}

int main() {
    char* filename = read_input("filename");
    char* target_type = read_input("target_type");
    char* host_work_dir = read_input("host_work_dir");

    if (!filename || !target_type || !host_work_dir) {
        return 1;
    }

    // Input path: check if filename already has directory or not
    // In split.cpp we returned just filename.
    // So input should be in split_output/
    
    char host_input_path[512];
    snprintf(host_input_path, sizeof(host_input_path), "%s/split_output/%s", host_work_dir, filename);
    
    // Output filename
    char base_name[256];
    char* dot = strrchr(filename, '.');
    if (dot) {
        int len = dot - filename;
        strncpy(base_name, filename, len);
        base_name[len] = '\0';
    } else {
        strcpy(base_name, filename);
    }
    
    char out_filename[256];
    snprintf(out_filename, sizeof(out_filename), "transcoded_%s.%s", base_name, target_type);
    
    char host_output_path[512];
    snprintf(host_output_path, sizeof(host_output_path), "%s/%s", host_work_dir, out_filename);

    char cmd[2048];
    snprintf(cmd, sizeof(cmd), "ffmpeg -y -i %s %s", host_input_path, host_output_path);
    
    py_exec(cmd, strlen(cmd));
    
    // Return the relative filename for Merge step
    py_write("transcoded_file", out_filename, 15, strlen(out_filename));
    
    return 0;
}
