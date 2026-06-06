import couchdb
import time

time.sleep(2)
db = couchdb.Server('http://openwhisk:openwhisk@127.0.0.1:5984')
db.create('workflow_latency')
db.create('startup_latency')  # 添加用于保存容器启动时延的数据库
db.create('wasm_startup_latency')  # 添加用于保存WASM启动时延的数据库
db.create('results')
db.create('log')
