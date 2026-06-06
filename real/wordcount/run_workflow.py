
import sys
import os
import logging
import json

# Add the src path to sys.path to import modules
sys.path.append('/root/myFlow/src/sandbox/wasm')

from wasm_vm import WasmVM
from global_shared_memory import get_global_shared_memory

def run_workflow():
    logging.basicConfig(level=logging.INFO)
    gsm = get_global_shared_memory()
    gsm.get_or_create_memory()

    base_path = '/root/myFlow/real/wordcount'
    text_host_path = '/root/myFlow/benchmark/wordcount/start/text'
    
    # 1. Start Stage
    print("\n[Start Stage] Scanning text directory...")
    start_wasm = os.path.join(base_path, 'start.wasm')
    vm_start = WasmVM.create(start_wasm)
    vm_start.init()
    vm_start.set_img_name("start")
    # Mount text directory
    vm_start.run(preopen_dirs={text_host_path: '/text'})
    
    # Verify Start Output
    files_json = gsm.read('filename')
    if not files_json:
        print("Error: 'filename' key not found after start.wasm")
        return
    print(f"Files found: {files_json.decode('utf-8')}")

    # 2. Count Stage
    print("\n[Count Stage] Counting words...")
    count_wasm = os.path.join(base_path, 'count.wasm')
    vm_count = WasmVM.create(count_wasm)
    vm_count.init()
    vm_count.set_img_name("count")
    vm_count.run()
    
    # Verify Count Output (optional check for one file)
    files = json.loads(files_json.decode('utf-8'))
    if files:
        check_key = f"wordcount_{files[0]}"
        count_res = gsm.read(check_key)
        if count_res:
            print(f"Sample count for {files[0]}: {count_res.decode('utf-8')[:100]}...")
        else:
            print(f"Warning: No count output for {files[0]}")

    # 3. Merge Stage
    print("\n[Merge Stage] Merging results...")
    merge_wasm = os.path.join(base_path, 'merge.wasm')
    vm_merge = WasmVM.create(merge_wasm)
    vm_merge.init()
    vm_merge.set_img_name("merge")
    vm_merge.run()
    
    # Final Result
    final_res = gsm.read('result')
    if final_res:
        print(f"\n[Final Result] {final_res.decode('utf-8')}")
    else:
        print("\nError: Final 'result' key not found.")

if __name__ == "__main__":
    run_workflow()
