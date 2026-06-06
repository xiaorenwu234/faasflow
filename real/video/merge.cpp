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

// Simple JSON array parser (destroys input string)
// returns array of strings, sets count
char** parse_json_array(char* json, int* count) {
    if (!json || *json != '[') { *count=0; return NULL; }
    
    // Count items roughly
    int cap = 10;
    char** list = (char**)malloc(cap * sizeof(char*));
    int n = 0;
    
    char* p = json + 1; // skip [
    while (*p) {
        while (*p == ' ' || *p == '"' || *p == ',' || *p == '\n') p++; // skip delimiters
        if (*p == ']') break;
        
        char* start = p;
        while (*p && *p != '"') p++; // find end of string (assuming no escaped quotes for now)
        *p = '\0';
        
        if (n >= cap) {
            cap *= 2;
            list = (char**)realloc(list, cap * sizeof(char*));
        }
        list[n++] = strdup(start);
        
        p++; // skip null
    }
    *count = n;
    return list;
}

int main() {
    char* files_json = read_input("transcoded_files");
    char* output_prefix = read_input("output_prefix");
    char* host_work_dir = read_input("host_work_dir");
    char* video_name = read_input("video_name"); // "test.mp4"

    if (!files_json || !host_work_dir) return 1;
    if (!output_prefix) output_prefix = strdup("final");
    
    int count = 0;
    char** files = parse_json_array(files_json, &count);
    
    if (count == 0) {
        printf("No files to merge\n");
        return 1;
    }

    // Write segs.txt in /data (WASI) -> mapped to host_work_dir
    FILE* f = fopen("/data/segs.txt", "w");
    if (!f) return 1;
    
    // Sort? The python script sorts. We should probably sort if order matters. 
    // files are just filenames.
    // Let's rely on Python list order for now or assume sequential split order.
    
    for (int i = 0; i < count; i++) {
        fprintf(f, "file '%s/%s'\n", host_work_dir, files[i]);
    }
    fclose(f);
    
    // Determine extension from first file
    char* ext = strrchr(files[0], '.');
    if (!ext) ext = ".avi";

    char shortname[128];
    // extract shortname from video_name
    char* dot = strrchr(video_name, '.');
    int len = dot ? (dot - video_name) : strlen(video_name);
    strncpy(shortname, video_name, len);
    shortname[len] = '\0';

    char output_filename[256];
    snprintf(output_filename, sizeof(output_filename), "%s_%s%s", output_prefix, shortname, ext);
    
    char host_output_path[512];
    snprintf(host_output_path, sizeof(host_output_path), "%s/%s", host_work_dir, output_filename);
    
    char cmd[2048];
    // ffmpeg -f concat -safe 0 -i segs.txt -c copy -fflags +genpts merged_filepath
    // segs.txt path on host
    char host_segs_path[512];
    snprintf(host_segs_path, sizeof(host_segs_path), "%s/segs.txt", host_work_dir);
    
    snprintf(cmd, sizeof(cmd), "ffmpeg -y -f concat -safe 0 -i %s -c copy -fflags +genpts %s", host_segs_path, host_output_path);
    
    py_exec(cmd, strlen(cmd));
    
    char msg[128];
    snprintf(msg, sizeof(msg), "Merged to %s", output_filename);
    py_write("result", msg, 6, strlen(msg));

    return 0;
}
