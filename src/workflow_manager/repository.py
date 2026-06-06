from typing import Any, List
import couchdb
import redis
import json
import sys

sys.path.append('../../config')
import config

couchdb_url = config.COUCHDB_URL

class Repository:
    def __init__(self):
        self.redis = redis.StrictRedis(host=config.REDIS_HOST, port=config.REDIS_PORT, db=config.REDIS_DB)
        self.couch = couchdb.Server(couchdb_url)

    # get all function_name for every node seems to solve the problem of KeyError Exception in manager.py, line 103
    def get_current_node_functions(self, ip: str, db_name: str) -> List[str]:
        """ 获取工作流的所有 func 列表 """
        db = self.couch[db_name]
        functions = []
        for item in db:
            functions.append(db[item]['function_name'])
        return functions

    def get_foreach_functions(self, db_name) -> List[str]:  # type: ignore
        """ 获取工作流的 foreach func 列表 """
        db = self.couch[db_name]
        for item in db:
            doc = db[item]
            if 'foreach_functions' in doc:
                return doc['foreach_functions']

    def get_merge_functions(self, db_name) -> List[str]:  # type: ignore
        """ 获取工作流的 merge func 列表 """
        db = self.couch[db_name]
        for item in db:
            doc = db[item]
            if 'merge_functions' in doc:
                return doc['merge_functions']

    def get_start_functions(self, db_name) -> List[str]:  # type: ignore
        """ 获取工作流的起始 func 列表 """
        db = self.couch[db_name]
        for item in db:
            doc = db[item]
            if 'start_functions' in doc:
                return doc['start_functions']

    def get_all_addrs(self, db_name) -> List[str]:  # type: ignore
        db = self.couch[db_name]
        for item in db:
            doc = db[item]
            if 'addrs' in doc:
                return doc['addrs']

    def get_function_info(self, function_name: str, db_name: str) -> Any:
        """ 获取 func 的详细信息 """
        db = self.couch[db_name]
        for item in db.find({'selector': {'function_name': function_name}}):
            return item

    def create_request_doc(self, request_id: str) -> None:
        """ 在 result 数据库中为每个请求创建一个 doc，若果已经存在，则清空其内容 """
        if request_id in self.couch['results']:
            doc = self.couch['results'][request_id]
            self.couch['results'].delete(doc)
        self.couch['results'][request_id] = {}

    def get_keys(self, request_id: str) -> Any:
        """ 获取 results 中的所有 key-value """
        keys = dict()
        doc = self.couch['results'][request_id]
        for k in doc:
            if k != '_id' and k != '_rev' and k != '_attachments':
                keys[k] = doc[k]
        return keys

    # fetch result from couchdb/redis
    def fetch_from_mem(self, redis_key, content_type):
        """ 从 redis 中查询数据 """
        if content_type == 'application/json':
            redis_value = self.redis[redis_key].decode()    # type: ignore
            return json.loads(redis_value)
        else:
            return self.redis[redis_key]

    def fetch_from_db(self, request_id, key):
        """ 从 couchdb 中查询数据 """
        db = self.couch['results']
        # 若记录存在，则返回具有 read、close 方法的对象 f；否则返回 'no attachment'
        f = db.get_attachment(request_id, filename=key, default='no attachment')
        if f != 'no attachment':
            return f.read() # type: ignore
        else:
            filename = key + '.json'
            f = db.get_attachment(request_id, filename=filename, default='no attachment')
            return json.load(f) # type: ignore

    def fetch(self, request_id, key):
        """ 从 redis 或 couchdb 中查询数据 """
        print('fetching...', key)
        redis_key_1 = request_id + '_' + key
        redis_key_2 = request_id + '_' + key + '.json'
        value = None
        if redis_key_1 in self.redis:
            value = self.fetch_from_mem(redis_key_1, 'bytes')
        elif redis_key_2 in self.redis:
            value = self.fetch_from_mem(redis_key_2, 'application/json')
        else:  # if not
            value = self.fetch_from_db(request_id, key)
        print('fetched value: ', value)
        return value
    
    def clear_mem(self, request_id):
        keys = self.redis.keys()
        for key in keys:
            key_str = key.decode()
            if key_str.startswith(request_id):
                self.redis.delete(key)

    def clear_db(self, request_id):
        db = self.couch['results']
        db.delete(db[request_id])

    def log_status(self, workflow_name, request_id, status):
        log_db = self.couch['log']
        log_db.save({'request_id': request_id, 'workflow': workflow_name, 'status': status})
    
    def save_latency(self, log):
        """ 保存工作流执行的延迟信息 """
        latency_db = self.couch['workflow_latency']
        latency_db.save(log)