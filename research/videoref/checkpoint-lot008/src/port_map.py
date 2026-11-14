"""Cyclone V physical-port to routing-node conversion.

This is a small, dependency-free Python port of the valid-domain formulas in
Mistral ``libmistral/cv-rmux.cc::pnode_to_rnode`` at the pinned revision.
It converts names already emitted by Mistral; it does not infer application
semantics and it is not a hardware polarity measurement.
"""

import re


_PNODE_RE = re.compile(
    r"(LAB|MLAB|DSP|M10K)\.(\d+)\.(\d+)(?:\.(\d+))?"
    r":([A-Z0-9_]+)(?:\.(\d+))?"
)


def _raw(kind, x, y, z):
    return f"{kind}.{x:03}.{y:03}.{z:04}"


def parse_pnode(name):
    match = _PNODE_RE.fullmatch(name)
    if not match:
        return None
    block, x, y, bank, port, pin = match.groups()
    return block, int(x), int(y), -1 if bank is None else int(bank), port, -1 if pin is None else int(pin)


def pnode_to_raw(name):
    """Return the Mistral raw routing-node name, or ``None`` if unsupported.

    All array-backed M10K domains are checked before indexing.  This is stricter
    than the upstream C++ caller contract and makes malformed evidence fail
    closed instead of reading beyond a table.
    """
    parsed = parse_pnode(name)
    if parsed is None:
        return None
    block, x, y, bank, port, pin = parsed

    if block in ("LAB", "MLAB"):
        if 0 <= bank < 10 and pin == -1:
            outputs = ("E0", "F0", "A", "B", "C", "D", "E1", "F1")
            inputs = ("FFT0", "FFT1", "FFB0", "FFB1")
            locals_ = ("FFT1L", "FFB1L")
            if port in outputs:
                return _raw("GOUT", x, y, 8 * bank + outputs.index(port))
            if port in inputs:
                return _raw("GIN", x, y, 4 * bank + inputs.index(port))
            if port in locals_:
                return _raw("LD", x, y, 2 * bank + locals_.index(port))
        if bank == -1 and port == "DATAIN" and 0 <= pin < 4:
            return _raw("GOUT", x, y, 80 + pin)
        if bank == -1 and port == "CLKIN" and 0 <= pin < 2:
            return _raw("TCLK", x, y, pin)
        if bank == -1 and port == "ACLR" and 0 <= pin < 2:
            return _raw("TCLK", x, y, pin + 2)
        return None

    if block == "DSP":
        if port == "DATAIN" and 0 <= bank < 12 and 0 <= pin < 9:
            if bank < 6:
                yy, half = y + 1, bank
            else:
                yy, half = y, bank - 6
            if half <= 2:
                z = 9 * half + pin
            elif half == 3:
                z = pin + 27 if pin <= 2 else 64 - pin
            elif half == 4:
                z = 55 - pin
            else:
                z = 46 - pin
            return _raw("GOUT", x, yy, z)
        if bank == -1 and port == "RESULT" and 0 <= pin < 74:
            if pin <= 17:
                yy, z = y + 1, pin
            elif pin <= 35:
                yy, z = y, pin - 18
            elif pin <= 54:
                yy, z = y + 1, pin - 18
            else:
                yy, z = y, pin - 37
            return _raw("GIN", x, yy, z)
        if bank == -1 and port == "ACLR" and 0 <= pin <= 3:
            if pin <= 1:
                return _raw("TCLK", x, y, 3 + pin)
            return _raw("GOUT", x, y, 37 - (pin - 2))
        scalar = {"NEGATE": 32, "LOADCONST": 33, "ACCUMULATE": 34, "SUB": 35}
        if bank == -1 and pin == -1 and port in scalar:
            return _raw("GOUT", x, y, scalar[port])
        if bank == -1 and port == "ENABLE" and 0 <= pin < 3:
            return _raw("GOUT", x, y + 1, 37 - 2 * pin)
        if bank == -1 and port == "UNK_IN" and pin >= 0:
            return _raw("GOUT", x, y + 1 if pin >= 64 else y, pin - 64 if pin >= 64 else pin)
        if bank == -1 and port == "CLKIN" and 0 <= pin <= 5:
            if pin <= 2:
                return _raw("TCLK", x, y, pin)
            return _raw("GOUT", x, y + 1, 36 - 2 * (pin - 3))
        return None

    if block == "M10K" and bank == -1:
        if port == "BYTEENABLEA" and 0 <= pin < 2:
            return _raw("GOUT", x, y, pin)
        if port == "BYTEENABLEB" and 0 <= pin < 2:
            return _raw("GOUT", x, y, pin + 23)
        if port == "ENABLE" and 0 <= pin < 4:
            return _raw("GOUT", x, y, pin + 18 if pin < 2 else pin + 37)
        if port == "ACLR" and 0 <= pin < 2:
            return _raw("GOUT", x, y, 6 if pin == 0 else 29)
        if port == "RDEN" and 0 <= pin < 2:
            return _raw("GOUT", x, y, 20 if pin == 0 else 41)
        if port == "WREN" and 0 <= pin < 2:
            return _raw("GOUT", x, y, 17 if pin == 0 else 38)
        if port == "ADDRSTALLA" and pin == -1:
            return _raw("GOUT", x, y, 7)
        if port == "ADDRSTALLB" and pin == -1:
            return _raw("GOUT", x, y, 8)
        if port == "ADDRA" and 0 <= pin < 12:
            z = (42, 2, 3, 4, 9, 10, 11, 12, 13, 14, 15, 16)[pin]
            return _raw("GOUT", x, y, z)
        if port == "ADDRB" and 0 <= pin < 12:
            z = (64, 27, 26, 25, 37, 36, 35, 34, 33, 32, 31, 30)[pin]
            return _raw("GOUT", x, y, z)
        if port == "DATAAIN" and 0 <= pin < 20:
            z = (43, 47, 51, 55, 59, 63, 80, 76, 72, 68, 45, 49, 53, 57, 61, 82, 78, 74, 70, 66)[pin]
            return _raw("GOUT", x, y, z)
        if port == "DATABIN" and 0 <= pin < 20:
            z = (44, 48, 52, 56, 60, 83, 79, 75, 71, 67, 46, 50, 54, 58, 62, 81, 77, 73, 69, 65)[pin]
            return _raw("GOUT", x, y, z)
        if port == "DATAAOUT" and 0 <= pin < 20:
            return _raw("GIN", x, y, pin)
        if port == "DATABOUT" and 0 <= pin < 20:
            return _raw("GIN", x, y, pin + 20)
        if port == "CLKIN" and 0 <= pin < 8:
            if pin < 6:
                return _raw("TCLK", x, y, pin)
            return _raw("GOUT", x, y, 5 if pin == 6 else 28)
    return None
