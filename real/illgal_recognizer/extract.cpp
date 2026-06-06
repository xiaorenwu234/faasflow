#include <vector>
#include <string>
#include <fstream>
#include <streambuf>
#include "helper.h"

#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

int main() {
    char* image_name = read_input("image_name");
    if (!image_name) return 1;

    int w, h, c;
    unsigned char* img = stbi_load(image_name, &w, &h, &c, 1); // Load as grayscale
    if (!img) return 1;

    std::vector<unsigned char> img1(w*h);
    std::vector<unsigned char> img2(w*h);
    
    // Dilate
    for (int y=1; y<h-1; ++y) {
        for (int x=1; x<w-1; ++x) {
            unsigned char max_val = 0;
            for (int dy=-1; dy<=1; ++dy) {
                for (int dx=-1; dx<=1; ++dx) {
                    unsigned char val = img[(y+dy)*w + (x+dx)];
                    if (val > max_val) max_val = val;
                }
            }
            img1[y*w+x] = max_val;
        }
    }
    
    // Erode
    for (int y=1; y<h-1; ++y) {
        for (int x=1; x<w-1; ++x) {
            unsigned char min_val = 255;
            for (int dy=-1; dy<=1; ++dy) {
                for (int dx=-1; dx<=1; ++dx) {
                    unsigned char val = img1[(y+dy)*w + (x+dx)];
                    if (val < min_val) min_val = val;
                }
            }
            img2[y*w+x] = min_val;
        }
    }
    
    stbi_write_png("thres.png", w, h, 1, img2.data(), w);
    
    char cmd[] = "tesseract thres.png result";
    py_exec(cmd, strlen(cmd));
    
    std::ifstream t("result.txt");
    std::string str((std::istreambuf_iterator<char>(t)), std::istreambuf_iterator<char>());
    
    write_output("extracted_text", str.c_str());
    
    stbi_image_free(img);
    return 0;
}
