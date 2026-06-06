#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dirent.h>

// 从 Python 导入的接口
extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
}

// 简单字符串转义用于 JSON 字符串值
void json_escape(const char* src, char* dst, size_t maxlen) {
    size_t di = 0;
    for (size_t i = 0; src[i] && di + 2 < maxlen; i++) {
        char c = src[i];
        if (c == '\\' || c == '"') {
            if (di + 2 >= maxlen) break;
            dst[di++] = '\\';
            dst[di++] = c;
        } else if (c == '\n') {
            if (di + 2 >= maxlen) break;
            dst[di++] = '\\';
            dst[di++] = 'n';
        } else if ((unsigned char)c < 32) {
            // skip other control
        } else {
            dst[di++] = c;
        }
    }
    dst[di] = '\0';
}

int main() {
    const char* dirpath = "/text"; // 与原 Python 代码一致
    DIR* d = opendir(dirpath);
    if (!d) return -1;

    struct dirent* de;
    // 收集文件名
    char (*filenames)[256] = (char (*)[256])malloc(1024 * 256);
    if (!filenames) return -1;
    
    int fn_count = 0;
    while ((de = readdir(d)) != NULL) {
        if (de->d_name[0] == '.') continue;
        strncpy(filenames[fn_count], de->d_name, 255);
        filenames[fn_count][255] = '\0';
        fn_count++;
        if (fn_count >= 1024) break;
    }
    closedir(d);

    // 构建 filename 数组的 JSON 字符串
    size_t list_json_size = 4*1024*1024;
    char* list_json = (char*)malloc(list_json_size);
    if (!list_json) { free(filenames); return -1; }
    
    size_t pos = 0;
    pos += snprintf(list_json + pos, list_json_size - pos, "[");
    for (int i = 0; i < fn_count; i++) {
        char esc[512];
        json_escape(filenames[i], esc, sizeof(esc));
        if (i) pos += snprintf(list_json + pos, list_json_size - pos, ",\"%s\"", esc);
        else pos += snprintf(list_json + pos, list_json_size - pos, "\"%s\"", esc);
        if (pos >= list_json_size - 1024) break;
    }
    pos += snprintf(list_json + pos, list_json_size - pos, "]");

    // 写入 filenames 列表
    py_write("filename", list_json, strlen("filename"), strlen(list_json));
    free(list_json);

    // 对每个文件写入内容（作为字符串），键名为文件名
    for (int i = 0; i < fn_count; i++) {
        char path[1024];
        snprintf(path, sizeof(path), "%s/%s", dirpath, filenames[i]);
        FILE* f = fopen(path, "rb");
        if (!f) continue;
        fseek(f, 0, SEEK_END);
        long sz = ftell(f);
        fseek(f, 0, SEEK_SET);
        char* buf = (char*)malloc(sz + 1);
        if (!buf) { fclose(f); continue; }
        fread(buf, 1, sz, f);
        buf[sz] = '\0';
        fclose(f);

        // 直接写入原始内容（py_write 接受字符串）
        py_write(filenames[i], buf, strlen(filenames[i]), strlen(buf));
        free(buf);
    }
    free(filenames);

    return 0;
}
