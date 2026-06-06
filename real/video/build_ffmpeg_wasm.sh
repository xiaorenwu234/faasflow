#!/bin/bash
set -e

# 配置 WASI-SDK 路径
export WASI_SDK_PATH=/root/myFlow/wasi-sdk-29.0-x86_64-linux
export SYSROOT=$WASI_SDK_PATH/share/wasi-sysroot
export CC="$WASI_SDK_PATH/bin/clang"
export CXX="$WASI_SDK_PATH/bin/clang++"
export AR="$WASI_SDK_PATH/bin/llvm-ar"
export NM="$WASI_SDK_PATH/bin/llvm-nm"
export RANLIB="$WASI_SDK_PATH/bin/llvm-ranlib"

# 编译参数
# -O3: 优化速度
# -Wl,-z,stack-size=...: 增加栈大小防止溢出 (FFmpeg 栈深较深)
# --sysroot: 指定头文件和库路径
export CFLAGS="--sysroot=$SYSROOT -O3 -D_WASI_EMULATED_MMAN -D_WASI_EMULATED_PROCESS_CLOCKS -D_WASI_EMULATED_SIGNAL -D_XOPEN_SOURCE=700 -D_GNU_SOURCE"
export LDFLAGS="--sysroot=$SYSROOT -Wl,-z,stack-size=10485760 -Wl,--allow-undefined -lwasi-emulated-mman -lwasi-emulated-process-clocks -lwasi-emulated-signal" 

echo ">>> Cloning FFmpeg 4.4..."
if [ ! -d "ffmpeg-sources" ]; then
    git clone --depth 1 -b release/4.4 https://github.com/FFmpeg/FFmpeg.git ffmpeg-sources
fi

mkdir -p ffmpeg-build
cd ffmpeg-sources

echo ">>> Configuring FFmpeg for WASI..."
# 关键配置说明:
# --target-os=none: 告诉 configure 不要检测标准 OS
# --arch=wasm32: 目标架构
# --disable-pthreads/os2threads/w32threads: WASI 目前对线程支持有限，单线程构建最稳
# --disable-asm/x86asm/inline-asm: 关闭所有汇编优化，因为 WASM 没有 x86 寄存器
# --disable-network: WASI (preview1) 只有实验性 socket 支持，通常关闭
# --enable-cross-compile: 交叉编译模式
# --disable-zlib: 除非先编译 zlib-wasm，否则关闭以减少麻烦
./configure \
    --prefix=$PWD/../ffmpeg-build \
    --target-os=none \
    --arch=wasm32 \
    --enable-cross-compile \
    --cc="$CC" \
    --cxx="$CXX" \
    --ar="$AR" \
    --nm="$NM" \
    --ranlib="$RANLIB" \
    --extra-cflags="$CFLAGS" \
    --extra-ldflags="$LDFLAGS" \
    --disable-x86asm \
    --disable-inline-asm \
    --disable-stripping \
    --disable-programs \
    --disable-doc \
    --disable-zlib \
    --disable-pthreads \
    --disable-w32threads \
    --disable-os2threads \
    --disable-network \
    --disable-debug \
    --enable-ffmpeg \
    --enable-ffprobe \
    --disable-ffplay \
    --enable-protocol=file \
    --enable-lto \
    --enable-pic \
    --enable-small \
    --disable-everything \
    --enable-decoder=h264 \
    --enable-decoder=aac \
    --enable-decoder=mpeg4 \
    --enable-encoder=aac \
    --enable-encoder=mpeg4 \
    --disable-libx264 \
    --enable-muxer=mp4 \
    --enable-muxer=avi \
    --enable-muxer=segment \
    --enable-demuxer=mov \
    --enable-demuxer=avi \
    --enable-demuxer=h264 \
    --enable-protocol=file \
    --enable-filter=scale \
    --enable-parser=h264 \
    --enable-parser=aac

# 注意：上面我使用了 --disable-everything 然后手动开启了 minimal set
# 这样做是为了加快编译速度，因为完整编译 FFmpeg 去 WASM 可能因为某些生僻组件报错。
# 开启了: h264/aac/mpeg4 解码, aac/mpeg4 编码, mpeg4/avi/segment 封装
# libx264 编码器默认依赖外部库，如果系统没提供 libx264.a (wasm版)，这里 configure 会失败。
# 为了保险，我先尝试 disable libx264 编码器，使用 mpeg4 编码器代替 (benchmark/video 用的是 copy 或 transcode)
# Transcode 步骤通常转码为 avi，我们可以用 mpeg4 视频编码。

echo ">>> Building FFmpeg (Run make)..."
make -j$(nproc)
make install

echo ">>> Done. Artifacts in ffmpeg-build/bin/"
