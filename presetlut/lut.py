"""The 3D LUT itself: build, apply, resize."""
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter


def nodes(n):
    """Every grid colour of an n-point LUT, shape (n^3, 3), blue changing fastest."""
    g = np.linspace(0, 1, n)
    return np.stack(np.meshgrid(g, g, g, indexing="ij"), -1).reshape(-1, 3)


def corners(x, n):
    """Trilinear corners: yields (index into the flat grid, weight) for each of the 8 neighbours."""
    s = np.clip(x, 0, 1) * (n - 1)
    i0 = np.clip(np.floor(s).astype(np.int64), 0, n - 2)
    f = s - i0
    for d in np.ndindex(2, 2, 2):
        j = i0 + d
        yield (j[:, 0] * n + j[:, 1]) * n + j[:, 2], np.prod(np.where(d, f, 1 - f), axis=1)


def sample(table, x):
    """Look up colours x (m, 3) in a (n, n, n, 3) table."""
    flat = table.reshape(-1, 3)
    return sum(w[:, None] * flat[i] for i, w in corners(x, len(table)))


@dataclass
class Lut:
    table: np.ndarray  # (n, n, n, 3), indexed [red][green][blue], values 0..1
    title: str = "LUT"

    @classmethod
    def identity(cls, n=33, title="No look"):
        return cls(nodes(n).reshape(n, n, n, 3), title)

    @classmethod
    def from_function(cls, fn, n=33, title="LUT"):
        return cls(np.clip(fn(nodes(n)), 0, 1).reshape(n, n, n, 3), title)

    @property
    def size(self):
        return len(self.table)

    def __call__(self, x):
        return sample(self.table, x)

    def resized(self, n):
        return self if n == self.size else Lut.from_function(self, n, self.title)

    def apply_image(self, image):
        """Apply to a PIL RGB image (fast, used for the live preview and photo export)."""
        t = self.resized(min(self.size, 65)).table
        flat = t.transpose(2, 1, 0, 3).astype(np.float32).ravel()  # red fastest
        return image.filter(ImageFilter.Color3DLUT(len(t), flat, target_mode="RGB", _copy_table=False))


def to_array(image):
    return np.asarray(image.convert("RGB"), dtype=np.float64).reshape(-1, 3) / 255


def to_image(x, size):
    return Image.fromarray(np.round(np.clip(x, 0, 1) * 255).astype(np.uint8).reshape(size[1], size[0], 3))
