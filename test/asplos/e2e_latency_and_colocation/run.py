from gevent import monkey

monkey.patch_all()
import uuid
import requests
import getopt
import sys

sys.path.append("..")
sys.path.append("../../../config")
from repository import Repository
import config
import pandas as pd
import time
import gevent

repo = Repository()
E2E_LIMIT_SINGLE = 3 * 60
E2E_LIMIT_CORUN = 3 * 60
TIMEOUT = 30 * 60
e2e_dict = {}


def run_workflow(
    workflow_name: str, request_id: str, cold_start: bool, sandbox_type: str
):
    url = "http://" + config.GATEWAY_ADDR + "/run"
    data = {
        "workflow": workflow_name,
        "request_id": request_id,
        "cold_start": cold_start,
        "sandbox_type": sandbox_type,
    }
    try:
        rep = requests.post(url, json=data, timeout=TIMEOUT)
        return rep.json()["latency"]
    except Exception:
        print(f"{workflow_name} timeout")
        return 1000


def analyze_workflow(
    workflow_name: str, mode: str, cold_start: bool, sandbox_type: str
):
    global e2e_dict
    total = 0
    start = time.time()
    e2e_total = 0
    timeout = 0
    LIMIT = E2E_LIMIT_SINGLE if mode == "single" else E2E_LIMIT_CORUN
    while timeout < 5 and (total < 3 or time.time() - start <= LIMIT):
        total += 1
        id = str(uuid.uuid4())
        print(f"----firing workflow {workflow_name}----", id)
        e2e_latency = run_workflow(workflow_name, id, cold_start, sandbox_type)
        if total > 2:
            if e2e_latency > TIMEOUT:
                total = total - 1
                timeout = timeout + 1
            else:
                e2e_total += e2e_latency
                print("e2e_latency: ", e2e_latency)
    if timeout >= 5:
        print(f"{workflow_name} e2e_latency: timeout")
        e2e_dict[workflow_name] = "timeout"
    else:
        e2e_latency = e2e_total / (total - 2)
        print(f"{workflow_name} e2e_latency: ", e2e_latency)
        e2e_dict[workflow_name] = e2e_latency


def analyze(mode: str, datamode: str, cold_start: bool, sandbox_type: str):
    global e2e_dict
    # workflow_pool = ['cycles', 'epigenomics', 'genome', 'soykb', 'video', 'illgal_recognizer', 'fileprocessing', 'wordcount']
    # workflow_pool = ["cycles", "epigenomics", "genome", "soykb"]
    workflow_pool = ['video']
    # workflow_pool = [ 'wordcount','video']
    if mode == "single":
        for workflow in workflow_pool:
            analyze_workflow(workflow, mode, cold_start, sandbox_type)
    elif mode == "corun":
        jobs = []
        for i, workflow_name in enumerate(workflow_pool):
            jobs.append(
                gevent.spawn_later(
                    i * 5,
                    analyze_workflow,
                    workflow_name,
                    mode,
                    cold_start,
                    sandbox_type,
                )
            )
        gevent.joinall(jobs)
    print(e2e_dict)
    e2e_latencies = []
    for workflow in workflow_pool:
        e2e_latencies.append(e2e_dict[workflow])
    df = pd.DataFrame({"workflow": workflow_pool, "e2e_latency": e2e_latencies})
    df.to_csv(
        f"{datamode}_{mode}_{'cold' if cold_start else 'warm'}_{sandbox_type}.csv"
    )


if __name__ == "__main__":
    opts, args = getopt.getopt(
        sys.argv[1:], "", ["mode=", "datamode=", "sandbox=", "coldstart"]
    )
    repo.clear_couchdb_results()
    repo.clear_couchdb_workflow_latency()

    cold_start = False
    sandbox_type = "container"

    for name, value in opts:
        if name == "--mode":
            mode = value
        elif name == "--datamode":
            datamode = value
        elif name == "--sandbox":
            if value == "wasm":
                sandbox_type = "wasm"
            elif value == "container":
                sandbox_type = "container"
            else:
                raise ValueError("Invalid sandbox type, must be 'wasm' or 'container'")
        elif name == "--coldstart":
            cold_start = True

    if sandbox_type == "wasm":  # 若为 Wasm 沙箱，则强制冷启动
        cold_start = True

    analyze(mode, datamode, cold_start, sandbox_type)
