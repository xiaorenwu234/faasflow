import sys
import os
import logging
import time
import math
from typing import List
from docker import DockerClient
from gevent import event
from gevent.lock import BoundedSemaphore

from function_info import FunctionInfo
from port_controller import PortController

sys.path.append("../../config")
import config

sys.path.append("../sandbox")
from container.container_shim import ContainerShim
from wasm.wasm_shim import WasmShim
from sandbox_type import SandboxType


class RequestInfo:
    """定义一次 func 运行的请求信息"""

    def __init__(
        self,
        request_id: str,
        data,
        cold_start: bool = False,
        sandbox: str = "container",
    ):
        self.request_id = request_id
        self.data = data
        self.cold_start = cold_start
        self.sandbox_type = sandbox
        self.result = event.AsyncResult()
        self.arrival = time.time()


class Function:
    """Function 用来管理一个具体 func 的执行请求"""

    def __init__(
        self,
        client: DockerClient,
        function_info: FunctionInfo,
        port_controller: PortController,
    ):
        self.client = client
        self.info = function_info
        self.port_controller = port_controller

        self.rq: List[RequestInfo] = []  # request queue，请求队列，保存待处理的请求

        # sandbox pool
        self.num_exec: int = 0  # 正在运行的容器数量
        self.sandbox_pool: List[ContainerShim] = (
            []
        )  # 闲置沙箱池，可以用来运行当前 func 的预热沙箱（正在运行的沙箱必不在沙箱池内）
        self.b = BoundedSemaphore()  # 对 sandbox_pool 的访问加锁

    # put the request into request queue
    def send_request(
        self,
        request_id: str,
        runtime: float,
        input,
        output,
        to: str,
        keys,
        cold_start: bool,
        sandbox_type: str,
    ):
        """将 func 运行请求放入 request queue"""
        data = {
            "request_id": request_id,
            "runtime": runtime,
            "input": input,
            "output": output,
            "to": to,
            "keys": keys,
        }
        req = RequestInfo(request_id, data, cold_start, sandbox_type)
        self.rq.append(req)
        res = req.result.get()
        return res

    # receive a request from upper layer
    def dispatch_request(self):
        """分发请求，取出 self.rq 队首的请求并分发给容器执行"""

        # 没有请求时不进行处理
        if len(self.rq) == 0:
            return

        req = self.rq.pop(0)

        # 从沙箱池中获取一个沙箱
        sandbox = self.get_warm_sandbox()

        # 若没有可用的沙箱，则创建一个新的沙箱
        while sandbox is None:
            sandbox = self.create_sandbox(req.sandbox_type)

        # 将请求下发给沙箱，正式运行 func
        logging.info(
            "send request to: %s of: %s, rq len: %d",
            self.info.function_name,
            req.request_id,
            len(self.rq),
        )
        res = sandbox.send_request(req.data)
        req.result.set(res)

        if not req.cold_start:  # 若允许热启动，则尝试将沙箱放入沙箱池
            if req.sandbox_type == SandboxType.WASM:  # 若是 Wasm 沙箱，则不放入沙箱池
                return

            self.put_sandbox(sandbox)

        else:  # 否则删除沙箱
            self.remove_sandbox(sandbox)

    def get_warm_sandbox(self):
        """从沙箱池中获取一个可用的沙箱"""
        res = None

        self.b.acquire()
        if len(self.sandbox_pool) != 0:
            logging.info(
                "get sandbox from pool of function: %s, pool size: %d",
                self.info.function_name,
                len(self.sandbox_pool),
            )
            res = self.sandbox_pool.pop(-1)
            self.num_exec += 1
        self.b.release()

        return res

    def create_sandbox(self, sandbox_type: str):
        """创建一个新沙箱"""

        self.b.acquire()  # critical: missing lock may cause infinite container creation under high concurrency scenario
        # 超过最大沙箱数时不创建新沙箱
        if self.num_exec + len(self.sandbox_pool) > self.info.max_sandboxes:
            logging.info("hit sandbox limit, function: %s", self.info.function_name)
            return None
        self.num_exec += 1
        self.b.release()

        logging.info("create sandbox of function: %s", self.info.function_name)
        try:
            # 根据沙箱类型创建沙箱
            if sandbox_type == SandboxType.CONTAINER.value:
                sandbox = ContainerShim.create(
                    self.client, self.info.img_name, self.port_controller.get(), "exec"
                )
            elif sandbox_type == SandboxType.WASM.value:
                # Dynamic WASM path selection
                workflow_modules = config.WASM_MODULE_PATHS.get(self.info.workflow_name, {})
                wasm_module_path = workflow_modules.get(self.info.function_name)
                
                if not wasm_module_path:
                    # Fallback to demo if not found (or raise error)
                    logging.error(f"WASM module not found for {self.info.workflow_name}/{self.info.function_name}")

                sandbox = WasmShim.create(
                    wasm_module_path,
                    self.info.function_name
                )
            else:
                logging.error(f"Unknown sandbox_type: {sandbox_type}")
                self.num_exec -= 1
                return None

        except Exception as e:
            logging.error(f"Error creating sandbox: {e}")
            self.num_exec -= 1
            return None

        self.init_sandbox(sandbox)

        return sandbox

    def put_sandbox(self, sandbox):
        """将容器放入容器池"""
        self.b.acquire()
        self.sandbox_pool.append(sandbox)
        self.num_exec -= 1
        self.b.release()

    def remove_sandbox(self, sandbox: ContainerShim | WasmShim):
        """删除沙箱"""

        self.num_exec -= 1

        # Wasm 沙箱运行后一定销毁，不需要额外删除
        if isinstance(sandbox, WasmShim):
            return

        logging.info(
            "remove sandbox: %s, pool size: %d",
            self.info.function_name,
            len(self.sandbox_pool),
        )

        sandbox.destroy()
        self.port_controller.put(sandbox.port)

    def init_sandbox(self, sandbox: ContainerShim | WasmShim):
        """初始化沙箱"""
        sandbox.init(self.info.workflow_name, self.info.function_name)

    def _get_wasm_module_path(self, function_name: str) -> str:
        """根据函数名获取对应的WASM模块路径"""
        import sys
        import os
        
        # 添加config路径
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 
            "config"
        )
        if config_path not in sys.path:
            sys.path.append(config_path)
        
        import config
        
        # 从配置中获取工作流名称
        workflow_name = self.info.workflow_name
        
        # 查找WASM模块路径
        if workflow_name in config.WASM_MODULE_PATHS:
            workflow_modules = config.WASM_MODULE_PATHS[workflow_name]
            
            # 尝试多种匹配方式
            # 1. 直接匹配函数名
            if function_name in workflow_modules:
                return workflow_modules[function_name]
            
            # 2. 尝试从完整函数名中提取基础名称 (例如: "wordcount_start" -> "start")
            for key in workflow_modules:
                if function_name.endswith(key) or function_name.startswith(key):
                    return workflow_modules[key]
            
            # 3. 尝试使用img_name匹配
            img_name = self.info.img_name
            if img_name in workflow_modules:
                return workflow_modules[img_name]
            
            # 4. 从img_name中提取基础名称 (例如: "wc_start" -> "start")
            for key in workflow_modules:
                if key in img_name or img_name.endswith(key):
                    return workflow_modules[key]
        
        # 如果找不到，抛出异常
        raise ValueError(
            f"Cannot find WASM module path for function '{function_name}' "
            f"in workflow '{workflow_name}'. "
            f"Please check config.WASM_MODULE_PATHS configuration."
        )

    def repack_and_clean(self):
        """定期清理和回收沙箱池中的过期沙箱"""
        # find the old containers
        old_container: List[ContainerShim] = []
        self.b.acquire()
        self.sandbox_pool = clean_pool(self.sandbox_pool, exec_lifetime, old_container)
        self.b.release()

        # time consuming work is put here
        for c in old_container:
            self.remove_sandbox(c)


def favg(a):
    return math.fsum(a) / len(a)


# life time of three different kinds of containers
exec_lifetime = 600


# the pool list is in order:
# - at the tail is the hottest containers (most recently used)
# - at the head is the coldest containers (least recently used)
def clean_pool(
    pool: List[ContainerShim], lifetime: float, old_container: List[ContainerShim]
):
    """清理容器池中的运行时间超过 lifetime 的容器"""
    cur_time = time.time()
    idx = -1
    for i, c in enumerate(pool):
        if cur_time - c.lasttime < lifetime:
            idx = i
            break
    # all containers in pool are old, or the pool is empty
    if idx < 0:
        idx = len(pool)
    old_container.extend(pool[:idx])
    return pool[idx:]
