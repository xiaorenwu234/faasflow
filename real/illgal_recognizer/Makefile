WASI_SDK_PATH = /root/myFlow/wasi-sdk-29.0-x86_64-linux
CXX = $(WASI_SDK_PATH)/bin/clang++
# Include path for current dir for stb and wasi_nn.h
CXXFLAGS = --target=wasm32-wasi -O3 -fno-exceptions -Wl,--allow-undefined -Wl,--export=malloc -Wl,--export=free -I.

TARGETS = upload.wasm adult_detector.wasm violence_detector.wasm mosaic.wasm extract.wasm translate.wasm word_censor.wasm

all: $(TARGETS)

%.wasm: %.cpp
	$(CXX) $< -o $@ $(CXXFLAGS)

clean:
	rm -f $(TARGETS)
