"""Coalesce continuous samples between ordered avatar state changes."""

class RenderCommands:
    continuous = frozenset(("audio","gaze","workAim","cursorPlay","walkDistance","jumpFrame","seatShift"))

    def __init__(self):
        self.items = []
        self.samples = {}

    def add(self, method, args):
        if method in self.continuous:
            index = self.samples.get(method)
            if index is not None:
                if method in ("walkDistance", "seatShift"):
                    args = (self.items[index][1][0]+args[0], *args[1:])
                self.items[index] = (method, args)
                return
            self.samples[method] = len(self.items)
        else:
            self.samples.clear()
        self.items.append((method, args))

    def take(self):
        items, self.items = self.items, []
        self.samples.clear()
        return items
