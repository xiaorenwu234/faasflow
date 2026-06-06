import sys
import os
import json
import logging

logging.basicConfig(level=logging.INFO)

# Add sandbox path to sys.path
sys.path.append(os.path.abspath("/root/myFlow/src/sandbox/wasm"))

from wasm_vm import WasmVM

def run_step(module_path, inputs, preopen, step_name):
    print(f"[Host] Running {step_name}...")
    vm = WasmVM(module_path)
    vm.init()
    
    # Clean previous state if needed, or overwrite
    # WasmVM creates global_shared_memory in init()
    
    for k, v in inputs.items():
        # Write input to global shared memory so py_read can find it
        if isinstance(v, str):
            v_bytes = v.encode('utf-8')
        elif isinstance(v, bytes):
            v_bytes = v
        else:
            v_bytes = str(v).encode('utf-8')
        vm.global_shared_memory.write(k, v_bytes)
    
    ret = vm.run(preopen_dirs=preopen)
    return vm

def get_vm_output(vm, key):
    val = vm.global_shared_memory.read(key)
    if val:
        return val.decode('utf-8')
    return None

def main():
    # Setup data directory
    data_dir = "/root/myFlow/real/video/data"
    if not os.path.exists(data_dir):
        os.makedirs(data_dir)
    
    # Create a dummy input video file
    input_video = os.path.join(data_dir, "test.mp4")
    if not os.path.exists(input_video):
        # Generate a valid dummy video using ffmpeg if possible
        try:
            import subprocess
            print("[Host] Generating dummy video...")
            subprocess.run(
                f"ffmpeg -f lavfi -i testsrc=duration=10:size=1280x720:rate=30 -c:v libx264 -pix_fmt yuv420p {input_video}",
                shell=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        except Exception:
            print("[Host] Failed to generate video with ffmpeg, creating text file (will fail split)")
            with open(input_video, "w") as f:
                f.write("This is a dummy video file content." * 1000)
            
    print("[Host] Running Video Workflow...")
    
    preopen = {data_dir: "/data"} # Map host path to guest path

    print(f"DEBUG: preopen_dirs={preopen}")
    if not os.path.exists(data_dir):
        print(f"ERROR: {data_dir} does not exist!")

    # --- Step 1: Upload ---
    upload_inputs = {
        "video_name": "test.mp4",
        "user_name": "user1",
        "segment_time": "2",
        "host_work_dir": data_dir
    }
    vm_upload = run_step("/root/myFlow/real/video/upload.wasm", upload_inputs, preopen, "Upload")
    
    upload_res_json = get_vm_output(vm_upload, "upload_result")
    print(f"[Host] Upload Result: {upload_res_json}")
    
    if not upload_res_json:
        print("Upload failed")
        return

    upload_data = json.loads(upload_res_json)
    
    # --- Step 2: Split ---
    split_inputs = {
        "video_name": upload_data["video_name"],
        "segment_time": str(upload_data["segment_time"]),
        "host_work_dir": data_dir
    }
    vm_split = run_step("/root/myFlow/real/video/split.wasm", split_inputs, preopen, "Split")
    
    split_keys_json = get_vm_output(vm_split, "split_keys")
    print(f"[Host] Split Keys: {split_keys_json}")
    
    if not split_keys_json:
        print("Split failed")
        return

    split_files = json.loads(split_keys_json)
    
    # --- Step 3: Transcode (Parallel in concept, sequential here) ---
    transcoded_files = []
    
    for split_file in split_files:
        t_inputs = {
            "filename": split_file,
            "target_type": "avi",
            "host_work_dir": data_dir
        }
        vm_trans = run_step("/root/myFlow/real/video/transcode.wasm", t_inputs, preopen, f"Transcode({split_file})")
        
        out_file = get_vm_output(vm_trans, "transcoded_file")
        if out_file:
            transcoded_files.append(out_file)
            print(f"       -> {out_file}")
            
    print(f"[Host] Transcoded list: {transcoded_files}")
    
    # --- Step 4: Merge ---
    merge_inputs = {
        "transcoded_files": json.dumps(transcoded_files),
        "output_prefix": "final_rec",
        "host_work_dir": data_dir,
        "video_name": upload_data["video_name"]
    }
    vm_merge = run_step("/root/myFlow/real/video/merge.wasm", merge_inputs, preopen, "Merge")
    
    final_res = get_vm_output(vm_merge, "result")
    print(f"[Host] Workflow Complete: {final_res}")


if __name__ == "__main__":
    main()
