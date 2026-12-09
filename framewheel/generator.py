from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class GenerationRequest:
    first_image: Path
    last_image: Path
    prompt: str
    duration: int
    width: int
    height: int
    fps: int
    seed: int
    previous_latent: Path | None
    overlap: int
    destination: Path
    next_latent: Path | None = None
    skip_image_if_latent: bool = False


@dataclass(frozen=True)
class GenerationResult:
    video: Path
    latent: Path


class Generator(ABC):
    @abstractmethod
    def generate(self, request: GenerationRequest, progress: Callable[[str], None]) -> GenerationResult:
        """Produce video and latent files for one fragment."""
