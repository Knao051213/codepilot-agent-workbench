from .identity import identifier


def pack(chunks, budget):
    """Pack whole chunks in ranked order. Include separators in cost."""
    chosen = []
    seen = set()
    for chunk in chunks:
        key = identifier(chunk)
        text = chunk["text"].strip()
        cost = len(text) + (2 if chosen else 0)
        if not text or key in seen or cost > budget:
            continue
        seen.add(key)
        chosen.append(text)
        budget -= cost
    return "\n\n".join(chosen)
