#include <string.h>

// 声明从Python导入的函数
extern "C" {
    // 读取数据：传入key（字符串指针）和 key长度，返回数据在共享内存中的地址（0表示不存在）
    int py_read(const char* key, int key_len);
    
    // 写入数据：传入key指针、value指针及各自长度
    void py_write(const char* key, const char* value, int key_len, int value_len);
}

// 简单的哈希表实现（用于单词计数）
struct WordNode {
    char word[128];
    int count;
    WordNode* next;
    
    WordNode() : count(0), next(nullptr) {
        word[0] = '\0';
    }
};

class SimpleHashMap {
private:
    static const int TABLE_SIZE = 1024;
    WordNode* table[TABLE_SIZE];
    
    unsigned int hash(const char* str) {
        unsigned int hash = 0;
        while (*str) {
            hash = hash * 31 + (*str);
            str++;
        }
        return hash % TABLE_SIZE;
    }
    
    bool str_equal(const char* s1, const char* s2) {
        while (*s1 && *s2) {
            if (*s1 != *s2) return false;
            s1++;
            s2++;
        }
        return *s1 == *s2;
    }
    
    void str_copy(char* dst, const char* src, int max_len) {
        int i = 0;
        while (src[i] && i < max_len - 1) {
            dst[i] = src[i];
            i++;
        }
        dst[i] = '\0';
    }
    
public:
    SimpleHashMap() {
        for (int i = 0; i < TABLE_SIZE; i++) {
            table[i] = nullptr;
        }
    }
    
    ~SimpleHashMap() {
        for (int i = 0; i < TABLE_SIZE; i++) {
            WordNode* node = table[i];
            while (node) {
                WordNode* next = node->next;
                delete node;
                node = next;
            }
        }
    }
    
    void increment(const char* word) {
        unsigned int idx = hash(word);
        WordNode* node = table[idx];
        
        // 查找是否已存在
        while (node) {
            if (str_equal(node->word, word)) {
                node->count++;
                return;
            }
            node = node->next;
        }
        
        // 不存在则创建新节点
        WordNode* new_node = new WordNode();
        str_copy(new_node->word, word, 128);
        new_node->count = 1;
        new_node->next = table[idx];
        table[idx] = new_node;
    }
    
    // 构建JSON字符串
    void to_json(char* json_buffer, int max_size) {
        int pos = 0;
        json_buffer[pos++] = '{';
        
        bool first = true;
        for (int i = 0; i < TABLE_SIZE; i++) {
            WordNode* node = table[i];
            while (node) {
                if (!first) {
                    json_buffer[pos++] = ',';
                    json_buffer[pos++] = ' ';
                }
                first = false;
                
                // 添加 "word": count
                json_buffer[pos++] = '"';
                const char* w = node->word;
                while (*w && pos < max_size - 20) {
                    json_buffer[pos++] = *w++;
                }
                json_buffer[pos++] = '"';
                json_buffer[pos++] = ':';
                json_buffer[pos++] = ' ';
                
                // 转换count为字符串
                int count = node->count;
                char num[32];
                int num_len = 0;
                if (count == 0) {
                    num[num_len++] = '0';
                } else {
                    int temp = count;
                    int digits[32];
                    int digit_count = 0;
                    while (temp > 0) {
                        digits[digit_count++] = temp % 10;
                        temp /= 10;
                    }
                    for (int j = digit_count - 1; j >= 0; j--) {
                        num[num_len++] = '0' + digits[j];
                    }
                }
                for (int j = 0; j < num_len; j++) {
                    json_buffer[pos++] = num[j];
                }
                
                node = node->next;
                if (pos >= max_size - 100) break;
            }
            if (pos >= max_size - 100) break;
        }
        
        json_buffer[pos++] = '}';
        json_buffer[pos] = '\0';
    }
};

// 判断是否是单词字符
bool is_word_char(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || 
           (c >= '0' && c <= '9') || (c == '_');
}

// 单词计数
void count_words(const char* content, SimpleHashMap& word_map) {
    char word[128];
    int word_len = 0;
    
    for (int i = 0; ; i++) {
        char c = content[i];
        
        if (is_word_char(c)) {
            if (word_len < 127) {
                word[word_len++] = c;
            }
        } else {
            if (word_len > 0) {
                word[word_len] = '\0';
                word_map.increment(word);
                word_len = 0;
            }
            if (c == '\0') break;
        }
    }
}

extern "C" int main() {
    const int BUFFER_SIZE = 1024 * 1024;  // 1MB
    char* json_buffer = new char[BUFFER_SIZE];
    
    // 1. 读取 filename
    int filename_addr = py_read("filename", 8);
    if (filename_addr == 0) {
        delete[] json_buffer;
        return -1;
    }
    const char* filename = (const char*)filename_addr;
    
    // 2. 读取文件内容（使用filename作为key）
    int content_addr = py_read(filename, strlen(filename));
    if (content_addr == 0) {
        delete[] json_buffer;
        return -1;
    }
    const char* content = (const char*)content_addr;
    
    // 3. 进行单词计数
    SimpleHashMap word_map;
    count_words(content, word_map);
    
    // 4. 构建JSON结果
    word_map.to_json(json_buffer, BUFFER_SIZE);
    
    // 5. 构建输出key: "wordcount_" + filename
    char output_key[300];
    int pos = 0;
    const char* prefix = "wordcount_";
    while (*prefix) {
        output_key[pos++] = *prefix++;
    }
    for (int i = 0; filename[i]; i++) {
        output_key[pos++] = filename[i];
    }
    output_key[pos] = '\0';
    
    // 6. 写入结果
    py_write(output_key, json_buffer, strlen(output_key), strlen(json_buffer));
    
    delete[] json_buffer;
    return 0;
}
    