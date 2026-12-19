"""Base class for AEGIS disaster analyzers."""
from abc import ABC, abstractmethod
import numpy as np

class BaseDisasterAnalyzer(ABC):
    disaster_type: str = "generic"
    index_names: tuple = ()

    @staticmethod
    def normalized_diff(a: np.ndarray, b: np.ndarray, valid: np.ndarray) -> np.ndarray:
        af, bf = a.astype("float32"), b.astype("float32")
        denom = af + bf
        out = np.full(af.shape, np.nan, dtype="float32")
        ok = valid & np.isfinite(af) & np.isfinite(bf) & np.isfinite(denom) & (np.abs(denom) > 1e-6)
        out[ok] = (af[ok] - bf[ok]) / denom[ok]
        return out

    @abstractmethod
    def analyze(self, before: dict, after: dict, output_dir: str, **kwargs) -> dict:
        pass
