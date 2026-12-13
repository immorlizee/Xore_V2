# @schema: {"inputs":[{"name":"text","type":"string","required":true,"default":"Xore_V2 二维码联调测试","description":"要编码为二维码的文本"}],"outputs":[{"name":"result","type":"url","description":"二维码 PNG 的静态地址 /files/{id}"}]}
"""Xore_V2 测试工作流代码模块：纯标准库把文本编码为 QR 码 PNG，产出静态 url。

沙箱约束：仅允许 math/json/statistics/decimal/random/re/datetime/time/zlib/struct/base64。
文件通道：xore.put_file(base64, filename, mime) -> /files/{id}，由父进程隔离写入。
"""
import base64
import struct
import zlib


def _qr_png(text, scale=8, quiet=4):
    """QR Code Model 2, byte mode, ECC level L, versions 1-6. Returns PNG bytes."""
    EXP = [0] * 512
    LOG = [0] * 256
    _x = 1
    for _i in range(255):
        EXP[_i] = _x
        LOG[_x] = _i
        _x = _x << 1
        if _x & 0x100:
            _x ^= 0x11D
    for _i in range(255, 512):
        EXP[_i] = EXP[_i - 255]

    def gf_mul(a, b):
        if a == 0 or b == 0:
            return 0
        return EXP[LOG[a] + LOG[b]]

    def rs_gen(n):
        poly = [1]
        for i in range(n):
            root = EXP[i]
            new = [0] * (len(poly) + 1)
            for j, coef in enumerate(poly):
                new[j] ^= coef
                new[j + 1] ^= gf_mul(coef, root)
            poly = new
        return poly

    def rs_ecc(data, n):
        gen = rs_gen(n)
        res = [0] * n
        for b in data:
            factor = b ^ res[0]
            res = res[1:] + [0]
            for i in range(n):
                res[i] ^= gf_mul(gen[i + 1], factor)
        return res

    blocks_spec = {1: (26, 7, 1), 2: (44, 10, 1), 3: (70, 15, 1),
                   4: (100, 20, 1), 5: (134, 26, 1), 6: (172, 18, 2)}
    payload = text.encode("utf-8")
    version = None
    for v in sorted(blocks_spec):
        total, ecc, nb = blocks_spec[v]
        dc = total - ecc * nb
        if len(payload) <= dc - 2:
            version, ecc, nb, data_cw = v, ecc, nb, dc
            break
    if version is None:
        raise ValueError("text too long for QR demo (max 134 bytes in UTF-8)")

    bits = []
    def put(value, count):
        for i in range(count - 1, -1, -1):
            bits.append((value >> i) & 1)
    put(4, 4)                      # byte mode
    put(len(payload), 8)           # character count (versions 1-9)
    for byte in payload:
        put(byte, 8)
    put(0, min(4, data_cw * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    pad = [0xEC, 0x11]
    idx = 0
    while len(bits) < data_cw * 8:
        put(pad[idx % 2], 8)
        idx += 1
    cw = []
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        cw.append(byte)

    short_blocks = nb - (data_cw % nb)
    short_len = data_cw // nb
    blocks = []
    pos = 0
    for i in range(nb):
        length = short_len + (0 if i < short_blocks else 1)
        blocks.append(cw[pos:pos + length])
        pos += length
    ecc_blocks = [rs_ecc(b, ecc) for b in blocks]
    codewords = []
    for i in range(short_len + 1):
        for b in blocks:
            if i < len(b):
                codewords.append(b[i])
    for i in range(ecc):
        for e in ecc_blocks:
            codewords.append(e[i])

    size = 17 + 4 * version
    mat = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def finder(r0, c0):
        for r in range(-1, 8):
            for c in range(-1, 8):
                rr, cc = r0 + r, c0 + c
                if 0 <= rr < size and 0 <= cc < size:
                    dark = (0 <= r <= 6 and 0 <= c <= 6 and
                            (r in (0, 6) or c in (0, 6) or (2 <= r <= 4 and 2 <= c <= 4)))
                    mat[rr][cc] = 1 if dark else 0
                    reserved[rr][cc] = True
    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)

    for i in range(8, size - 8):
        mat[6][i] = 1 if i % 2 == 0 else 0
        reserved[6][i] = True
        mat[i][6] = 1 if i % 2 == 0 else 0
        reserved[i][6] = True

    align = {2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34]}.get(version, [])
    for r in align:
        for c in align:
            if (r <= 8 and c <= 8) or (r <= 8 and c >= size - 9) or (r >= size - 9 and c <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    mat[r + dr][c + dc] = 0 if max(abs(dr), abs(dc)) == 1 else 1
                    reserved[r + dr][c + dc] = True

    mat[size - 8][8] = 1
    reserved[size - 8][8] = True
    for i in range(9):
        reserved[8][i] = True
        reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True
        reserved[i][8] = True

    data_bits = []
    for byte in codewords:
        for i in range(7, -1, -1):
            data_bits.append((byte >> i) & 1)
    idx = 0
    right = size - 1
    up = True
    while right >= 1:
        if right == 6:
            right = 5
        for v in range(size):
            row = size - 1 - v if up else v
            for col in (right, right - 1):
                if not reserved[row][col]:
                    mat[row][col] = data_bits[idx] if idx < len(data_bits) else 0
                    idx += 1
        up = not up
        right -= 2

    def mask_on(m, r, c):
        return [
            (r + c) % 2 == 0, r % 2 == 0, c % 3 == 0, (r + c) % 3 == 0,
            (r // 2 + c // 3) % 2 == 0, (r * c) % 2 + (r * c) % 3 == 0,
            ((r * c) % 2 + (r * c) % 3) % 2 == 0,
            ((r + c) % 2 + (r * c) % 3) % 2 == 0,
        ][m]

    def fill_format(mask):
        d = (1 << 3) | mask         # ECC level L = 01
        rem = d << 10
        for i in range(14, 9, -1):
            if rem & (1 << i):
                rem ^= 0x537 << (i - 10)
        bits = ((d << 10) | rem) ^ 0x5412
        def bit(i):
            return (bits >> i) & 1
        for i in range(6):
            mat[8][i] = bit(i)
        mat[8][7] = bit(6)
        mat[8][8] = bit(7)
        mat[7][8] = bit(8)
        for i in range(9, 15):
            mat[14 - i][8] = bit(i)
        for i in range(8):
            mat[size - 1 - i][8] = bit(i)
        for i in range(8, 15):
            mat[8][size - 16 + i] = bit(i)

    def penalty():
        score = 0
        lines = list(mat) + [[mat[r][c] for r in range(size)] for c in range(size)]
        for line in lines:
            run = 1
            for i in range(1, size):
                if line[i] == line[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        score += 3 + run - 5
                    run = 1
            if run >= 5:
                score += 3 + run - 5
        for r in range(size - 1):
            for c in range(size - 1):
                value = mat[r][c]
                if mat[r][c + 1] == value and mat[r + 1][c] == value and mat[r + 1][c + 1] == value:
                    score += 3
        pat_a = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0]
        pat_b = [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
        for line in lines:
            for i in range(size - 10):
                seg = line[i:i + 11]
                if seg == pat_a or seg == pat_b:
                    score += 40
        dark = sum(sum(row) for row in mat)
        score += 10 * (abs(dark * 20 - size * size * 10) // (size * size))
        return score

    best = None
    for m in range(8):
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and mask_on(m, r, c):
                    mat[r][c] ^= 1
        fill_format(m)
        score = penalty()
        if best is None or score < best[0]:
            best = (score, m, [row[:] for row in mat])
        for r in range(size):
            for c in range(size):
                if not reserved[r][c] and mask_on(m, r, c):
                    mat[r][c] ^= 1
    mat = best[2]

    modules = size + 2 * quiet
    px = modules * scale
    raw = []
    for y in range(px):
        raw.append(0)
        my = y // scale
        for x in range(px):
            mx = x // scale
            in_qr = quiet <= mx < quiet + size and quiet <= my < quiet + size
            dark = in_qr and mat[my - quiet][mx - quiet] == 1
            raw.extend((0, 0, 0) if dark else (255, 255, 255))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", px, px, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + chunk(b"IEND", b""))


text = inputs.get("text", "Xore_V2 二维码联调测试")
png = _qr_png(text)
result = xore.put_file(base64.b64encode(png).decode("ascii"), "qrcode.png", "image/png")
