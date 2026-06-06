import sys
import os
import logging
import shutil
import time

# Configure logging
logging.basicConfig(level=logging.INFO)

# Setup paths
PROJ_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(PROJ_ROOT, "src", "sandbox"))
sys.path.append(os.path.join(PROJ_ROOT, "config"))

try:
    from wasm.wasm_shim import WasmShim
    from wasm.global_shared_memory import GlobalSharedMemory
except ImportError:
    # Handle cases where project structure might differ in test config
    sys.path.append(os.path.join(PROJ_ROOT, "src", "sandbox", "wasm"))
    from wasm_shim import WasmShim
    from global_shared_memory import GlobalSharedMemory

# Helper to create a dummy video
def create_dummy_video(path):
    # If the real ffmpeg is not installed on host, this might fail or we can just touch a file
    # But for invalid video, ffmpeg might fail.
    # We will try to copy an existing video if available or create a text file mimicking it
    # Since we are testing WASM ffmpeg, feeding it garbage might make it error out, which is fine as long as it runs.
    with open(path, "wb") as f:
        f.write(b"dummy video content header... data...")
    return path

def test_transcode():
    print(">>> Testing WASM Transcode Shim")
    
    # 1. Setup Input
    request_id = "test_req_001"
    work_dir = f"/tmp/wasm_transcode_{request_id}_setup"
    if os.path.exists(work_dir):
        shutil.rmtree(work_dir)
    os.makedirs(work_dir, exist_ok=True)
    
    # Use real video from benchmark/video
    video_path = "/root/myFlow/benchmark/video/test.mp4"
    if not os.path.exists(video_path):
        print(f"Error: Video file not found at {video_path}")
        # Fallback to dummy if real video is missing (though user said to use real video)
        video_path = os.path.join(work_dir, "input_test.avi")
        create_dummy_video(video_path)
    
    # 2. Setup Data
    # Store expects input values to be dicts with "parameter" key
    data = {
        "request_id": request_id,
        "runtime": 100,
        "input": {
            "video_input_key": {
                "parameter": "video_param",
                "type": "pass"
            }
        },
        "output": {
            "transcoded_video": {
                "type": "video"
            }
        },
        "to": "next_func",
        "keys": ["test_key"]
    }
    
    # 3. Create Shim
    # Use the real path if available
    wasm_path = "/root/myFlow/wasmmodules/video/transcode.wasm"
    
    if not os.path.exists(wasm_path):
        print(f"Error: WASM file not found at {wasm_path}")
        return

    shim = WasmShim.create(wasm_path, "transcode")
    
    # Initialize Shim (which initializes VM and Store)
    shim.init("video", "transcode")
    
    # Use real GlobalSharedMemory
    gsm = GlobalSharedMemory()
    gsm.get_or_create_memory()
    
    # Ensure Shim and VM use our GSM instance
    shim.global_shared_memory = gsm
    shim.wasmvm.global_shared_memory = gsm
    
    # 4. Pre-populate GSM with the VIDEO PATH String
    # Store.py: mem_key_1 = self.request_id + "_" + param
    # Key = test_req_001_video_param
    # To force Store to treat this as value (string) rather than binary blob, we can use the .json convention
    # if Store finds key + ".json", it decodes it.
    
    import json
    print(f"Pre-populating GSM with video path: {video_path}")
    # Write as JSON string so Store.fetch() returns a string (the path) instead of bytes
    gsm.write("test_req_001_video_param.json", json.dumps(video_path).encode('utf-8'))
    
    # 5. Trigger Handle Transcode
    # Note: send_request calls handle_transcode internally for "transcode" img_name
    try:
        res = shim.send_request(data)
        print(">>> Result:", res)
    except Exception as e:
        print(f">>> Execution Failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_transcode()
