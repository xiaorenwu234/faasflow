#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>
#include <fstream>
#include "helper.h"
#include "wasi_nn.h"

#define STB_IMAGE_IMPLEMENTATION
#include "stb_image.h"
#define STB_IMAGE_RESIZE_IMPLEMENTATION
#include "stb_image_resize2.h"

// Define helper function to minimize duplication (though in single file here)
int run_inference(const char* image_name, const char* model_path, float* output_score) {
    int w, h, c;
    unsigned char* img = stbi_load(image_name, &w, &h, &c, 3);
    if (!img) {
        printf("Error loading image: %s\n", image_name);
        return 1;
    }

    int target_w = 224;
    int target_h = 224;
    std::vector<unsigned char> resized_img(target_w * target_h * 3);
    stbir_resize_uint8_srgb(img, w, h, 0, resized_img.data(), target_w, target_h, 0, (stbir_pixel_layout)3);
    stbi_image_free(img);

    // Convert to float
    std::vector<float> input_tensor(target_w * target_h * 3);
    for (size_t i = 0; i < resized_img.size(); ++i) {
        input_tensor[i] = (float)resized_img[i];
    }
    
    // Load model
    std::ifstream file(model_path, std::ios::binary | std::ios::ate);
    if (!file) {
        printf("Error opening model file: %s\n", model_path);
        return 1;
    }
    std::streamsize size = file.tellg();
    file.seekg(0, std::ios::beg);
    std::vector<char> buffer(size);
    if (!file.read(buffer.data(), size)) {
         printf("Error reading model file\n");
         return 1;
    }

    wasi_nn_graph_builder_t gb;
    gb.buf = (uint8_t*)buffer.data();
    gb.size = (uint32_t)size;
    
    wasi_nn_graph_context_t graph;
    wasi_nn_error_t res = wasi_nn_load(&gb, 1, WASI_NN_GRAPH_ENCODING_TENSORFLOWLITE, WASI_NN_EXECUTION_TARGET_CPU, &graph);
    if (res != WASI_NN_SUCCESS) { printf("wasi_nn_load failed: %d\n", res); return 1; }

    wasi_nn_graph_context_t ctx;
    res = wasi_nn_init_execution_context(graph, &ctx);
    if (res != WASI_NN_SUCCESS) { printf("init_ctx failed: %d\n", res); return 1; }

    uint32_t dims[] = {1, 224, 224, 3};
    wasi_nn_tensor_t input;
    input.dimensions = dims;
    input.dimensions_len = 4;
    input.type = WASI_NN_TENSOR_TYPE_F32;
    input.data = (uint8_t*)input_tensor.data();
    input.data_len = input_tensor.size() * sizeof(float);
    
    res = wasi_nn_set_input(ctx, 0, &input);
    if (res != WASI_NN_SUCCESS) { printf("set_input failed: %d\n", res); return 1; }
    
    res = wasi_nn_compute(ctx);
    if (res != WASI_NN_SUCCESS) { printf("compute failed: %d\n", res); return 1; }

    float output_val[10]; // assuming small output
    uint32_t out_size = 0;
    res = wasi_nn_get_output(ctx, 0, (uint8_t*)output_val, sizeof(output_val), &out_size);
    if (res != WASI_NN_SUCCESS) { printf("get_output failed: %d\n", res); return 1; }
    
    *output_score = output_val[0];
    return 0;
}

int main() {
    char* image_name = read_input("image_name");
    if (!image_name) {
        // Fallback for testing?
        // image_name = "test.jpg";
        return 1;
    }

    float score = 0.0f;
    if (run_inference(image_name, "adult_model.tflite", &score) != 0) {
        return 1;
    }

    char score_str[64];
    snprintf(score_str, sizeof(score_str), "%f", score);
    write_output("adult_value", score_str);

    if (score > 0.95f) {
        write_output("illegal_flag", "True");
        write_output("illegal_reason", "illegal: Adult elements detected in the image!");
    } else {
        // write_output("illegal_flag", "False"); // Maybe? Python code didn't set False branch explicitly
    }

    return 0;
}
