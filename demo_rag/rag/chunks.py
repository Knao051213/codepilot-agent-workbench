def windows(tokens, size=4, overlap=1):
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("invalid overlap")
    result = []
    for start in range(0, len(tokens), size - overlap):
        end = start + size
        result.append(tokens[start:end])
        if end >= len(tokens):
            break
    return result
