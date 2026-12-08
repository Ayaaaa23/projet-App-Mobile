from typing import Protocol


class MusicServiceError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class MusicService(Protocol):
    def generate_instrumental(self, prompt: str) -> bytes: ...
