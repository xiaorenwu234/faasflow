#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
}

// 简单哈希表用于计数
typedef struct Node {
    char word[128];
    int count;
    struct Node* next;
} Node;

static const int TABLE_SIZE = 2048;

unsigned int hash_str(const char* s) {
    unsigned int h = 0;
    while (*s) { h = h * 31 + (unsigned char)(*s++); }
    return h % TABLE_SIZE;
}

Node* table[TABLE_SIZE];

void map_init() { for (int i=0;i<TABLE_SIZE;i++) table[i]=NULL; }

void map_inc(const char* w) {
    unsigned int idx = hash_str(w);
    Node* n = table[idx];
    while (n) {
        if (strcmp(n->word, w)==0) { n->count++; return; }
        n = n->next;
    }
    Node* nn = (Node*)malloc(sizeof(Node));
    strncpy(nn->word, w, 127); nn->word[127]='\0';
    nn->count = 1; nn->next = table[idx]; table[idx]=nn;
}

void map_free() { for (int i=0;i<TABLE_SIZE;i++){ Node* n=table[i]; while(n){Node* t=n;n=n->next;free(t);} table[i]=NULL;} }

// 将 map 序列化为 JSON
void map_to_json(char* out, size_t out_size) {
    size_t pos = 0;
    pos += snprintf(out+pos, out_size-pos, "{");
    int first = 1;
    for (int i=0;i<TABLE_SIZE;i++){
        Node* n = table[i];
        while(n){
            if (!first) pos += snprintf(out+pos, out_size-pos, ", ");
            first = 0;
            // 简单假定 word 中没有双引号或已可安全输出
            pos += snprintf(out+pos, out_size-pos, "\"%s\": %d", n->word, n->count);
            if (pos >= out_size-100) break;
            n = n->next;
        }
        if (pos >= out_size-100) break;
    }
    pos += snprintf(out+pos, out_size-pos, "}");
}

// 从 content 中计词
void count_words_from_content(const char* content) {
    char w[128]; int wi=0;
    for (size_t i=0;;i++){
        char c = content[i];
        int is_word = (isalnum((unsigned char)c) || c=='_');
        if (is_word) {
            if (wi < 127) w[wi++]=c;
        } else {
            if (wi>0) { w[wi]='\0'; map_inc(w); wi=0; }
            if (c=='\0') break;
        }
    }
}

// 从 filename 列表 JSON 中提取文件名（非常宽松的解析，仅识别双引号内字符串）
int extract_filenames(const char* list_json, char names[][256], int max_names) {
    int count = 0;
    const char* p = list_json;
    while (*p && count < max_names) {
        if (*p == '"') {
            p++;
            char* out = names[count];
            int oi = 0;
            while (*p && *p != '"' && oi < 255) {
                if (*p == '\\' && *(p+1)) { p++; }
                out[oi++] = *p++;
            }
            out[oi]='\0';
            if (*p == '"') p++;
            count++;
        } else p++;
    }
    return count;
}

int main() {
    // 读取 filename（JSON 数组）
    int addr = py_read("filename", strlen("filename"));
    if (addr == 0) return -1;
    const char* list_json = (const char*)addr;

    char (*names)[256] = (char (*)[256])malloc(1024 * 256);
    if (!names) return -1;
    
    int n = extract_filenames(list_json, names, 1024);
    
    size_t out_size = 4*1024*1024;
    char* out = (char*)malloc(out_size);
    if (!out) { free(names); return -1; }

    for (int i=0;i<n;i++){
        int caddr = py_read(names[i], strlen(names[i]));
        if (caddr == 0) continue;
        const char* content = (const char*)caddr;

        map_init();
        count_words_from_content(content);

        map_to_json(out, out_size);

        char key[512]; snprintf(key, sizeof(key), "wordcount_%s", names[i]);
        py_write(key, out, strlen(key), strlen(out));

        map_free();
    }
    
    free(out);
    free(names);
    return 0;
}
