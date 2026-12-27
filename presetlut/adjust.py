"""Slider adjustments, baked into the LUT."""
from dataclasses import astuple, dataclass

import numpy as np

from .lut import Lut

LUMA = np.array([0.2126, 0.7152, 0.0722])


def to_linear(v):
    return np.where(v <= 0.04045, v / 12.92, ((np.maximum(v, 0) + 0.055) / 1.055) ** 2.4)


def to_srgb(v):
    v = np.clip(v, 0, 1)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


@dataclass
class Adjust:
    """All values run -100..100 with 0 = no change, except strength (0..100, 100 = full look)."""
    strength: float = 100
    exposure: float = 0
    contrast: float = 0
    highlights: float = 0
    shadows: float = 0
    temperature: float = 0
    tint: float = 0
    saturation: float = 0

    @property
    def neutral(self):
        return astuple(self) == astuple(Adjust())

    def bake(self, lut, size=None):
        if self.neutral:
            return lut.resized(size or lut.size)
        return Lut.from_function(lambda x: self.apply(x, lut), size or lut.size, lut.title)

    def apply(self, x, lut):
        s = self.strength / 100
        y = x + (lut(x) - x) * s
        if self.exposure or self.temperature or self.tint:
            t, g = self.temperature / 100 * 0.35, self.tint / 100 * 0.25
            gain = np.exp2(np.array([t + g / 2, -g / 2, -t + g / 2]))
            gain /= gain @ LUMA  # keep brightness when changing colour
            y = to_srgb(to_linear(y) * gain * 2 ** (self.exposure / 50))
        if self.highlights or self.shadows or self.contrast:
            v = np.clip(y, 0, 1)
            luma = (v @ LUMA)[:, None]
            lift = (self.shadows * luma * (1 - luma) ** 3 * 1.6 + self.highlights * luma ** 3 * (1 - luma) * 1.6) / 100
            v = v + lift
            v = np.clip(v, 0, 1)
            c = self.contrast / 100
            y = v + c * ((v * v * (3 - 2 * v)) - v if c > 0 else (v - 0.5) * 0.6)
        if self.saturation:
            luma = (y @ LUMA)[:, None]
            y = luma + (y - luma) * (1 + self.saturation / 100)
        return np.clip(y, 0, 1)
