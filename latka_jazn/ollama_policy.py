"""Native Ollama options, shared by conversation and diagnostic requests."""


def direct_options(model: str) -> dict[str, bool]:
    """Leave other families alone (some only support named reasoning levels)."""
    return {"think": False} if model.rsplit("/", 1)[-1].casefold().startswith("qwen3") else {}
