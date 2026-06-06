#include <vector>
#include <string>
#include "helper.h"

#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"
#define STB_IMAGE_WRITE_IMPLEMENTATION
#include "stb_image_write.h"

struct WriteContext {
    std::vector<char> buffer;
};

void write_func(void *context, void *data, int size) {
    WriteContext* ctx = (WriteContext*)context;
    ctx->buffer.insert(ctx->buffer.end(), (char*)data, (char*)data + size);
}

int main() {
    char* image_name = read_input("image_name");
    char* mosaic_prefix = read_input("output_prefix"); 
    // Fallback if not provided
    if (!mosaic_prefix) mosaic_prefix = "mosaic";
    
    if (!image_name) return 1;

    int w, h, c;
    unsigned char* img = stbi_load(image_name, &w, &h, &c, 3);
    if (!img) return 1;

    int mosaic_size = 16;
    for (int y = 0; y <= h - mosaic_size; y += mosaic_size) {
        for (int x = 0; x <= w - mosaic_size; x += mosaic_size) {
            unsigned char r = img[(y * w + x) * 3 + 0];
            unsigned char g = img[(y * w + x) * 3 + 1];
            unsigned char b = img[(y * w + x) * 3 + 2];
            
            for (int dy = 0; dy < mosaic_size; ++dy) {
                for (int dx = 0; dx < mosaic_size; ++dx) {
                    img[((y + dy) * w + (x + dx)) * 3 + 0] = r;
                    img[((y + dy) * w + (x + dx)) * 3 + 1] = g;
                    img[((y + dy) * w + (x + dx)) * 3 + 2] = b;
                }
            }
        }
    }

    char out_filename[256];
    snprintf(out_filename, sizeof(out_filename), "%s_%s", mosaic_prefix, image_name);
    
    WriteContext context;
    stbi_write_jpg_to_func(write_func, &context, w, h, 3, img, 90);

    write_output("mosaic_name", out_filename);
    py_write(out_filename, context.buffer.data(), strlen(out_filename), context.buffer.size());
    
    stbi_image_free(img);
    return 0;
}
