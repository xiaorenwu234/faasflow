#include <iostream>
#include <fstream>
#include <string>
#include <vector>
#include <string.h>
#include "helper.h"

int main() {
    char* text = read_input("translated_text");
    if (!text) return 1;
    
    std::string content(text);
    
    std::ifstream file("spooky_keywords");
    std::string line;
    int count = 0;
    if (file) {
        while (std::getline(file, line)) {
            // Trim line endings usually
            if (!line.empty() && line[line.length()-1] == '\n') line.erase(line.length()-1);
            if (!line.empty() && line[line.length()-1] == '\r') line.erase(line.length()-1);
            
            if (line.empty()) continue;
            if (content.find(line) != std::string::npos) {
                count++;
            }
        }
    }
    
    char count_str[32];
    sprintf(count_str, "%d", count);
    write_output("filter_count", count_str);
    
    if (count >= 1) {
        write_output("illegal_flag", "True");
        write_output("illegal_reason", "illegal: Spooky words detected in the image!");
    } else {
        write_output("illegal_flag", "False");
    }
    
    return 0;
}
