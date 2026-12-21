import re


def reindex(text, sources):
    """Use first mention order, leave out-of-bounds numbers untouched."""
    mapping = {}
    def replace(match):
        index = int(match[1])
        if index < 1 or index > len(sources):
            return match[0]
        if index not in mapping:
            mapping[index] = len(mapping) + 1
        return f"[{mapping[index]}]"
    revised = re.sub(r"\[([0-9]+)\]", replace, text)
    return revised, [sources[i - 1] for i in mapping]
