"""Fixed subprocess entry isolates the native simulator from API/Worker memory."""

import json, sys
from pathlib import Path
import numpy as np
from computation.fastdmf_native import simulate


def main(path):
    path = Path(path)
    config = json.loads(path.read_text(encoding="utf-8"))
    sc = np.load(path.parent / "sc.npy", allow_pickle=False)
    bold = simulate(
        sc,
        config["tr"],
        config["g"],
        config["seed"],
        config["nb_steps"],
        config["batch_size"],
    )
    np.save(path.parent / "bold.npy", bold, allow_pickle=False)


if __name__ == "__main__":
    main(sys.argv[1])
