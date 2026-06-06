
import sys
import os
import logging

# Add the src path to sys.path to import modules
sys.path.append('/root/myFlow/src/sandbox/wasm')

from wasm_vm import WasmVM
from global_shared_memory import get_global_shared_memory

def run_test():
    logging.basicConfig(level=logging.INFO)
    
    wasm_path = '/root/myFlow/wasmmodules/test/main.wasm'
    if not os.path.exists(wasm_path):
        print(f"Error: {wasm_path} not found")
        return

    # Setup shared memory
    gsm = get_global_shared_memory()
    gsm.get_or_create_memory()
    
    # Prepare inputs
    filename = "input.txt"
    content = "hello world hello wasm world"
    
    # Write inputs to shared memory
    # Note: main.cpp reads "filename" first
    # py_read behaves by reading from shared memory. 
    # The key expected is "filename".
    gsm.write("filename", filename.encode('utf-8'))
    gsm.write(filename, content.encode('utf-8'))
    
    print(f"Inputs prepared: filename='{filename}', content='{content}'")
    
    # Run VM
    vm = WasmVM.create(wasm_path)
    vm.init()
    vm.set_img_name("test_main")
    
    try:
        print("Running WASM...")
        vm.run(args=["test_req"])
        
        # Check output
        output_key = f"wordcount_{filename}"
        result = gsm.read(output_key)
        
        if result:
            print(f"Success! Output for {output_key}: {result.decode('utf-8')}")
        else:
            print(f"Error: Output key {output_key} not found in shared memory.")
            
    except Exception as e:
        print(f"Execution failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run_test()
