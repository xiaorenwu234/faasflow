import gevent
import docker
import os
import logging
from function_info import parse
from port_controller import PortController
from function import Function

repack_clean_interval = 5.000  # repack and clean every 5 seconds
dispatch_interval = 0.005  # 200 qps at most


# the class for scheduling functions' inter-operations
class FunctionManager:
    """FunctionManager 用来管理所有 func 的触发请求"""

    def __init__(self, function_info_path, min_port):
        self.function_infos = parse(function_info_path)

        self.port_controller = PortController(min_port, min_port + 4999)
        self.client = docker.from_env()  # docker 的 client

        self.functions = {
            x.function_name: Function(self.client, x, self.port_controller)
            for x in self.function_infos
        }

        self.init()

    def init(self):
        """初始化 FunctionManager，设置周期性清理容器和周期性任务下发的循环"""
        print("Clearing previous containers.")
        os.system("docker rm -f $(docker ps -aq --filter label=workflow)")

        gevent.spawn_later(repack_clean_interval, self._clean_loop)
        gevent.spawn_later(dispatch_interval, self._dispatch_loop)

    def _clean_loop(self):
        """周期性清理容器的循环"""
        gevent.spawn_later(repack_clean_interval, self._clean_loop)
        for function in self.functions.values():
            gevent.spawn(function.repack_and_clean)

    def _dispatch_loop(self):
        """周期性下发任务的循环"""
        gevent.spawn_later(dispatch_interval, self._dispatch_loop)
        for function in self.functions.values():
            gevent.spawn(function.dispatch_request)

    def run(
        self,
        function_name: str,
        request_id: str,
        runtime: float,
        input,
        output,
        to: str,
        keys,
        cold_start: bool,
        sandbox_type: str,
    ):
        """运行指定的 func"""
        # print('run', function_name, request_id, runtime, input, output, to, keys)
        if function_name not in self.functions:
            # 提供更详细的错误信息
            available_functions = list(self.functions.keys())
            error_msg = (
                f"Function '{function_name}' not found!\n"
                f"Available functions ({len(available_functions)}): {available_functions[:10]}\n"
                f"Requested sandbox type: {sandbox_type}"
            )
            logging.info(f"[FunctionManager] {error_msg}")
            raise Exception(error_msg)
        return self.functions[function_name].send_request(
            request_id, runtime, input, output, to, keys, cold_start, sandbox_type
        )
