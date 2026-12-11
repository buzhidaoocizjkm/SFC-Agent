"""Build once on the target platform. No downloaded code or MATLAB required."""

import hashlib, json, platform, shutil, subprocess, sys
from pathlib import Path


def library_path():
    return (
        Path(__file__).resolve().parents[1]
        / "native"
        / "build"
        / (
            "sfc_fastdmf.dll"
            if sys.platform == "win32"
            else (
                "libsfc_fastdmf.dylib"
                if sys.platform == "darwin"
                else "libsfc_fastdmf.so"
            )
        )
    )


def main():
    root = Path(__file__).resolve().parents[1]
    target = library_path()
    target.parent.mkdir(exist_ok=True)
    compiler = shutil.which("g++") or shutil.which("clang++") or shutil.which("cl")
    if not compiler:
        raise SystemExit(
            "缺少C++编译器。Windows请用Visual Studio x64 Native Tools终端，或在WSL/Docker中构建。"
        )
    source = root / "native/sfc_fastdmf.cpp"
    if Path(compiler).stem.lower() == "cl":
        command = [
            compiler,
            "/nologo",
            "/LD",
            "/O2",
            "/EHsc",
            "/std:c++17",
            "/DNDEBUG",
            "/DNO_PARALLEL",
            str(source),
            "/Fe:" + str(target),
        ]
    else:
        command = [
            compiler,
            "-std=c++17",
            "-O3",
            "-DNDEBUG",
            "-DNO_PARALLEL",
            "-shared",
            "-fPIC",
            "-pthread",
            str(source),
            "-o",
            str(target),
        ]
    subprocess.run(command, check=True, timeout=180, cwd=target.parent)
    manifest = {
        "platform": platform.platform(),
        "compiler": compiler,
        "library_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "original_core_sha256": hashlib.sha256(
            (root / "native/vendor/fastdmf/DMF.hpp").read_bytes()
        ).hexdigest(),
        "wrapper_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "parallel_bold": False,
    }
    target.with_suffix(".json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
