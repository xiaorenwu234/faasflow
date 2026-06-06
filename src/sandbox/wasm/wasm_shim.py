import time
import couchdb
import os
import logging
import sys

# WASM 日志格式：不显示时间，只显示级别和消息（避免与主日志冲突）
# 注意：只在第一次导入时配置
if not logging.getLogger().hasHandlers():
    logging.basicConfig(
        level=logging.WARNING,  # 默认只显示WARNING以上的日志
        format='[%(levelname)s] %(message)s',
        stream=sys.stdout
    )

# 兼容直接运行和作为模块导入
try:
    from .wasm_config import COUCHDB_URL
    from .wasm_vm import WasmVM
    from .global_shared_memory import GlobalSharedMemory
    from .Store import Store
except ImportError:
    from wasm_config import COUCHDB_URL
    from wasm_vm import WasmVM
    from global_shared_memory import GlobalSharedMemory
    from Store import Store

couchdb_url = COUCHDB_URL
try:
    db_server = couchdb.Server(couchdb_url)
    latency_db = db_server["workflow_latency"]
except Exception as e:
    logging.warning(f"Could not connect to CouchDB at {couchdb_url}: {e}")
    db_server = None
    latency_db = None

# 使用全局共享内存替代 Redis
global_shared_memory = GlobalSharedMemory()


class WasmShim:
    @classmethod
    def create(cls, module_path: str, img_name: str = None):
        """
        创建 WasmShim 实例
        
        Args:
            module_path: WASM 模块路径
            img_name: 镜像名称
        """
        wasmvm = WasmVM.create(module_path)
        return cls(wasmvm, img_name)

    def __init__(self, wasmvm: WasmVM, img_name: str = None):
        self.wasmvm = wasmvm
        self.img_name = img_name or wasmvm.module_path.split('/')[-1]  # 如果没有提供img_name，使用模块文件名

    def init(self, workflow: str, function: str):
        self.workflow = workflow
        self.function = function
        self.global_shared_memory = global_shared_memory

        # 将img_name传递给WasmVM
        self.wasmvm.set_img_name(self.img_name)
        
        self.wasmvm.init()

    def handle_transcode(self, data):
        import os
        
        request_id = data["request_id"]
        runtime = data["runtime"]
        input = data["input"]
        output = data["output"]
        to = data["to"]
        keys = data["keys"]
        
        logging.info(f"Handling Transcode Request: {request_id}")
        
        store = Store(
            self.workflow,
            self.function,
            request_id,
            input,
            output,
            to,
            keys,
            runtime,
            db_server,
            self.global_shared_memory,
        )
        
        input_data = store.fetch(store.input.keys())
        
        video_path = None
        for k, v in input_data.items():
            if isinstance(v, str) and (v.endswith('.mp4') or v.endswith('.avi') or v.endswith('.mov')):
                 video_path = v
                 break
        
        if not video_path:
             for k, v in input_data.items():
                  if "video" in k and isinstance(v, str):
                       video_path = v
                       break
        
        if not video_path:
             logging.error("No video input found")
             return {}

        # Setup paths
        work_dir = f"/tmp/wasm_transcode_{request_id}"
        os.makedirs(work_dir, exist_ok=True)
        
        abs_video_path = os.path.abspath(video_path)
        input_dir = os.path.dirname(abs_video_path) 
        input_filename = os.path.basename(abs_video_path)
        
        output_filename = f"transcoded_{os.path.splitext(input_filename)[0]}.avi"
        
        guest_input = f"/input/{input_filename}"
        guest_output = f"/output/{output_filename}"
        
        # Don't include program name in args, as WasmVM prepends one (argv[0])
        # Specify codecs explicity since we have a minimal build
        args = ["-y", "-i", guest_input, "-c:v", "mpeg4", "-c:a", "aac", guest_output]
        
        preopen_dirs = {
            input_dir: "/input",
            work_dir: "/output"
        }
        
        logging.info(f"Running WASM ffmpeg: {args}")
        try:
            self.wasmvm.run(args=args, preopen_dirs=preopen_dirs)
        except Exception as e:
            logging.error(f"WASM Run failed: {e}")
        
        host_output_path = os.path.join(work_dir, output_filename)
        res = {}
        if os.path.exists(host_output_path):
             for k in store.output.keys():
                  res[k] = host_output_path
             store.put(res, store.output)
        
        return res

    def send_request(self, data={}):
        if self.img_name == "transcode":
             return self.handle_transcode(data)

        request_id = data["request_id"]
        runtime = data["runtime"]
        input = data["input"]
        output = data["output"]
        to = data["to"]
        keys = data["keys"]
        
        # 创建日志前缀,便于在并发场景下追踪
        log_prefix = f"[Shim:{self.function}]"

        store = Store(
            self.workflow,
            self.function,
            request_id,
            input,
            output,
            to,
            keys,
            runtime,
            db_server,
            global_shared_memory,  # 使用全局共享内存替代 Redis
        )

        # fetch 输入数据到本地
        input_data = store.fetch(store.input.keys())
        
        # 统计有效输入（不打印）
        valid_inputs = {k: v for k, v in input_data.items() if v != "no attachment"}
        
        # 将 runtime 写入共享内存（方便 WASM 读取）
        # 使用 img_name 作为唯一标识，避免并发冲突
        import json
        runtime_str = str(runtime)
        runtime_key = f"runtime:{self.img_name}"
        self.global_shared_memory.write(runtime_key, runtime_str.encode('utf-8'))

        # 将输入键列表写入共享内存（让 WASM 知道有哪些输入）
        input_keys_list = list(input_data.keys())
        input_keys_json = json.dumps(input_keys_list)
        input_keys_key = f"__input_keys__:{self.img_name}"
        self.global_shared_memory.write(input_keys_key, input_keys_json.encode('utf-8'))

        # 将输出键列表和大小信息写入共享内存（让 WASM 知道需要生成哪些输出）
        output_info = {}
        for k, v in store.output.items():
            output_info[k] = v
        output_info_json = json.dumps(output_info)
        output_info_key = f"__output_info__:{self.img_name}"
        self.global_shared_memory.write(output_info_key, output_info_json.encode('utf-8'))

        # 将输入数据写入共享内存
        written_count = 0
        for key, value in input_data.items():
            if isinstance(value, bytes):
                success = self.global_shared_memory.write(key, value)
                if success:
                    written_count += 1
            elif isinstance(value, str):
                if value == "no attachment":
                    continue  # 跳过无效数据
                success = self.global_shared_memory.write(key, value.encode('utf-8'))
                if success:
                    written_count += 1
            else:
                # 对于其他类型，转换为字符串
                json_str = json.dumps(value)
                success = self.global_shared_memory.write(key, json_str.encode('utf-8'))
                if success:
                    written_count += 1

        # 运行，并记录运行时间
        # 将 img_name 作为命令行参数传递给 WASM
        start = time.time()
        self.wasmvm.run(args=[self.img_name])
        end = time.time()
        
        # # 读取输出数据 - 只读取预期的输出key
        # output_data = {}
        # missing_outputs = []
        
        # for key in store.output.keys():
        #     value = self.global_shared_memory.read(key)
        #     if value:
        #         output_data[key] = value
        #     else:
        #         missing_outputs.append(key)
        
        # # 只在出现异常情况时记录为 WARNING
        # if missing_outputs:
        #     logging.warning(f"{log_prefix} ⚠️  Missing: {missing_outputs}")
        #     # 显示共享内存中实际存在的非元数据key，帮助调试
        #     from .global_shared_memory import GlobalSharedMemory
        #     gsm = GlobalSharedMemory()
        #     manager = gsm.get_memory_manager()
        #     if manager:
        #         all_keys = manager.get_all_keys()
        #         actual_data_keys = [k for k in all_keys if not k.startswith('__') and k not in ['runtime', 'size']]
        #         if actual_data_keys:
        #             # 不打印实际内存键，避免泄露和噪音
        #             pass
        
        # if len(output_data) != len(store.output):
        #     logging.warning(f"{log_prefix} ⚠️  Outputs: {len(output_data)}/{len(store.output)}")

        # # 打印简洁的执行总结（作为 WARNING 级别以便在默认配置中可见）
        # logging.warning(f"{log_prefix} ✓ {end - start:.3f}s | In:{len(valid_inputs)} Out:{len(output_data)}")
        
        # 执行完成后，清理本次的元数据（释放内存）
        self.wasmvm.clear_metadata_keys(self.img_name)

        res = {
            "start_time": start,
            "end_time": end,
            "duration": end - start,
            "inp": data,
        }

        return res


if __name__ == "__main__":
    wasmshim = WasmShim.create("/Users/jeffery/Desktop/remote/wasmmodules/demo/1.wasm")

    wasmshim.init(
        workflow="cycles",
        function="cycles_cycles_fertilizer_increase_output_parser_00000026",
    )

    data = {
        "request_id": "6ebe1028-142a-466f-96a1-9ed055505ecb",
        "runtime": 1,
        "input": {
            "78306b13-2c69-484d-83ac-a1f210c04150.soil": {
                "size": 739,
                "function": "INPUT",
                "parameter": "78306b13-2c69-484d-83ac-a1f210c04150.soil",
                "type": "pass",
            },
            "023b1a6a-7c6f-4f7d-9bd3-ad01bef0d39d.weather": {
                "size": 466956,
                "function": "INPUT",
                "parameter": "023b1a6a-7c6f-4f7d-9bd3-ad01bef0d39d.weather",
                "type": "pass",
            },
            "cb1a1882-91de-4255-bc3a-1efe85b3ea71.operation": {
                "size": 1805,
                "function": "INPUT",
                "parameter": "cb1a1882-91de-4255-bc3a-1efe85b3ea71.operation",
                "type": "pass",
            },
            "36a22418-84c2-4a5b-8b93-de7a9399377c.ctrl": {
                "size": 766,
                "function": "INPUT",
                "parameter": "36a22418-84c2-4a5b-8b93-de7a9399377c.ctrl",
                "type": "pass",
            },
            "fe07870c-9ae8-4814-9d06-41ea063fde43cycles_exe": {
                "size": 694648,
                "function": "INPUT",
                "parameter": "fe07870c-9ae8-4814-9d06-41ea063fde43cycles_exe",
                "type": "pass",
            },
            "20862b8f-e030-4f8a-b934-4459fea498c3.crop": {
                "size": 14434,
                "function": "INPUT",
                "parameter": "20862b8f-e030-4f8a-b934-4459fea498c3.crop",
                "type": "pass",
            },
        },
        "output": {
            "cf8b88af-6264-4b92-bc39-896550387049.dat": {
                "size": 18086749,
                "type": "normal",
            },
            "492eb980-2047-4a73-9fcc-7c4d89f34413.csv": {"size": 832, "type": "normal"},
            "80e8aafe-9115-4460-9ce6-2cb234d6eefa.zip": {
                "size": 14932674,
                "type": "normal",
            },
        },
        "to": "DB+MEM",
        "keys": {},
    }

    res = wasmshim.send_request(data)
    print(res)
