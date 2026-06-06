import requests
import time
import gevent
import sys
import os
import logging
import csv
import couchdb
from docker import DockerClient
from docker.models.containers import Container as docker_container

# 添加config路径
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'config'))
import config

base_url = "http://127.0.0.1:{}/{}"


class ContainerShim:
    """ContainerShim 是对 Docker 容器的封装，提供对容器的操作接口"""

    def __init__(self, container: docker_container, port: int, attr):
        self.container = container
        self.port = port
        self.attr = attr
        self.lasttime = time.time()
        self.startup_latency = None
        
        # 初始化CouchDB连接用于保存启动时延
        try:
            self.couch = couchdb.Server(config.COUCHDB_URL)
            # 确保startup_latency数据库存在
            if 'startup_latency' not in self.couch:
                self.couch.create('startup_latency')
        except Exception as e:
            logging.warning(f"Warning: Could not connect to CouchDB: {e}")
            self.couch = None

    def save_startup_latency(self, latency_ms, image_name, container_id):
        """保存启动时延到CouchDB和CSV文件"""
        timestamp = time.time()
        
        # 保存到CSV文件
        self.save_to_csv(latency_ms, image_name, container_id, timestamp)
        
        # 保存到CouchDB
        if self.couch is None:
            logging.warning(f"[CouchDB] Warning: Database not available - startup latency not saved")
            logging.info(f"[CouchDB] Startup latency: {latency_ms:.2f}ms (local measurement only)")
            return
            
        try:
            latency_db = self.couch['startup_latency']
            doc = {
                'container_id': container_id,
                'image_name': image_name,
                'startup_latency_ms': latency_ms,
                'timestamp': timestamp,
                'port': self.port,
                'attr': self.attr
            }
            latency_db.save(doc)
            logging.info(f"[CouchDB] Startup latency saved successfully: {latency_ms:.2f}ms")
        except Exception as e:
            logging.error(f"[CouchDB] Error saving startup latency: {e}")
            logging.info(f"[CouchDB] Startup latency: {latency_ms:.2f}ms (save failed)")

    def save_to_csv(self, latency_ms, image_name, container_id, timestamp):
        """将启动时延数据保存到CSV文件"""
        try:
            # 创建results目录（如果不存在）
            results_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), 'results')
            os.makedirs(results_dir, exist_ok=True)
            
            csv_file = os.path.join(results_dir, 'container_startup_latency.csv')
            
            # 检查文件是否存在，如果不存在则创建并写入表头
            file_exists = os.path.isfile(csv_file)
            
            with open(csv_file, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                
                # 如果文件不存在，写入表头
                if not file_exists:
                    writer.writerow([
                        'timestamp', 'container_id', 'image_name', 
                        'startup_latency_ms', 'port', 'attr'
                    ])
                
                # 写入数据
                writer.writerow([
                    timestamp, container_id[:12], image_name, 
                    latency_ms, self.port, self.attr
                ])
            
            logging.info(f"[CSV] Startup latency saved to {csv_file}: {latency_ms:.2f}ms")
            
        except Exception as e:
            logging.error(f"[CSV] Error saving startup latency to CSV: {e}")

    @classmethod
    def create(cls, client: DockerClient, image_name: str, port: int, attr):
        """创建一个 Docker 容器，并封装为 Container 对象返回"""
        # start - 记录启动开始时间
        start_time = time.perf_counter()
        
        container = client.containers.run(
            image_name, detach=True, ports={"5000/tcp": port}, labels=["workflow"]
        )
        res = cls(container, port, attr)
        res.wait_start()
        
        # end - 记录启动完成时间并计算时延
        end_time = time.perf_counter()
        startup_latency_ms = (end_time - start_time) * 1000  # 转换为毫秒
        res.startup_latency = startup_latency_ms
        
        # 打印启动时延结果
        logging.info(f"[Container Startup] Image: {image_name}")
        logging.info(f"[Container Startup] Container ID: {container.id[:12]}...")
        logging.info(f"[Container Startup] Port: {port}")
        logging.info(f"[Container Startup] Startup Latency: {startup_latency_ms:.2f}ms")
        
        # 保存启动时延到CouchDB
        res.save_startup_latency(startup_latency_ms, image_name, container.id)
        
        return res

    # get the wrapper of an existed container
    # container_id is the container's docker id
    @classmethod
    def inherit(cls, client: DockerClient, container_id: str, port: int, attr):
        container = client.containers.get(container_id)
        return cls(container, port, attr)

    def wait_start(self):
        """等待 Docker 容器启动完成"""
        while True:
            try:
                r = requests.get(base_url.format(self.port, "status"))
                if r.status_code == 200:
                    break
            except Exception:
                pass
            gevent.sleep(0.005)

    def send_request(self, data={}):
        """向 Docker 容器发送 run 请求，并等待结果"""
        r = requests.post(base_url.format(self.port, "run"), json=data)
        self.lasttime = time.time()
        return r.json()

    def init(self, workflow_name: str, function_name: str):
        """初始化容器"""
        data = {"workflow": workflow_name, "function": function_name}
        r = requests.post(base_url.format(self.port, "init"), json=data)
        self.lasttime = time.time()
        return r.status_code == 200

    def destroy(self):
        """销毁容器"""
        self.container.remove(force=True)
