WASI_SDK_PATH = /root/myFlow/wasi-sdk-29.0-x86_64-linux
CXX = $(WASI_SDK_PATH)/bin/clang++
CXXFLAGS = --target=wasm32-wasi -O3 -Wl,--allow-undefined -Wl,--export=malloc -Wl,--export=free

TARGETS = upload.wasm split.wasm transcode.wasm merge.wasm

all: $(TARGETS)

%.wasm: %.cpp
	$(CXX) $< -o $@ $(CXXFLAGS)

clean:
	rm -f $(TARGETS)
