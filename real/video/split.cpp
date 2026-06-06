#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#include <math.h>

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
    char* video_name = read_input("video_name");
    char* segment_time_str = read_input("segment_time");
    char* host_work_dir = read_input("host_work_dir");

    if (!video_name || !host_work_dir) {
         if (!video_name) video_name = strdup("test.mp4");
         if (!host_work_dir) return 1; 
    }
    
    char wasm_split_dir[] = "/data/split_output";
    mkdir(wasm_split_dir, 0777);

    char host_split_dir[512];
    snprintf(host_split_dir, sizeof(host_split_dir), "%s/split_output", host_work_dir);

    char cmd[2048];
    snprintf(cmd, sizeof(cmd), "ffprobe -i %s/%s -show_entries format=duration -v quiet -of csv=\"p=0\" > %s/duration.txt", host_work_dir, video_name, host_work_dir);
    py_exec(cmd, strlen(cmd));
    
    double duration = 0.0;
    FILE* f = fopen("/data/duration.txt", "r");
    if (f) {
        fscanf(f, "%lf", &duration);
        fclose(f);
    }
    
    int seg_time = segment_time_str ? atoi(segment_time_str) : 10;
    if (seg_time <= 0) seg_time = 10;
    
    if (duration > 0) {
        int split_num = (int)ceil(duration / seg_time);
        if (split_num > 100) {
             seg_time = (int)ceil(duration / 100) + 1;
        }
    }

    char base_name[128];
    char ext[32];
    char* dot = strrchr(video_name, '.');
    if (dot) {
        int len = dot - video_name;
        if (len > 127) len = 127;
        strncpy(base_name, video_name, len);
        base_name[len] = '\0';
        strcpy(ext, dot);
    } else {
        strcpy(base_name, video_name);
        strcpy(ext, "");
    }
    
    snprintf(cmd, sizeof(cmd), "ffmpeg -y -i %s/%s -c copy -f segment -segment_time %d -reset_timestamps 1 %s/split_%s_piece_%%02d%s", 
        host_work_dir, video_name, seg_time, host_split_dir, base_name, ext);
        
    py_exec(cmd, strlen(cmd));
    
    char* json_output = (char*)malloc(10000); 
    strcpy(json_output, "[");
    int count = 0;
    
    DIR *d;
    struct dirent *dir;
    d = opendir(wasm_split_dir);
    if (d) {
        while ((dir = readdir(d)) != NULL) {
            char prefix[256];
            snprintf(prefix, sizeof(prefix), "split_%s", base_name);
            if (strncmp(dir->d_name, prefix, strlen(prefix)) == 0) {
                if (count > 0) strcat(json_output, ", ");
                strcat(json_output, "\"");
                strcat(json_output, dir->d_name);
                strcat(json_output, "\"");
                count++;
            }
        }
        closedir(d);
    }
    strcat(json_output, "]");
    
    py_write("split_keys", json_output, 10, strlen(json_output));
    
    return 0;
}
