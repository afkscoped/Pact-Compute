"""Minimal CUDA Driver API access (ctypes) for facts NVML does not give: the CUDA driver version.

The full kernel launcher used for real work lives in pact/cuda_driver.py; this shim only loads the driver library.
"""
import ctypes as ct
import os


def driver_version():
    library = ct.WinDLL('nvcuda.dll') if os.name == 'nt' else ct.CDLL('libcuda.so.1')
    version = ct.c_int()
    if library.cuDriverGetVersion(ct.byref(version)) != 0:
        return None
    return f'{version.value // 1000}.{version.value % 1000 // 10}'
