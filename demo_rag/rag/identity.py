def identifier(chunk):
    """Same document may have distinct pages."""
    return chunk["id"], chunk["page"]
