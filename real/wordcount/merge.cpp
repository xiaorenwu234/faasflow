#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>

extern "C" {
    int py_read(const char* key, int key_len);
    void py_write(const char* key, const char* value, int key_len, int value_len);
}

// 简单哈希表用于合并计数
typedef struct Node {
    char word[128];
    long count;
    struct Node* next;
} Node;

static const int TABLE_SIZE = 4096;
Node* table[TABLE_SIZE];

unsigned int hash_str(const char* s) {
    unsigned int h = 0;
    while (*s) { h = h * 31 + (unsigned char)(*s++); }
    return h % TABLE_SIZE;
}

void map_init(){ for (int i=0;i<TABLE_SIZE;i++) table[i]=NULL; }

void map_add(const char* w, long v){
    unsigned int idx = hash_str(w);
    Node* n = table[idx];
    while(n){ if (strcmp(n->word,w)==0){ n->count += v; return;} n=n->next; }
    Node* nn=(Node*)malloc(sizeof(Node)); strncpy(nn->word,w,127); nn->word[127]='\0'; nn->count=v; nn->next=table[idx]; table[idx]=nn;
}

void map_free(){ for (int i=0;i<TABLE_SIZE;i++){ Node* n=table[i]; while(n){Node* t=n; n=n->next; free(t);} table[i]=NULL;} }

// 解析类似 {"word": 12, "other": 3} 的 JSON（非严格实现）
void parse_counts_json(const char* json, void (*cb)(const char*, long)){
    const char* p = json;
    while (*p) {
        while (*p && *p != '"') p++;
        if (!*p) break; p++;
        char key[256]; int ki=0;
        while (*p && *p != '"' && ki < 255) {
            if (*p == '\\' && *(p+1)) { p++; }
            key[ki++] = *p++;
        }
        key[ki]='\0';
        if (*p == '"') p++;
        // 找数字
        while (*p && ( *p==' ' || *p==':' || *p==',' )) p++;
        int sign = 1; if (*p=='-'){ sign=-1; p++; }
        long val = 0; int found=0;
        while (*p && isdigit((unsigned char)*p)) { found=1; val = val*10 + (*p - '0'); p++; }
        if (found) cb(key, val*sign);
    }
}

// 提取 filename 列表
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

void add_pair_cb(const char* k, long v){ map_add(k, v); }

void map_to_json(char* out, size_t out_size){
    size_t pos=0; pos += snprintf(out+pos, out_size-pos, "{");
    int first=1;
    for (int i=0;i<TABLE_SIZE;i++){
        Node* n=table[i];
        while(n){
            if (!first) pos += snprintf(out+pos, out_size-pos, ", ");
            first = 0;
            pos += snprintf(out+pos, out_size-pos, "\"%s\": %ld", n->word, n->count);
            if (pos >= out_size-128) break;
            n = n->next;
        }
        if (pos >= out_size-128) break;
    }
    pos += snprintf(out+pos, out_size-pos, "}");
}

int main(){
    int addr = py_read("filename", strlen("filename"));
    if (addr == 0) return -1;
    const char* list_json = (const char*)addr;
    
    char (*names)[256] = (char (*)[256])malloc(1024 * 256);
    if (!names) return -1;
    
    int n = extract_filenames(list_json, names, 1024);

    map_init();
    for (int i=0;i<n;i++){
        char key[512]; snprintf(key, sizeof(key), "wordcount_%s", names[i]);
        int caddr = py_read(key, strlen(key));
        if (caddr == 0) continue;
        const char* wc_json = (const char*)caddr;
        parse_counts_json(wc_json, add_pair_cb);
    }

    size_t out_size = 4*1024*1024;
    char* out = (char*)malloc(out_size);
    if (out) {
        map_to_json(out, out_size);
        py_write("result", out, strlen("result"), strlen(out));
        free(out);
    }

    map_free();
    free(names);
    return 0;
}
