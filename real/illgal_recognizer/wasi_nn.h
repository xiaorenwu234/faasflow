#ifndef WASI_NN_H
#define WASI_NN_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef uint32_t wasi_nn_graph_context_t;
typedef uint32_t wasi_nn_tensor_type_t;
typedef uint32_t wasi_nn_error_t;
typedef uint32_t wasi_nn_execution_target_t;
typedef uint32_t wasi_nn_graph_encoding_t;

#define WASI_NN_SUCCESS 0
#define WASI_NN_INVALID_ARGUMENT 1
#define WASI_NN_INVALID_ENCODING 2
#define WASI_NN_MEMORY_ACCESS_ERROR 3
#define WASI_NN_RUNTIME_ERROR 4
#define WASI_NN_TOO_LARGE 5
#define WASI_NN_NOT_FOUND 6

// Definitions for basic types
// Tensor type
#define WASI_NN_TENSOR_TYPE_F16 0
#define WASI_NN_TENSOR_TYPE_F32 1
#define WASI_NN_TENSOR_TYPE_U8 2
#define WASI_NN_TENSOR_TYPE_I32 3

// Execution target
#define WASI_NN_EXECUTION_TARGET_CPU 0
#define WASI_NN_EXECUTION_TARGET_GPU 1
#define WASI_NN_EXECUTION_TARGET_TPU 2

// Graph encoding
#define WASI_NN_GRAPH_ENCODING_OPENVINO 0
#define WASI_NN_GRAPH_ENCODING_ONNX 1
#define WASI_NN_GRAPH_ENCODING_TENSORFLOW 2
#define WASI_NN_GRAPH_ENCODING_PYTORCH 3
#define WASI_NN_GRAPH_ENCODING_TENSORFLOWLITE 4

typedef struct {
    uint8_t *buf;
    uint32_t size;
} wasi_nn_graph_builder_t;

wasi_nn_error_t wasi_nn_load(
    wasi_nn_graph_builder_t *builder,
    uint32_t builder_len,
    wasi_nn_graph_encoding_t encoding,
    wasi_nn_execution_target_t target,
    wasi_nn_graph_context_t *graph
);

wasi_nn_error_t wasi_nn_init_execution_context(
    wasi_nn_graph_context_t graph,
    wasi_nn_graph_context_t *context
);

typedef struct {
    uint32_t *dimensions;
    uint32_t dimensions_len;
    wasi_nn_tensor_type_t type;
    uint8_t *data;
    uint32_t data_len;
} wasi_nn_tensor_t;

wasi_nn_error_t wasi_nn_set_input(
    wasi_nn_graph_context_t context,
    uint32_t index,
    const wasi_nn_tensor_t *tensor
);

wasi_nn_error_t wasi_nn_compute(
    wasi_nn_graph_context_t context
);

wasi_nn_error_t wasi_nn_get_output(
    wasi_nn_graph_context_t context,
    uint32_t index,
    uint8_t *out_buffer,
    uint32_t out_buffer_max_size,
    uint32_t *out_buffer_size
);

#ifdef __cplusplus
}
#endif

#endif
