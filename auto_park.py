"""The source may be parked only after an uninterrupted inactive period."""
class AutoParkDelay:
    def __init__(self, seconds=5):
        self.seconds = seconds
        self.inactive_since = None

    def reset(self):
        self.inactive_since = None

    def due(self, now, *, enabled, cropped, focused, parked, ready):
        if not enabled or not cropped or focused or parked:
            self.reset()
            return False
        if self.inactive_since is None:
            self.inactive_since = now
        return ready and now - self.inactive_since >= self.seconds