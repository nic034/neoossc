"""Known 1.22 families for the controller regression fixtures."""
PHASE_LABELS = ("n4syncu", "n4syncv", "n4syncy", "n4syncz", "n4hdr1", "n4hdr2", "n4hdr3")
RGB_PHASE = ("n4synct",) + PHASE_LABELS
HOME_TUNE = ("n4syncm",) + RGB_PHASE
PASSIVE_HINTS = ("n4syncx",) + HOME_TUNE
PROGRESSIVE_ONLY = ("n4sync", "n4syncp", "n4syncr", "n4syncw") + PASSIVE_HINTS
CENTERED_QR = ("n4syncy", "n4syncz", "n4hdr1", "n4hdr2", "n4hdr3")


def suffix_of(image):
    with image.open("rb") as stream:
        stream.seek(6)
        return stream.read(8).split(b"\0", 1)[0].decode("ascii", "replace")
