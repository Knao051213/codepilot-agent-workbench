from collections import OrderedDict


class QueryCache:
    def __init__(self, limit):
        self.limit = limit
        self.entries = OrderedDict()

    def put(self, query, value, now, ttl):
        self.entries[query] = (value, now + ttl)
        self.entries.move_to_end(query)
        for key, (_, deadline) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[key]
        if len(self.entries) > self.limit:
            self.entries.popitem(last=False)

    def get(self, query, now):
        value, end = self.entries.get(query, (None, now))
        if end <= now:
            self.entries.pop(query, None)
            return None
        self.entries.move_to_end(query)
        return value
