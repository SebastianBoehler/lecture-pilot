from dataclasses import dataclass


@dataclass(frozen=True)
class LocalContext:
    user_id: str = "local-owner"


def request_context() -> LocalContext:
    return LocalContext()
