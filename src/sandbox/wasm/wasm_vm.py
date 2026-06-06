import json
import logging
import tempfile
import time
import csv
import os
import couchdb
from wasmtime import *

# 兼容直接运行和作为模块导入
try:
    from .wasm_config import COUCHDB_URL
    from .global_shared_memory import get_global_shared_memory
except ImportError:
    from wasm_config import COUCHDB_URL
    from global_shared_memory import get_global_shared_memory


class WasmVM:
    """WasmVM 是对 Wasm 模块的封装，提供对 wasm 沙箱的操作接口"""

    @classmethod
    def create(cls, module_path: str):
        return cls(module_path)

    def __init__(self, module_path: str):
        self.module_path = module_path
        self.startup_latency = None
        self.img_name = None  # 添加img_name属性
        
        # 内存相关
        self.wasm_memory = None  # WASM 模块的线性内存（用于读取 WASM 内部的字符串和数据）
        self.global_shared_memory = None  
        
        # 初始化CouchDB连接用于保存WASM启动时延
        # try:
        #     self.couch = couchdb.Server(COUCHDB_URL)
        #     # 确保wasm_startup_latency数据库存在
        #     if 'wasm_startup_latency' not in self.couch:
        #         self.couch.create('wasm_startup_latency')
        # except Exception as e:
        #     logging.warning(f"[WASM CouchDB] Warning: Could not connect to CouchDB: {e}")
        #     self.couch = None

    def set_img_name(self, img_name: str):
        """设置img_name"""
        self.img_name = img_name

    def save_wasm_startup_latency(self, latency_ms, module_path, img_name=None):
        """保存WASM启动时延到CouchDB和CSV文件"""
        timestamp = time.time()
        # 保存到CSV文件
        self.save_to_csv(latency_ms, module_path, timestamp, img_name)
        
        # 保存到CouchDB
        if self.couch is None:
            return
            
        try:
            latency_db = self.couch['wasm_startup_latency']
            doc = {
                'module_path': module_path,
                'img_name': img_name or module_path.split('/')[-1],
                'startup_latency_ms': latency_ms,
                'timestamp': timestamp,
                'vm_type': 'wasmtime'
            }
            latency_db.save(doc)
        except Exception as e:
            logging.error(f"[WASM] Error saving startup latency: {e}")

    def save_to_csv(self, latency_ms, module_path, timestamp, img_name=None):
        """将WASM启动时延数据保存到文件"""
        try:
            # 创建results目录（如果不存在）
            results_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'results')
            os.makedirs(results_dir, exist_ok=True)
            
            csv_file = os.path.join(results_dir, 'wasm_startup_latency.csv')
            
            # 检查文件是否存在，如果不存在则创建并写入表头
            file_exists = os.path.isfile(csv_file)
            
            with open(csv_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                
                # 如果文件不存在，写入表头
                if not file_exists:
                    writer.writerow([
                        'timestamp', 'module_path', 'img_name', 'startup_latency_ms', 'vm_type'
                    ])
                
                # 写入数据
                writer.writerow([
                    timestamp, module_path, img_name or module_path.split('/')[-1], latency_ms, 'wasmtime'
                ])
            
        except Exception as e:
            logging.error(f"[WASM] Error saving CSV: {e}")

    def clear_metadata_keys(self, request_id=None):
        """
        清理元数据键（__input_keys__, __output_info__, runtime等），避免读取到上次执行的旧数据
        
        Args:
            request_id: 请求唯一标识，用于构造带命名空间的元数据 key
        """
        if request_id:
            # 带 request_id 的元数据键（并发场景）
            metadata_keys = [
                f'__input_keys__:{request_id}',
                f'__output_info__:{request_id}',
                f'runtime:{request_id}',
                '__request_id__'  # 也清理旧的 request_id
            ]
        else:
            # 无 request_id 的元数据键（向后兼容）
            metadata_keys = ['__input_keys__', '__output_info__', 'runtime']
        
        
        for key in metadata_keys:
            self.global_shared_memory.delete(key)

    def _create_py_read_func(self):
        """创建 py_read 宿主函数，供 WASM 调用"""
        
        def py_read(key_ptr: int, key_len: int) -> int:
            """
            从共享内存读取数据，并复制到 WASM 线性内存中
            """
            try:
                # 获取 WASM 模块导出的 malloc 函数
                # 注意：这需要 WASM 模块导出 malloc
                # exports 可以在 vm 初始化时缓存，这里为了简化直接获取
                exports = self.instance.exports(self.store)
                malloc_func = exports.get("malloc")
                if malloc_func is None:
                    logging.error("[py_read] malloc not exported by WASM module")
                    return 0

                # 1. 读取 Key Name
                if self.wasm_memory is None:
                    return 0
                memory_data = self.wasm_memory.data_ptr(self.store)
                
                # 读取固定长度的 key
                key_bytes = bytes(memory_data[key_ptr:key_ptr + key_len])
                try:
                    key = key_bytes.decode('utf-8')
                except Exception:
                    key = key_bytes

                # 2. 从共享内存获取数据
                value = self.global_shared_memory.read(key)
                if value is None or len(value) == 0:
                    return 0
                
                data_bytes = value if isinstance(value, bytes) else value.encode('utf-8')
                data_len = len(data_bytes)
                
                # 3. 在 WASM 堆上分配内存 ( +1 用于 null 结尾)
                # 调用 malloc(store, size) -> address
                wasm_addr = malloc_func(self.store, data_len + 1)
                if wasm_addr == 0:
                    logging.error(f"[py_read] malloc failed to allocate {data_len + 1} bytes")
                    return 0
                
                # 4. 写入数据
                # malloc 可能会导致内存增长，这会使之前的 memory_data 指针失效，所以必须重新获取 memory
                # (wasmtime-python 自动处理了 memory 对象的引用，但 safe write is needed)
                self.wasm_memory.write(self.store, data_bytes, wasm_addr)
                
                # 写入 null terminator（可选，但 C++ 处理方便）
                null_terminator = bytes([0])
                self.wasm_memory.write(self.store, null_terminator, wasm_addr + data_len)
                
                return wasm_addr
                
            except Exception as e:
                logging.error(f"[py_read] Error: {e}")
                import traceback
                traceback.print_exc()
                return 0
        
        return py_read
    
    def _create_py_write_func(self):
        """创建 py_write 宿主函数，供 WASM 调用"""
        def py_write(key_ptr: int, value_ptr: int, key_len: int, value_len: int):
            """
            向共享内存写入数据（纯 key-value 接口），使用指针+长度对读取内存

            Args:
                key_ptr: key 字符串在 WASM 内存中的地址
                value_ptr: value 数据在 WASM 内存中的地址
                key_len: key 的长度（字节数）
                value_len: value 的长度（字节数）

            Returns:
                None (void 函数)
            """
            try:
                # 从 WASM 模块的线性内存读取 key 和 value 字符串
                if self.wasm_memory is None:
                    logging.error("[py_write] WASM memory not initialized")
                    return
                memory_data = self.wasm_memory.data_ptr(self.store)
                memory_size = self.wasm_memory.data_len(self.store)

                # 检查范围
                if key_ptr < 0 or key_len < 0 or key_ptr + key_len > memory_size:
                    logging.error(f"[py_write] Key pointer/length out of bounds")
                    return
                if value_ptr < 0 or value_len < 0 or value_ptr + value_len > memory_size:
                    logging.error(f"[py_write] Value pointer/length out of bounds")
                    return

                key_bytes = bytes(memory_data[key_ptr:key_ptr + key_len])
                try:
                    key = key_bytes.decode('utf-8')
                except Exception:
                    key = key_bytes

                value_bytes = bytes(memory_data[value_ptr:value_ptr + value_len])

                self.global_shared_memory.write(key, value_bytes)
                    
            except Exception as e:
                logging.error(f"[py_write] Error: {e}")
        
        return py_write

    def _create_py_exec_func(self):
        """创建 py_exec 宿主函数，供 WASM 调用执行 shell 命令"""
        import subprocess
        def py_exec(cmd_ptr: int, cmd_len: int) -> int:
            try:
                if self.wasm_memory is None: return -1
                memory_data = self.wasm_memory.data_ptr(self.store)
                cmd_bytes = bytes(memory_data[cmd_ptr:cmd_ptr + cmd_len])
                cmd = cmd_bytes.decode('utf-8')
                logging.info(f"[py_exec] Executing: {cmd}")
                
                # Use subprocess to run the command
                ret = subprocess.run(cmd, shell=True, capture_output=True)
                
                if ret.returncode != 0:
                     logging.info(f"[py_exec] Stderr: {ret.stderr.decode('utf-8', errors='ignore')}")
                
                return ret.returncode
            except Exception as e:
                logging.error(f"[py_exec] Error: {e}")
                return -1
        return py_exec

    def init(self):
        """
        初始化 WASM 运行环境

        """
        self.config = WasiConfig()
        engine_config = Config()
        engine_config.wasm_threads = True
        engine_config.wasm_bulk_memory = True
        engine_config.wasm_reference_types = True

        self.linker = Linker(Engine(engine_config))
        self.linker.define_wasi()

        self.store = Store(self.linker.engine)
        
        # 始终注册 py_read 和 py_write 函数（即使不使用共享内存，也需要提供空实现）
        # py_read 接收 (key_ptr: i32, key_len: i32) 返回 i32 (data_ptr)
        py_read_func = Func(self.store, FuncType([ValType.i32(), ValType.i32()], [ValType.i32()]),
                           self._create_py_read_func())
        self.linker.define(self.store, "env", "py_read", py_read_func)

        # py_write 是 void 函数，不返回值
        # py_write 接收 (key_ptr: i32, value_ptr: i32, key_len: i32, value_len: i32) -> void
        py_write_func = Func(self.store, FuncType([ValType.i32(), ValType.i32(), ValType.i32(), ValType.i32()], []),
                            self._create_py_write_func())
        self.linker.define(self.store, "env", "py_write", py_write_func)

        # py_exec 接收 (cmd_ptr: i32, cmd_len: i32) -> i32 (return code)
        py_exec_func = Func(self.store, FuncType([ValType.i32(), ValType.i32()], [ValType.i32()]),
                            self._create_py_exec_func())
        self.linker.define(self.store, "env", "py_exec", py_exec_func)

        def emscripten_notify_memory_growth(index: int):
            """Emscripten 内存增长通知（空实现）"""
            pass
        
        self.linker.define_func(
            "env",
            "emscripten_notify_memory_growth",
            FuncType([ValType.i32()], []),
            emscripten_notify_memory_growth
        )
        
        
        self.global_shared_memory = get_global_shared_memory()
        self.global_shared_memory.get_or_create_memory()
            
    def run(self, args=None, preopen_dirs=None):
        """
        运行 Wasm 模块，并返回输出结果
        
        Args:
            args: 传递给 WASM 模块的命令行参数列表（例如 ['request_id']）
            preopen_dirs: 字典，映射宿主目录到 WASM 内部路径，例如 {'/host/path': '/wasm/path'}
            
        Returns:
            WASM 模块的输出结果（JSON 格式）
        """
        
        with tempfile.NamedTemporaryFile() as tmp:
            # 记录WASM启动开始时间
            start_time = time.perf_counter()
            
            # 创建 WasiConfig
            wasi_config = WasiConfig()
            wasi_config.stdout_file = tmp.name
            # also capture stderr so we can see runtime errors from the WASM module
            wasi_config.stderr_file = tmp.name
            
            # 设置命令行参数（如果提供）
            if args:
                wasi_config.argv = ["wasm_module"] + args  # 第一个参数是程序名

            # 挂载目录
            if preopen_dirs:
                for host_path, guest_path in preopen_dirs.items():
                    wasi_config.preopen_dir(host_path, guest_path)
            
            self.store.set_wasi(wasi_config)

            # 加载 wasm 模块
            module = Module.from_file(self.linker.engine, self.module_path)
            self.instance = self.linker.instantiate(self.store, module)
            
            # 获取 WASM 模块导出的线性内存
            self.wasm_memory = self.instance.exports(self.store).get("memory")
            if self.wasm_memory is None:
                raise RuntimeError("WASM module does not export 'memory'")

            # 计算启动时延
            end_time = time.perf_counter()
            startup_latency_ms = (end_time - start_time) * 1000
            self.startup_latency = startup_latency_ms
            
            # 保存启动时延
            # self.save_wasm_startup_latency(startup_latency_ms, self.module_path, self.img_name)
            
            # 打印简洁的状态信息
            print(f"[WASM] ⚡ Startup: {startup_latency_ms:.2f}ms | Status: Ready", flush=True)
            
            # 执行 _start 函数
            func = self.instance.exports(self.store).get("_start")
            if func is None:
                raise RuntimeError("Wasm module does not export '_start' function")

            try:
                start_time = time.perf_counter()
                func(self.store)  # type: ignore
                
            except Exception as e:
                # read and print WASM stdout/stderr to help debugging
                try:
                    tmp.seek(0)
                    output = tmp.read().decode(errors='ignore')
                    if output and output.strip():
                        print("\n" + "="*60, flush=True)
                        print("WASM Module Output:", flush=True)
                        print("="*60, flush=True)
                        print(output, flush=True)
                        print("="*60 + "\n", flush=True)
                except Exception:
                    pass

                error_msg = str(e)
                # 如果是正常退出（exit status 0），视为成功完成
                if "exit status 0" in error_msg:
                    print(f"[WASM] ✓ Execution completed (exit status 0)", flush=True)
                else:
                    print(f"[WASM] ✗ Error: {e}", flush=True)
                    raise
            end_time = time.perf_counter()
            excute_latency_ms = (end_time - start_time) * 1000
            print(f"[WASM] ✓ Execution {self.img_name} completed,time={excute_latency_ms}", flush=True)
            # 读取输出
            tmp.seek(0)
            output = tmp.read().decode(errors='ignore')
            if output and output.strip():
                print("\n" + "="*60, flush=True)
                print("WASM Module Output:", flush=True)
                print("="*60, flush=True)
                print(output, flush=True)
                print("="*60 + "\n", flush=True)
            
            # # 打印 WASM 的完整标准输出
            # if output and output.strip():
            #     print("\n" + "="*60, flush=True)
            #     print("WASM Module Output:", flush=True)
            #     print("="*60, flush=True)
            #     print(output, flush=True)
            #     print("="*60 + "\n", flush=True)
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    wasmvm = WasmVM.create("/root/myFlow/wasmmodules/demo/demo.wasm")
    wasmvm.init()
    # 为 demo.wasm 提供一个最小的测试请求上下文，避免模块因缺少 argv 而退出
    request_id = "test1"
    # 初始化全局共享内存并写入必要的键
    global_memory = get_global_shared_memory()
    global_memory.get_or_create_memory()
    # runtime（秒）、__input_keys__、__output_info__ 示例
    global_memory.write(f"runtime:{request_id}", b"0.01")
    global_memory.write(f"__input_keys__:{request_id}", b'["__dummy__"]')
    global_memory.write(f"__output_info__:{request_id}", b'{"out.txt": {"size": 1024}}')

    wasmvm.set_img_name("demo")
    wasmvm.run(args=[request_id])

    # 获取全局共享内存统计
    keys = global_memory.get_all_keys()
    logging.debug(f"keys: {keys}")
    
