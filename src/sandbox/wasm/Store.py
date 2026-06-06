import json
import os
import threading
import time

import couchdb


class Store:
    """FaaSStore 用来封装自适应的存储"""

    def __init__(
        self,
        workflow_name: str,
        function_name: str,
        request_id: str,
        input,
        output,
        to: str,
        keys,
        runtime: float,
        db_server: couchdb.Server,
        shared_memory,  # 全局共享内存实例，替代 Redis
    ):
        # to: where to store for outputs
        # keys: foreach key (split_key) specified by workflow_manager
        self.db = db_server["results"]
        self.latency_db = db_server["workflow_latency"]
        self.log_db = db_server["log"]
        self.shared_memory = shared_memory  # 使用共享内存替代 Redis
        self.fetch_dict = {}  # 存放 fetch 到的结果
        self.put_dict = {}  # 存放待 put 的数据
        self.workflow_name = workflow_name
        self.function_name = function_name
        self.request_id = request_id
        self.input = input
        self.output = output
        self.to = to
        self.keys = keys
        self.runtime = runtime

    def fetch_from_mem(self, k: str, mem_key: str, content_type: str):
        """从共享内存中获取数据"""
        if content_type == "application/json":
            mem_value = self.shared_memory.read(mem_key)
            if mem_value:
                mem_value_str = mem_value.decode()
                self.log_db.save(
                    {
                        "request_id": self.request_id,
                        "workflow": self.workflow_name,
                        "function": self.function_name,
                        "key": k,
                        "action": "GET",
                        "size": len(mem_value_str),
                    }
                )
                self.fetch_dict[k] = json.loads(mem_value_str)
            else:
                self.fetch_dict[k] = "no attachment"
        else:
            mem_value = self.shared_memory.read(mem_key)
            if mem_value:
                self.fetch_dict[k] = mem_value
                self.log_db.save(
                    {
                        "request_id": self.request_id,
                        "workflow": self.workflow_name,
                        "function": self.function_name,
                        "key": k,
                        "action": "GET",
                        "size": len(self.fetch_dict[k]),
                    }
                )
            else:
                self.fetch_dict[k] = "no attachment"

    def fetch_from_db(self, k: str, param: str):
        """从 CouchDB 中获取数据"""
        f = self.db.get_attachment(
            self.request_id, filename=param, default="no attachment"
        )
        if f != "no attachment":
            self.fetch_dict[k] = f.read()  # type: ignore
            self.log_db.save(
                {
                    "request_id": self.request_id,
                    "workflow": self.workflow_name,
                    "function": self.function_name,
                    "key": k,
                    "action": "GET",
                    "size": len(self.fetch_dict[k]),
                }
            )
        else:
            filename = param + ".json"
            f = self.db.get_attachment(
                self.request_id, filename=filename, default="no attachment"
            )
            if f == "no attachment":
                self.fetch_dict[k] = f
            else:
                b = f.read()  # type: ignore
                self.log_db.save(
                    {
                        "request_id": self.request_id,
                        "workflow": self.workflow_name,
                        "function": self.function_name,
                        "key": k,
                        "action": "GET",
                        "size": len(b),
                    }
                )
                self.fetch_dict[k] = json.loads(b)

    # input_keys: specify the keys you want
    def fetch(self, input_keys):
        """自适应地从存储中获取数据"""
        fetch_start = time.time()
        self.fetch_dict = {}
        threads = []
        
        for k in input_keys:
            if k in self.input:
                param = self.input[k]["parameter"]  # supporting inputMapping
            else:
                param = k
            if param in self.keys:  # if it's a foreach key
                self.fetch_dict[k] = self.keys[param]
            else:  # regular keys
                mem_key_1 = self.request_id + "_" + param
                mem_key_2 = self.request_id + "_" + param + ".json"
                
                # 使用 exists() 方法高效检查键是否存在（类似 Redis 的 "in" 操作）
                if self.shared_memory.exists(mem_key_1):
                    thread_ = threading.Thread(
                        target=self.fetch_from_mem, args=(k, mem_key_1, "bytes")
                    )
                elif self.shared_memory.exists(mem_key_2):
                    thread_ = threading.Thread(
                        target=self.fetch_from_mem,
                        args=(k, mem_key_2, "application/json"),
                    )
                else:
                    # 数据不在共享内存中，从数据库获取
                    thread_ = threading.Thread(
                        target=self.fetch_from_db,
                        args=(
                            k,
                            param,
                        ),
                    )
                threads.append(thread_)
        
        for thread_ in threads:
            thread_.start()
        for thread_ in threads:
            thread_.join()
        
        fetch_end = time.time()
        self.latency_db.save(
            {
                "request_id": self.request_id,
                "function_name": self.function_name,
                "phase": "edge",
                "time": fetch_end - fetch_start,
            }
        )
        return self.fetch_dict

    def put_to_mem(self, k, content_type):
        """将数据存储到共享内存中"""
        if content_type == "application/json":
            mem_key = self.request_id + "_" + k + ".json"
        else:
            mem_key = self.request_id + "_" + k
        
        # 确保数据是字节类型
        data = self.put_dict[k]
        if isinstance(data, str):
            data = data.encode('utf-8')
        
        self.shared_memory.write(mem_key, data)

    def put_attachment_wrapper(self, k, content_type):
        """尝试将数据存储到 CouchDB 中"""
        try:
            filename = k
            if content_type == "application/json":
                filename = filename + ".json"
            self.db.put_attachment(
                self.db[self.request_id],
                self.put_dict[k],
                filename=filename,
                content_type=content_type,
            )
            return 0
        except Exception:
            return 1

    def put_to_db(self, k, content_type):
        """将数据存储到 CouchDB 中"""
        while (
            self.put_attachment_wrapper(k, content_type) == 1
        ):  # 不断尝试存储，直到成功
            pass

    def put_keys(self, k):
        """将 foreach 的 keys 存储到 CouchDB 中"""
        doc = self.db[self.request_id]
        doc[k] = self.put_dict[k]
        self.db.save(doc)

    # output_result: {'k1': ...(dict-like), 'k2': ...(byte stream)}
    # output_content_type: default application/json, just specify one when you need to
    def put(self, output_result, output_content_type):
        """自适应地将数据存储到存储中"""
        for k in output_result:
            if k not in output_content_type:
                output_content_type[k] = (
                    "application/json"  # default: dict-like, should be stored in json style
                )
        self.put_dict = output_result
        for k in output_result:
            if output_content_type[k] == "application/json":
                if (k not in self.output) or (
                    k in self.output and self.output[k]["type"] != "keys"
                ):  # 只要不是 foreach 的 keys，就存储为 json
                    self.put_dict[k] = json.dumps(self.put_dict[k])
            self.log_db.save(
                {
                    "request_id": self.request_id,
                    "workflow": self.workflow_name,
                    "function": self.function_name,
                    "key": k,
                    "action": "PUT",
                    "size": len(self.put_dict[k]),
                }
            )  # save data-transfer log
        put_start = time.time()
        for k in output_result:
            if (
                k in self.output and self.output[k]["type"] == "keys"
            ):  # it's the keys for foreach
                self.put_keys(k)
        if "DB" in self.to:
            for k in output_result:
                if k not in self.output or self.output[k]["type"] != "keys":
                    self.put_to_db(k, output_content_type[k])
        if "MEM" in self.to:
            for k in output_result:
                if k not in self.output or self.output[k]["type"] != "keys":
                    self.put_to_mem(k, output_content_type[k])
        put_end = time.time()
        self.latency_db.save(
            {
                "request_id": self.request_id,
                "function_name": self.function_name,
                "phase": "edge",
                "time": put_end - put_start,
            }
        )
