"""A one-page PDF receipt, written by hand (standard Helvetica fonts) so no PDF library is needed.

The built-in fonts have no rupee sign, so amounts are written as "INR 1,234.00"."""

W, H = 595, 842                     # A4 in points
INK, MUTED, LINE, ACCENT = '0.04 0.06 0.05', '0.36 0.42 0.40', '0.88 0.91 0.90', '0 0.38 0.29'


def _t(s):
    """Text for a PDF string: Latin-1 only, with the special characters escaped."""
    s = str(s if s is not None else '').replace('₹', 'INR ').replace('•', '*').replace('—', '-').replace('–', '-').replace('→', 'to')
    s = s.encode('latin-1', 'ignore').decode('latin-1')
    return s.replace('\\', r'\\').replace('(', r'\(').replace(')', r'\)')


# Helvetica advance widths (1/1000 em), close enough to right-align amounts.
_WIDE = {' ': 278, '.': 278, ',': 278, '-': 333, '*': 389, ':': 278, '/': 278, '(': 333, ')': 333, 'I': 278, 'i': 222, 'l': 222,
         'j': 222, 't': 278, 'f': 278, 'r': 333, 'm': 833, 'w': 722, 'M': 833, 'W': 944}


def _width(s, size):
    return sum(_WIDE.get(c, 556 if not c.isupper() else 667) for c in s) * size / 1000


def build(app_name, title, status, total, rows, footer):
    """rows: [(label, value)] — a label of None draws a divider; (label, value, True) is bold."""
    c = []

    def text(x, y, s, size=10, font='F1', rgb=INK):
        c.append(f'BT /{font} {size} Tf {rgb} rg {x:.1f} {y:.1f} Td ({_t(s)}) Tj ET')

    def right(x, y, s, size=10, font='F1', rgb=INK):
        raw = str(s or '').replace('₹', 'INR ').replace('•', '*')
        text(x - _width(raw, size) * (1.06 if font == 'F2' else 1), y, s, size, font, rgb)

    c.append(f'{ACCENT} rg 0 {H - 96} {W} 96 re f')
    text(48, H - 48, app_name, 22, 'F2', '1 1 1')
    text(48, H - 70, 'Payment receipt', 11, 'F1', '0.80 0.95 0.89')
    right(W - 48, H - 58, status, 12, 'F2', '1 1 1')
    y = H - 140
    text(48, y, title[:70], 15, 'F2')
    y -= 34
    text(48, y, total, 26, 'F2', ACCENT)
    y -= 30
    for row in rows:
        label, value = row[0], row[1]
        if label is None:
            c.append(f'{LINE} RG 0.8 w 48 {y:.1f} m {W - 48} {y:.1f} l S')
            y -= 22
            continue
        bold = len(row) > 2 and row[2]
        text(48, y, label, 10, 'F2' if bold else 'F1', INK if bold else MUTED)
        right(W - 48, y, str(value)[:64], 10, 'F2' if bold else 'F1')
        y -= 20
    y = 72
    for line in footer:
        text(48, y, line, 8.5, 'F1', MUTED)
        y -= 13

    stream = '\n'.join(c).encode('latin-1')
    objs = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents 4 0 R '
        f'/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>'.encode(),
        b'<< /Length %d >>\nstream\n%s\nendstream' % (len(stream), stream),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
    ]
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n%s\nendobj\n' % (i, o)
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1)
    for o in offsets:
        out += b'%010d 00000 n \n' % o
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)
    return bytes(out)
