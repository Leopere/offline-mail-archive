"""Build-time static embeddings. Both encoders average known whole words."""

import base64
import hashlib
import re
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from safetensors.numpy import load


def asset(name, digest):
    path = Path.home() / ".cache" / "offline-mail-archive" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw = path.read_bytes()
    else:
        with urlopen(
            "https://huggingface.co/minishlab/potion-base-2M/resolve/main/" + name,
            timeout=90,
        ) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected model data in {name}")
    if not path.exists():
        path.write_bytes(raw)
    return raw


def pack(matrix):
    scale = float(np.max(np.abs(matrix))) / 127 or 1
    return {
        "scale": scale,
        "values": base64.b64encode(np.rint(matrix / scale).astype("int8")).decode(),
    }


class Encoder:
    def __init__(self):
        self.words = (
            asset(
                "vocab.txt",
                "1394523a67ddd404a825428018c0582a6998bcfa044ecbcbf1f4d71adb94c61c",
            )
            .decode()
            .splitlines()
        )
        self.ids = {w: i for i, w in enumerate(self.words)}
        self.table = load(
            asset(
                "model.safetensors",
                "f95ffde02ad06f63ae38eb9d400038cd5ccaf8411ec3cb650c6025113f96cbb8",
            )
        )["embeddings"]
        assert self.table.shape == (len(self.words), 64)

    def export(self):
        return dict(words=self.words, **pack(self.table))

    def encode(self, rows, bodies):
        matrix = np.zeros((len(rows), 64), dtype=np.float32)
        for i, (row, body) in enumerate(zip(rows, bodies)):
            tokens = re.findall(
                r"[^\W_]+", (row["subject"] + " " + body[:4000]).lower()
            )
            ids = [self.ids[t] for t in tokens if t in self.ids]
            if ids:
                v = self.table[ids].mean(axis=0)
                matrix[i] = v / (np.linalg.norm(v) or 1)
        return pack(matrix)
