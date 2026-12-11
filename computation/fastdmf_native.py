import hashlib
import ctypes
import json
import numpy as np
from scripts.build_native import library_path


def status():
    path = library_path()
    manifest = path.with_suffix(".json")
    data = (
        json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else None
    )
    root = path.parents[2]
    current = bool(
        path.exists()
        and data
        and data.get("library_sha256") == hashlib.sha256(path.read_bytes()).hexdigest()
        and data.get("wrapper_sha256")
        == hashlib.sha256((root / "native/sfc_fastdmf.cpp").read_bytes()).hexdigest()
        and data.get("original_core_sha256")
        == hashlib.sha256(
            (root / "native/vendor/fastdmf/DMF.hpp").read_bytes()
        ).hexdigest()
    )
    return {"available": current, "platform_build": data}


def simulate(sc, tr, g, seed, steps, batch=5000):
    path = library_path()
    if not path.exists():
        raise ValueError("NATIVE_BUILD_REQUIRED")
    sc = np.asfortranarray(sc, dtype=np.float64)
    if (
        sc.ndim != 2
        or sc.shape[0] != sc.shape[1]
        or len(sc) < 2
        or not np.isfinite(sc).all()
        or np.any(sc < 0)
        or not tr > 0
        or not g > 0
        or steps < 10000
        or steps % batch
        or not 0 <= seed < 2147483647
    ):
        raise ValueError("INVALID_NATIVE_INPUT")
    n = len(sc)
    frames = int(steps * 0.001 / tr)
    bold = np.zeros((n, frames), dtype=np.float64, order="F")
    lib = ctypes.CDLL(str(path))
    f = lib.sfc_fastdmf
    ptr = ctypes.POINTER(ctypes.c_double)
    f.argtypes = [
        ptr,
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_uint,
        ctypes.c_size_t,
        ptr,
        ctypes.c_size_t,
        ctypes.c_char_p,
        ctypes.c_size_t,
    ]
    f.restype = ctypes.c_int
    error = ctypes.create_string_buffer(1024)
    code = f(
        sc.ctypes.data_as(ptr),
        n,
        steps,
        tr,
        g,
        seed,
        batch,
        bold.ctypes.data_as(ptr),
        bold.size,
        error,
        len(error),
    )
    if code:
        raise ValueError("FASTDMF_FAILED: " + error.value.decode(errors="replace"))
    if not np.isfinite(bold).all():
        raise ValueError("BOLD_NONFINITE")
    return bold
