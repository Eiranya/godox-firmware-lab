"""Extend the official LVGL group fonts using glyphs in the same firmware."""

import struct


def font_with_fallback(image, primary, fallback):
    original = primary - image.base
    descriptor = bytearray(image.data[original:original + 28])
    assert struct.unpack_from("<I", descriptor, 20)[0] == 0
    struct.pack_into("<I", descriptor, 20, fallback)
    return image.base + image.reserve(descriptor, "Keep the official group glyphs and add a fallback")


def extend_group_font(image, primary, donor, missing, bpp=4, *, f_adjustment=None,
                      match_letter=None, reuse_bitmap=False):
    fallback = scaled_group_font(image, primary, donor, missing, bpp,
                                 f_adjustment=f_adjustment, match_letter=match_letter,
                                 reuse_bitmap=reuse_bitmap)
    return font_with_fallback(image, primary, fallback)


def scaled_group_font(image, primary, donor, characters, bpp=4, *, f_adjustment=None,
                      match_letter=None, reuse_bitmap=False):
    def read(address, size):
        offset = address - image.base
        assert 0 <= offset <= len(image.data) - size
        return image.data[offset:offset + size]

    def descriptor(font):
        pointer = struct.unpack("<I", read(font + 16, 4))[0]
        bitmap, glyphs, maps, _, kern_scale, flags, _ = struct.unpack(
            "<IIIIHHI", read(pointer, 24)
        )
        assert flags & 0xfe00 == 0x0800  # Four bits per pixel, stored raw.
        return bitmap, glyphs, maps, kern_scale, flags & 0x1ff

    bitmap, glyphs, maps, kern_scale, map_count = descriptor(donor)
    primary_line, primary_base = struct.unpack("<hh", read(primary + 8, 4))
    source_line, source_base = struct.unpack("<hh", read(donor + 8, 4))

    def glyph_id(point, maps, map_count):
        for offset in range(0, 20 * map_count, 20):
            start, length, first, unicode_list, _, count, kind = struct.unpack(
                "<IHHIIHBx", read(maps + offset, 20)
            )
            if not start <= point < start + length:
                continue
            assert kind == 3  # Sparse map with sequential glyph IDs.
            offsets = struct.unpack(f"<{count}H", read(unicode_list, 2 * count))
            if point - start in offsets:
                return first + offsets.index(point - start)
        raise ValueError(f"The official font has no glyph for {chr(point)!r}")

    large_records = image.model == "iT32"
    layout = "<IIHHhh" if large_records else "<IBBbb"
    record_size = struct.calcsize(layout)
    if match_letter:
        _, target_glyphs, target_maps, _, target_map_count = descriptor(primary)
        target_id = glyph_id(ord(match_letter), target_maps, target_map_count)
        target = struct.unpack(layout, read(target_glyphs + record_size * target_id, record_size))
        target_height, _, target_bottom = target[-3:]
    assert bpp in (2, 4)
    assert not reuse_bitmap or (bpp == 4 and match_letter and not f_adjustment)
    samples_per_byte = 8 // bpp
    max_sample = (1 << bpp) - 1
    bitmaps = bytearray()
    records = bytearray(record_size)
    for letter in characters:
        scale, rise = f_adjustment if letter == "F" and f_adjustment is not None else (1, 0)
        index = glyph_id(ord(letter), maps, map_count)
        record = struct.unpack(layout, read(glyphs + record_size * index, record_size))
        if large_records:
            index, advance, width, height, x_offset, y_offset = record
        else:
            packed, width, height, x_offset, y_offset = record
            index, advance = packed & 0xfffff, packed >> 20
        match_ink = match_letter and (letter != "F" or f_adjustment is None)
        factor = target_height / height if match_ink else primary_line / source_line
        if reuse_bitmap:
            # These donor glyphs have the same cap height to within one pixel.
            # Keep the original bold bitmap and adjust its bearing in the badge.
            assert abs(height - target_height) <= 1
            center = round((advance / 16 - width) / 2)
            head = (index, advance) if large_records else (advance << 20 | index,)
            records.extend(struct.pack(layout, *head, width, min(height, target_height), center, target_bottom))
            continue
        packed = read(bitmap + index, (width * height + 1) // 2)
        src = [level for pair in packed for level in (pair >> 4, pair & 15)]
        dst_w, dst_h = round(width * factor * scale), round(height * factor * scale)
        resized = []
        for y in range(dst_h):
            y0, y1 = y * height / dst_h, (y + 1) * height / dst_h
            for x in range(dst_w):
                x0, x1 = x * width / dst_w, (x + 1) * width / dst_w
                coverage = 0
                for row in range(int(y0), min(height, int(y1) + 1)):
                    overlap_y = min(y1, row + 1) - max(y0, row)
                    for col in range(int(x0), min(width, int(x1) + 1)):
                        overlap_x = min(x1, col + 1) - max(x0, col)
                        coverage += src[row * width + col] * overlap_x * overlap_y
                resized.append(round(coverage * max_sample / (15 * (x1 - x0) * (y1 - y0))))
        resized.extend([0] * (-len(resized) % samples_per_byte))
        advance = round(advance * factor * scale)
        head = (len(bitmaps), advance) if large_records else (advance << 20 | len(bitmaps),)
        baseline = round((y_offset - source_base) * factor + primary_base) + rise
        bearing = round(x_offset * factor * scale)
        if match_ink:
            baseline = target_bottom
            bearing = round((advance / 16 - dst_w) / 2)
        records.extend(struct.pack(layout, *head, dst_w, dst_h, bearing,
                                   min(primary_base, baseline)))
        for index in range(0, len(resized), samples_per_byte):
            byte = 0
            for sample in resized[index:index + samples_per_byte]:
                byte = byte << bpp | sample
            bitmaps.append(byte)

    base = image.base + image.free
    glyph_table = (len(bitmaps) + 3) & ~3
    unicode_table = glyph_table + len(records)
    first = ord(characters[0])
    distance = [ord(c) - first for c in characters]
    assert distance == sorted(set(distance))
    unicode_data = struct.pack(f"<{len(distance)}H", *distance)
    cmap = (unicode_table + len(unicode_data) + 3) & ~3
    font_data = cmap + 20
    extra_font = font_data + 24
    ornament = bytes(read(primary, 16))
    payload = bytes(bitmaps).ljust(glyph_table, b"\0") + records + unicode_data
    payload = payload.ljust(cmap, b"\0")
    payload += struct.pack("<IHHIIHBx", first, distance[-1] + 1, 1,
                           base + unicode_table, 0, len(distance), 3)
    payload += struct.pack("<IIIIHHI", bitmap if reuse_bitmap else base, base + glyph_table, base + cmap, 0,
                           kern_scale, bpp << 9 | 1, 0)
    payload += ornament + struct.pack("<III", base + font_data, 0, 0)
    offset = image.reserve(payload, "Extend the official bold group font with matching native glyphs")
    return image.base + offset + extra_font
