

import logging
import threading
import struct
from typing import Dict, Optional, List, Tuple
from wasmtime import Memory, Store, MemoryType, Limits, Engine, Config


class SharedMemoryManager:
    """共享内存管理器，提供 key-value 存储服务，直接操作 wasmtime Memory。"""
    # 内存布局常量
    HEADER_SIZE = 8  # 每个条目的头部大小（4字节偏移 + 4字节长度）
    METADATA_START = 0
    DATA_START = 4096  # 预留 4KB 给元数据
    MAX_ENTRIES = 512

    def __init__(self, memory: Memory, store: Store):
        self.memory = memory
        self.store = store
        self._key_map: Dict[str, Tuple[int, int]] = {}
        # free_list stores tuples of (offset, length) for reclaimed/free blocks
        # 保持按 offset 升序并保持块不重叠
        self._free_list: List[Tuple[int, int]] = []
        self._next_data_offset = self.DATA_START
        logging.debug(f"[SharedMemoryManager] Initialized with memory, metadata area: 0-{self.DATA_START}, data area: {self.DATA_START}+")

    def _merge_free_list(self) -> None:
        """合并 self._free_list 中相邻或重叠的块，保持按 offset 排序。"""
        if not self._free_list:
            return
        self._free_list.sort(key=lambda x: x[0])
        merged: List[Tuple[int, int]] = []
        cur_off, cur_len = self._free_list[0]
        cur_end = cur_off + cur_len
        for off, length in self._free_list[1:]:
            end = off + length
            if off <= cur_end:  # 重叠或相邻（off <= cur_end），合并
                cur_end = max(cur_end, end)
            else:
                merged.append((cur_off, cur_end - cur_off))
                cur_off, cur_len = off, length
                cur_end = off + length
        merged.append((cur_off, cur_end - cur_off))
        self._free_list = merged

    def _find_best_fit_free_block(self, size: int) -> Optional[int]:
        """在 free_list 中寻找最小可用块（best-fit），返回块的 offset 并调整 free_list；找不到返回 None。"""
        best_idx = None
        best_size = None
        for idx, (off, length) in enumerate(self._free_list):
            if length >= size:
                if best_size is None or length < best_size:
                    best_size = length
                    best_idx = idx
        if best_idx is None:
            return None
        off, length = self._free_list.pop(best_idx)
        if length > size:
            # 将剩余部分返回给 free_list（在相同 offset + size 位置）
            remaining = (off + size, length - size)
            # 插入保持有序（按 offset）
            self._free_list.append(remaining)
            self._free_list.sort(key=lambda x: x[0])
        return off

    def allocate_space(self, data_length: int) -> Optional[int]:
        """为 data_length 分配空间：优先从 free_list 分配（best-fit），否则追加到 _next_data_offset。
        返回分配的 offset，失败返回 None。"""
        memory_size = self._get_memory_size()
        # 尝试复用 free_list
        self._merge_free_list()
        off = self._find_best_fit_free_block(data_length)
        if off is not None:
            return off

        required_offset = self._next_data_offset + data_length
        if required_offset > memory_size:
            logging.error(f"[SharedMemoryManager] Not enough memory: required={required_offset}, available={memory_size}")
            return None
        offset = self._next_data_offset
        self._next_data_offset = required_offset
        return offset

    def free_block(self, offset: int, length: int) -> None:
        """回收一段块，插入 free_list 并合并相邻块。"""
        if length <= 0:
            return
        self._free_list.append((offset, length))
        self._merge_free_list()

    def _get_memory_size(self) -> int:
        return self.memory.data_len(self.store)

    def write_to_shared_memory(self, key: str, value: bytes) -> bool:
        try:
            memory_size = self._get_memory_size()
            data_length = len(value)
            if key in self._key_map:
                old_offset, old_length = self._key_map[key]
                # 如果大小相同，原地覆盖
                if data_length == old_length:
                    logging.debug(f"[SharedMemoryManager] Key '{key}' exists, updating in-place")
                    bytes_written = self.memory.write(self.store, value, old_offset)
                    if bytes_written != data_length:
                        logging.error(f"[SharedMemoryManager] Write size mismatch")
                        return False
                    return True
                else:
                    logging.debug(f"[SharedMemoryManager] Key '{key}' exists but size changed, allocating new space")
                    # 释放旧块以便复用
                    self.free_block(old_offset, old_length)

            # 使用 allocate_space 尝试分配（优先复用 free_list）
            offset = self.allocate_space(data_length)
            if offset is None:
                logging.error(f"[SharedMemoryManager] Allocation failed for size {data_length}")
                return False
            bytes_written = self.memory.write(self.store, value, offset)
            if bytes_written != data_length:
                logging.error(f"[SharedMemoryManager] Write size mismatch: expected={data_length}, actual={bytes_written}")
                return False

            self._key_map[key] = (offset, data_length)
            # 如果 allocate_space 使用了 free_list，则 _next_data_offset 已由 allocate_space 更新（或未变）

            logging.debug(f"[SharedMemoryManager] Wrote '{key}': {data_length} bytes at offset {offset}")
            return True
        except Exception as e:
            logging.error(f"[SharedMemoryManager] Failed to write key '{key}': {e}")
            return False

    def read_from_shared_memory(self, key: str) -> Optional[bytes]:
        try:
            if key not in self._key_map:
                logging.debug(f"[SharedMemoryManager] Key '{key}' not found")
                return None
            offset, length = self._key_map[key]
            memory_size = self._get_memory_size()
            if offset + length > memory_size:
                logging.error(f"[SharedMemoryManager] Data bounds exceed memory: offset={offset}, length={length}, memory_size={memory_size}")
                return None
            data = self.memory.read(self.store, offset, offset + length)
            logging.debug(f"[SharedMemoryManager] Read '{key}': {length} bytes from offset {offset}")
            return bytes(data)
        except Exception as e:
            logging.error(f"[SharedMemoryManager] Failed to read key '{key}': {e}")
            return None

    def delete(self, key: str) -> bool:
        if key in self._key_map:
            offset, length = self._key_map.pop(key)
            # 回收块
            self.free_block(offset, length)
            logging.debug(f"[SharedMemoryManager] Deleted key '{key}', freed {length} bytes at {offset}")
            return True
        else:
            logging.debug(f"[SharedMemoryManager] Key '{key}' not found for deletion")
            return False

    def exists(self, key: str) -> bool:
        return key in self._key_map

    def get_all_keys(self) -> List[str]:
        return list(self._key_map.keys())

    def get_stats(self) -> dict:
        memory_size = self._get_memory_size()
        used_data_space = self._next_data_offset - self.DATA_START
        available_space = memory_size - self._next_data_offset
        # 计算 free list 统计
        self._merge_free_list()
        total_free = sum(length for _, length in self._free_list)
        largest_free = max((length for _, length in self._free_list), default=0)
        free_blocks = len(self._free_list)
        return {
            "total_memory_bytes": memory_size,
            "total_memory_kb": memory_size / 1024,
            "metadata_area_bytes": self.DATA_START,
            "data_area_start": self.DATA_START,
            "used_data_bytes": used_data_space,
            "used_data_kb": used_data_space / 1024,
            "available_bytes": available_space,
            "available_kb": available_space / 1024,
            "next_offset": self._next_data_offset,
            "key_count": len(self._key_map),
            "keys": list(self._key_map.keys()),
            # free list / fragmentation info
            "free_total_bytes": total_free,
            "free_blocks": free_blocks,
            "largest_free_block": largest_free,
        }

    def clear(self) -> None:
        self._key_map.clear()
        self._next_data_offset = self.DATA_START
        self._free_list.clear()
        logging.debug(f"[SharedMemoryManager] Cleared all data")

    def compact(self) -> None:
        if not self._key_map:
            logging.debug(f"[SharedMemoryManager] No data to compact")
            return
        try:
            sorted_entries = sorted(self._key_map.items(), key=lambda x: x[1][0])
            new_offset = self.DATA_START
            new_key_map: Dict[str, Tuple[int, int]] = {}
            for key, (old_offset, length) in sorted_entries:
                if old_offset == new_offset:
                    new_key_map[key] = (new_offset, length)
                    new_offset += length
                    continue
                old_data = self.memory.read(self.store, old_offset, old_offset + length)
                self.memory.write(self.store, old_data, new_offset)
                new_key_map[key] = (new_offset, length)
                new_offset += length
            old_next_offset = self._next_data_offset
            self._key_map = new_key_map
            self._next_data_offset = new_offset
            # compact 后所有空闲空间都被集中到 new_offset 之后，因此清空 free_list
            self._free_list.clear()
            reclaimed = old_next_offset - new_offset
            logging.debug(f"[SharedMemoryManager] Compaction complete: reclaimed {reclaimed} bytes ({reclaimed/1024:.2f}KB)")
        except Exception as e:
            logging.error(f"[SharedMemoryManager] Compaction failed: {e}")


class GlobalSharedMemory:
    """全局共享内存单例：负责生命周期、线程安全包装与统计。对shared_memory_manager加锁"""
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        with self._lock:
            if self._initialized:
                return
            self.memory: Optional[Memory] = None
            self.store: Optional[Store] = None
            self.engine: Optional[Engine] = None
            self.memory_manager: Optional[SharedMemoryManager] = None
            # pages 配置（以 wasm 页为单位，1 page = 64KB）
            # 注意：根据需要调整 initial_pages / maximum_pages
            self.initial_pages = 4096 * 8# 示例：4096 pages -> 256MB (4096*64KB)
            self.maximum_pages = 8192 * 8# 示例：8192 pages -> 512MB
            self.num_sandboxes = 0
            self.total_reads = 0
            self.total_writes = 0
            self._initialized = True
            logging.debug("[GlobalSharedMemory] Initialized (not created yet)")

    def get_or_create_memory(self) -> Tuple[Memory, Store]:
        with self._lock:
            if self.memory is None:
                self._create_shared_memory()
            self.num_sandboxes += 1
            logging.debug(f"[GlobalSharedMemory] Sandbox connected, total sandboxes: {self.num_sandboxes}")
            return self.memory, self.store

    def _create_shared_memory(self) -> None:
        try:
            engine_config = Config()
            engine_config.wasm_threads = True
            engine_config.wasm_bulk_memory = True
            engine_config.wasm_reference_types = True
            self.engine = Engine(engine_config)
            self.store = Store(self.engine)
            memory_type = MemoryType(Limits(self.initial_pages, self.maximum_pages), shared=True)
            self.memory = Memory(self.store, memory_type)
            self.memory_manager = SharedMemoryManager(self.memory, self.store)
            size_mb = (self.initial_pages * 64) / 1024
            max_mb = (self.maximum_pages * 64) / 1024
            logging.debug(f"[GlobalSharedMemory] Created shared memory: {self.initial_pages} pages ({size_mb:.1f}MB), max {self.maximum_pages} pages ({max_mb:.1f}MB)")
        except Exception as e:
            logging.error(f"[GlobalSharedMemory] Failed to create shared memory: {e}")
            raise

    def get_memory_manager(self) -> Optional[SharedMemoryManager]:
        return self.memory_manager

    def write(self, key: str, value: bytes) -> bool:
        if self.memory_manager is None:
            logging.error("[GlobalSharedMemory] Memory manager not initialized")
            return False
        with self._lock:
            self.total_writes += 1
            result = self.memory_manager.write_to_shared_memory(key, value)
            if result:
                logging.debug(f"[GlobalSharedMemory] Write success: key='{key}', size={len(value)} bytes, total_writes={self.total_writes}")
            return result

    def read(self, key: str) -> Optional[bytes]:
        if self.memory_manager is None:
            logging.error("[GlobalSharedMemory] Memory manager not initialized")
            return None
        with self._lock:
            self.total_reads += 1
            result = self.memory_manager.read_from_shared_memory(key)
            if result:
                logging.debug(f"[GlobalSharedMemory] Read success: key='{key}', size={len(result)} bytes, total_reads={self.total_reads}")
            return result

    def exists(self, key: str) -> bool:
        if self.memory_manager is None:
            return False
        return self.memory_manager.exists(key)

    def delete(self, key: str) -> bool:
        if self.memory_manager is None:
            return False
        with self._lock:
            return self.memory_manager.delete(key)

    def get_all_keys(self) -> List[str]:
        if self.memory_manager is None:
            return []
        return self.memory_manager.get_all_keys()

    def get_stats(self) -> dict:
        if self.memory is None or self.memory_manager is None:
            return {
                "initialized": False,
                "num_sandboxes": self.num_sandboxes,
                "total_reads": self.total_reads,
                "total_writes": self.total_writes,
            }
        try:
            size_bytes = self.memory.data_len(self.store)
            size_pages = self.memory.size(self.store)
            manager_stats = self.memory_manager.get_stats()
            return {
                "initialized": True,
                "num_sandboxes": self.num_sandboxes,
                "total_reads": self.total_reads,
                "total_writes": self.total_writes,
                "memory_size_bytes": size_bytes,
                "memory_size_mb": size_bytes / (1024 * 1024),
                "memory_pages": size_pages,
                "page_size_kb": 64,
                "num_keys": manager_stats.get("key_count", 0),
                "used_space_bytes": manager_stats.get("used_data_bytes", 0),
                "used_space_mb": manager_stats.get("used_data_bytes", 0) / (1024 * 1024),
            }
        except Exception as e:
            logging.error(f"[GlobalSharedMemory] Failed to get stats: {e}")
            return {"error": str(e)}

    def disconnect_sandbox(self) -> None:
        with self._lock:
            if self.num_sandboxes > 0:
                self.num_sandboxes -= 1
                logging.debug(f"[GlobalSharedMemory] Sandbox disconnected, remaining sandboxes: {self.num_sandboxes}")

    def reset(self) -> None:
        with self._lock:
            if self.memory_manager:
                for key in self.get_all_keys():
                    self.delete(key)
            self.num_sandboxes = 0
            self.total_reads = 0
            self.total_writes = 0
            logging.debug("[GlobalSharedMemory] Reset complete")


# 全局单例实例
_global_shared_memory: Optional[GlobalSharedMemory] = None


def get_global_shared_memory() -> GlobalSharedMemory:
    global _global_shared_memory
    if _global_shared_memory is None:
        _global_shared_memory = GlobalSharedMemory()
    return _global_shared_memory


# 兼容原 shared_memory_manager.py 中的全局 manager 便捷函数
_global_manager: Optional[SharedMemoryManager] = None


def read_from_shared_memory(key: str) -> Optional[bytes]:
    if _global_manager is None:
        logging.error("[SharedMemoryManager] Global manager not initialized")
        return None
    return _global_manager.read_from_shared_memory(key)


def write_to_shared_memory(key: str, value: bytes) -> bool:
    if _global_manager is None:
        logging.error("[SharedMemoryManager] Global manager not initialized")
        return False
    return _global_manager.write_to_shared_memory(key, value)

