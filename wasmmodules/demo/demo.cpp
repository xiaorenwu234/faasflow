#include <stdio.h>
#include <stdlib.h>
#include <alloca.h>
#include <unistd.h>
#include <string.h>
#include <sys/time.h>

// 声明从Python导入的函数
extern "C" {
    // 读取数据：传入key（以null结尾的字符串），返回数据在共享内存中的地址（0表示不存在）
    int py_read(const char* key,int key_len);
    // 向全局共享内存写入数据：传入key和value进行存储
    void py_write(const char* key, const char* value,int key_len,int value_len);
}

// 输出文件信息结构体
typedef struct {
    char filename[256];
    long size;
} OutputFile;

// 简单的 JSON 解析辅助函数（解析字符串数组）
void parse_json_array(const char* json, char** output, int max_items, int* count) {
    *count = 0;
    const char* p = json;
    
    // 跳过开头的 '['
    while (*p && *p != '[') p++;
    if (*p) p++;
    
    while (*p && *count < max_items) {
        // 跳过空格和逗号
        while (*p == ' ' || *p == ',' || *p == '\n' || *p == '\r') p++;
        
        // 如果遇到 ']' 则结束
        if (*p == ']') break;
        
        // 如果是引号开始的字符串
        if (*p == '"') {
            p++; // 跳过开始的引号
            const char* start = p;
            
            // 找到结束的引号
            while (*p && *p != '"') p++;
            
            if (*p) {
                int len = p - start;
                output[*count] = (char*)malloc(len + 1);
                strncpy(output[*count], start, len);
                output[*count][len] = '\0';
                (*count)++;
                p++; // 跳过结束的引号
            }
        } else {
            // 非字符串值，跳过
            while (*p && *p != ',' && *p != ']') p++;
        }
    }
}

// 解析输出信息 JSON: {"file1.dat": {"size": 123, ...}, "file2.csv": {...}, ...}
int parse_output_json(const char* json_str, OutputFile* files, int max_files) {
    int file_count = 0;
    const char* ptr = json_str;
    
    while (*ptr && file_count < max_files) {
        // 查找文件名（外层键）
        if (*ptr == '"') {
            ptr++;
            const char* filename_start = ptr;
            
            // 找到文件名结束的引号
            while (*ptr && *ptr != '"') ptr++;
            if (*ptr != '"') break;
            
            int filename_len = ptr - filename_start;
            if (filename_len >= 256) filename_len = 255;
            strncpy(files[file_count].filename, filename_start, filename_len);
            files[file_count].filename[filename_len] = '\0';
            ptr++; // 跳过结束引号
            
            // 初始化
            files[file_count].size = 0;
            
            // 跳过冒号和开始大括号
            while (*ptr && (*ptr == ' ' || *ptr == ':' || *ptr == '{')) ptr++;
            
            // 解析内部对象
            while (*ptr && *ptr != '}') {
                // 查找字段名
                if (*ptr == '"') {
                    ptr++;
                    const char* field_start = ptr;
                    while (*ptr && *ptr != '"') ptr++;
                    if (*ptr != '"') break;
                    int field_len = ptr - field_start;
                    
                    char field_name[32];
                    if (field_len >= 32) field_len = 31;
                    strncpy(field_name, field_start, field_len);
                    field_name[field_len] = '\0';
                    ptr++; // 跳过结束引号
                    
                    // 跳过冒号
                    while (*ptr && (*ptr == ' ' || *ptr == ':')) ptr++;
                    
                    // 根据字段名解析值
                    if (strcmp(field_name, "size") == 0) {
                        // 解析数字
                        char size_str[32];
                        char* size_ptr = size_str;
                        while (*ptr && (*ptr >= '0' && *ptr <= '9')) {
                            *size_ptr++ = *ptr++;
                        }
                        *size_ptr = '\0';
                        files[file_count].size = atol(size_str);
                    }
                }
                else {
                    ptr++;
                }
            }
            
            file_count++;
        }
        else {
            ptr++;
        }
    }
    
    return file_count;
}

// print_key_preview: removed printing to avoid guest-side stdout noise
void print_key_preview(const char* key) {
    (void)key;
    // intentionally left blank
}

int main(int argc, char** argv) {
    // 0. 从命令行参数读取 request_id
    char request_id[256];
    if (argc > 1) {
        // 从 argv[1] 读取 request_id
        strncpy(request_id, argv[1], sizeof(request_id) - 1);
        request_id[sizeof(request_id) - 1] = '\0';
    } else {
        // 如果没有传递参数，返回错误（不输出）
        return 1;
    }
    
    // 构造带 request_id 的元数据 key
    char runtime_key[300];
    char input_keys_key[300];
    char output_info_key[300];
    
    snprintf(runtime_key, sizeof(runtime_key), "runtime:%s", request_id);
    snprintf(input_keys_key, sizeof(input_keys_key), "__input_keys__:%s", request_id);
    snprintf(output_info_key, sizeof(output_info_key), "__output_info__:%s", request_id);
    
    // 1. 读取 runtime
    int runtime_addr = py_read(runtime_key, (int)strlen(runtime_key));
    float runtime = 0.0f;
    if (runtime_addr != 0) {
        runtime = atof((const char*)runtime_addr);
    }
    
    // 2. input_res = store.fetch(store.input.keys())
    // 先读取输入键列表
    int input_keys_addr = py_read(input_keys_key, (int)strlen(input_keys_key));
    if (input_keys_addr == 0) {
        // input_keys 缺失，直接返回（不输出）
        return 1;
    }
    
    char* input_keys_json = (char*)input_keys_addr;
    
    // 解析输入键列表
    char* input_keys[100];
    int input_count = 0;
    parse_json_array(input_keys_json, input_keys, 100, &input_count);
    
    // 3. for k in input_res.keys(): print(k)
    // 不打印输入键（避免产生输出噪音）
    
    // 4. output_res = {}
    // for (k, v) in store.output.items():
    //     result = 'a' * v['size']
    //     output_res[k] = result
    int output_info_addr = py_read(output_info_key, (int)strlen(output_info_key));
    if (output_info_addr == 0) {
        // output_info 缺失，直接返回（不输出）
        return 1;
    }
    
    char* output_info_json = (char*)output_info_addr;
    // 不打印 output_info_json 的内容，以避免 guest-side 日志噪音
    
    // 使用自定义解析器解析输出文件信息
    OutputFile output_files[100];
    int output_count = parse_output_json(output_info_json, output_files, 100);
    // 不打印已解析的文件信息（安静模式）
    
    // 生成每个输出文件的数据
    // 开始计时
    struct timeval tv_start, tv_end;
    gettimeofday(&tv_start, NULL);

    for (int i = 0; i < output_count; i++) {
        if (output_files[i].size > 0) {
            // result = 'a' * size
            char* output_data = (char*)malloc(output_files[i].size + 1);
            
            if (output_data) {
                memset(output_data, 'a', output_files[i].size);
                output_data[output_files[i].size] = '\0';
                
                // 写入共享内存（传入 key 与 value 的长度）
                py_write(output_files[i].filename, output_data, (int)strlen(output_files[i].filename), (int)output_files[i].size);
                
                free(output_data);
            }
        }
    }

    // 结束计时并输出耗时到 stdout
    gettimeofday(&tv_end, NULL);
    double elapsed = (tv_end.tv_sec - tv_start.tv_sec) + (tv_end.tv_usec - tv_start.tv_usec) / 1e6;
    printf("[demo] output generation time: %.6f seconds\n", elapsed);
    fflush(stdout);
    
    // 5. time.sleep(store.runtime)
    if (runtime > 0.0f && runtime < 10.0f) {
        usleep((useconds_t)(runtime * 1000000));
    }
    
    // 6. store.put(output_res, {}) - 已经通过 py_write 完成
    
    // 清理
    for (int i = 0; i < input_count; i++) {
        free(input_keys[i]);
    }
    
    return 0;
}