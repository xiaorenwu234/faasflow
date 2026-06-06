import os

COUCHDB_URL = 'http://openwhisk:openwhisk@192.168.103.110:5984/'
REDIS_HOST = '127.0.0.1' # it serves to connect with the local redis, so it should be 127.0.0.1
REDIS_PORT = 6379 # it follows the same configuration as created redis by docker (e.g., -p 6379:6379)
REDIS_DB = 0
GATEWAY_ADDR = '192.168.103.110:7000' # need to update as your private_ip
MASTER_HOST = '192.168.103.110:8000' # need to update as your private_ip

ROOT_PATH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW_YAML_ADDR = {'fileprocessing': ROOT_PATH + '/benchmark/fileprocessing/flat_workflow.yaml',
                  'illgal_recognizer': ROOT_PATH + '/benchmark/illgal_recognizer/flat_workflow.yaml',
                  'video': ROOT_PATH + '/benchmark/video/flat_workflow.yaml',
                  'wordcount': ROOT_PATH + '/benchmark/wordcount/flat_workflow.yaml',
                  'cycles': ROOT_PATH + '/benchmark/generator/cycles/flat_workflow.yaml',
                  'epigenomics': ROOT_PATH + '/benchmark/generator/epigenomics/flat_workflow.yaml',
                  'genome': ROOT_PATH + '/benchmark/generator/genome/flat_workflow.yaml',
                  'soykb': ROOT_PATH + '/benchmark/generator/soykb/flat_workflow.yaml'}

# WASM模块路径配置
WASM_MODULE_PATHS = {
    'demo': {
        'demo': ROOT_PATH + '/wasmmodules/demo/demo.wasm'
    },
    'wordcount': {
        'start': ROOT_PATH + '/real/wordcount/start.wasm',
        'count': ROOT_PATH + '/real/wordcount/count.wasm',
        'merge': ROOT_PATH + '/real/wordcount/merge.wasm'
    },
    'video': {
        'get_DB_info': ROOT_PATH + '/benchmark/video/get_DB_info/main.wasm',
        'split': ROOT_PATH + '/real/video/split.wasm',
        'transcode': ROOT_PATH + '/real/video/transcode.wasm',
        'simple_process': ROOT_PATH + '/benchmark/video/simple_process/main.wasm',
        'merge': ROOT_PATH + '/real/video/merge.wasm',
        'upload': ROOT_PATH + '/real/video/upload.wasm'
    },
    'illgal_recognizer': {
        'extract': ROOT_PATH + '/benchmark/illgal_recognizer/extract/main.wasm',
        'adult_detector': ROOT_PATH + '/benchmark/illgal_recognizer/adult_detector/main.wasm',
        'violence_detector': ROOT_PATH + '/benchmark/illgal_recognizer/violence_detector/main.wasm',
        'word_censor': ROOT_PATH + '/benchmark/illgal_recognizer/word_censor/main.wasm',
        'translate': ROOT_PATH + '/benchmark/illgal_recognizer/translate/main.wasm',
        'mosaic': ROOT_PATH + '/benchmark/illgal_recognizer/mosaic/main.wasm',
        'upload': ROOT_PATH + '/benchmark/illgal_recognizer/upload/main.wasm'
    },
    'fileprocessing': {
        'start': ROOT_PATH + '/benchmark/fileprocessing/start/main.wasm',
        'conversion': ROOT_PATH + '/benchmark/fileprocessing/conversion/main.wasm',
        'sentiment': ROOT_PATH + '/benchmark/fileprocessing/sentiment/main.wasm',
        'upload': ROOT_PATH + '/benchmark/fileprocessing/upload/main.wasm'
    }
}

NETWORK_BANDWIDTH = 25 * 1024 * 1024 / 4 # 25MB/s / 4
NET_MEM_BANDWIDTH_RATIO = 15 # mem_time = net_time / 15
CONTAINER_MEM = 32 * 1024 * 1024 # 32MB
NODE_MEM = 16 * 1024 * 1024 * 1024 # 16GB
RESERVED_MEM_PERCENTAGE = 0.2
GROUP_LIMIT = 100
RPMs = {'genome-25': [2, 4, 6, 8], 'genome-50': [2, 4, 6, 8, 10], 'genome-75': [2, 4, 6, 8, 10], 'genome-100': [2, 4, 6, 8, 10],
'video-25': [4, 8, 16, 24], 'video-50': [8, 16, 24, 32, 40], 'video-75': [8, 16, 24, 32, 40], 'video-100': [8, 16, 24, 32, 40]}
FUNCTION_INFO_ADDRS = {'genome': '../../benchmark/generator/genome', 'epigenomics': '../../benchmark/generator/epigenomics',
                                                'soykb': '../../benchmark/generator/soykb', 'cycles': '../../benchmark/generator/cycles',
                                                'fileprocessing': '../../benchmark/fileprocessing', 'wordcount': '../../real/wordcount',
                                                'illgal_recognizer': '../../benchmark/illgal_recognizer', 'video': '../../benchmark/video'}

DATA_MODE = 'optimized'
CONTROL_MODE = 'WorkerSP'
CLEAR_DB_AND_MEM = True
