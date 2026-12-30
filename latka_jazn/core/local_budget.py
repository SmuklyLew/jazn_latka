"""Local 27B measurements ~4.3 tokens/s. Include cold start and prompt prefill."""
def qwen_budget(tokens: str, model: str = "") -> int:
    try:
        cap = int(tokens)
    except ValueError:
        cap = 800
    # The 27B cold CPU probe processed ~17 prompt tokens/s for ~4.5k input.
    # Reserve 45 s for startup and 270 s for prefill, then bound decoding.
    startup_and_prompt = 315 if ":27b" in model.lower() else 85
    return min(540, max(135, startup_and_prompt + (max(0, cap) + 3) // 4))
