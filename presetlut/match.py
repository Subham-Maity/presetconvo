"""Build a look from two pictures."""
import numpy as np
from PIL import Image

from .adjust import to_linear, to_srgb
from .lut import Lut, corners, nodes, sample, to_array


class SmoothFit:
    """Least-squares fit of a smooth colour correction from samples x -> residual."""

    def __init__(self, x, smooth, grid=17):
        from scipy import sparse
        from scipy.sparse.linalg import splu
        n, m = len(x), grid
        cols, vals = zip(*corners(x, m))
        A = sparse.csr_matrix((np.concatenate(vals), (np.tile(np.arange(n), 8), np.concatenate(cols))), (n, m ** 3))
        D = sparse.diags([-1.0, 1.0], [0, 1], (m - 1, m), dtype=float)
        I = sparse.identity(m)
        k = lambda a, b, c: sparse.kron(sparse.kron(a, b), c)
        G = sparse.vstack([k(D, I, I), k(I, D, I), k(I, I, D)])  # neighbouring colours change alike
        self.x, self.grid, self.At = x, m, A.T
        self.solve = splu((A.T @ A + smooth * n / m ** 3 * (G.T @ G)).tocsc()).solve

    def __call__(self, base, y):
        """Correct the table `base` so that x maps to y."""
        m, n = self.grid, len(base)
        R = self.solve(self.At @ (y - sample(base, self.x))).reshape(m, m, m, 3)
        return np.clip(base + sample(R, nodes(n)).reshape(base.shape), 0, 1)


def _structure(image):
    g = np.asarray(image.convert("L").resize((96, 96), Image.BOX), float)
    return np.concatenate([np.diff(g, axis=0).ravel(), np.diff(g, axis=1).ravel()])


def same_scene(a, b):
    """True if both pictures show the same shot (an edited copy)."""
    if abs(a.width / a.height - b.width / b.height) > 0.02:
        return False
    x, y = _structure(a), _structure(b)
    if x.std() < 1e-6 or y.std() < 1e-6:
        return False
    return abs(np.corrcoef(x, y)[0, 1]) > 0.6


def lut_from_pair(before, after, size=33, title="Matched"):
    """Same shot before and after editing: recover the exact colour change."""
    w, h = before.size
    s = min(1, 900 / max(w, h), 900 / max(after.size))
    dim = max(1, round(w * s)), max(1, round(h * s))
    x, y = (to_array(i.convert("RGB").resize(dim, Image.BOX)) for i in (before, after))
    if len(x) > 200_000:
        k = np.random.default_rng(0).choice(len(x), 200_000, replace=False)
        x, y = x[k], y[k]
    X = np.hstack([x, np.ones((len(x), 1))])
    A = np.linalg.lstsq(X.T @ X + 1e-3 * len(x) * np.eye(4),
                        X.T @ y + 1e-3 * len(x) * np.eye(4)[:, :3], rcond=None)[0]
    base = np.clip(nodes(size) @ A[:3] + A[3], 0, 1).reshape(size, size, size, 3)
    return Lut(SmoothFit(x, smooth=0.05)(base, y), title)


_RGB_LMS = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
                     [0.0883024619, 0.2817188376, 0.6299787005]])
_LMS_LAB = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
                     [0.0259040371, 0.7827717662, -0.8086757660]])


def to_oklab(rgb):
    return np.cbrt(to_linear(rgb) @ _RGB_LMS.T) @ _LMS_LAB.T


def from_oklab(lab):
    return to_srgb((lab @ np.linalg.inv(_LMS_LAB).T) ** 3 @ np.linalg.inv(_RGB_LMS).T)


def lut_from_reference(source, reference, size=33, title="Matched"):
    """Different pictures: give the source the brightness, contrast and colour mood of the reference."""
    def stats(image):
        i = image.convert("RGB").copy()
        i.thumbnail((400, 400))
        v = to_oklab(to_array(i))
        return v.mean(0), np.cov(v.T) + np.eye(3) * 1e-5

    def root(m, p=0.5):
        w, v = np.linalg.eigh(m)
        return (v * np.maximum(w, 1e-9) ** p) @ v.T

    (ma, ca), (mb, cb) = stats(source), stats(reference)
    ra, ia = root(ca), root(ca, -0.5)
    T = ia @ root(ra @ cb @ ra) @ ia  # smoothest linear map between the two colour clouds
    w, v = np.linalg.eigh((T + T.T) / 2)
    T = (v * np.clip(w, 0.35, 2.5)) @ v.T  # no extreme stretching
    return Lut.from_function(lambda x: from_oklab((to_oklab(x) - ma) @ T.T + mb), size, title)


def lut_from_pictures(left, right, size=33, title="Matched"):
    """Returns (lut, True if the pictures are the same shot)."""
    same = same_scene(left, right)
    return (lut_from_pair if same else lut_from_reference)(left, right, size, title), same
