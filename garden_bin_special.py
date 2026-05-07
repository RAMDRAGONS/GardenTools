#!/usr/bin/env python3
"""
garden_bin_special.py - Specialized viewing and editing for non-parameter .bin files

Works with garden_bin.py's JSON intermediate format. Provides enhanced
visualization and batch editing for files that benefit from specialized tools:

- Strc/data grid files (16×16 collision/placement grids)
- FgData room/field layout files (tile maps with item/furniture placement)
- TemplateData terrain templates
- MyDesign palette files (RGB565 color tables)
- MyDesign texture files (ETC1/A4 raw textures)
- Sound/ASR speech recognition data
- Compressed archives (LZ11 DARC)

Usage:
  Viewing:
    python3 garden_bin_special.py view <file.bin>           Auto-detect and view
    python3 garden_bin_special.py grid <strc.bin>           Strc grid visual map
    python3 garden_bin_special.py palette <palette.bin>     Palette color display
    python3 garden_bin_special.py info <file.bin>           Generic file info

  Editing (operates on JSON files from garden_bin.py):
    python3 garden_bin_special.py edit-grid <grid.json> <row,col> <field>=<value> ...
    python3 garden_bin_special.py edit-palette <pal.json> <index> <r> <g> <b>
    python3 garden_bin_special.py clear-grid <grid.json>              Clear all cells
    python3 garden_bin_special.py fill-grid <grid.json> <r1,c1> <r2,c2> <field>=<val>
    python3 garden_bin_special.py copy-grid <grid.json> <r1,c1> <r2,c2> <dr,dc>

  Batch operations:
    python3 garden_bin_special.py batch-view <romfs_dir> <type>       View all of type
    python3 garden_bin_special.py analyze-grids <romfs_dir>           Grid stats summary

  Pipeline (bin → json → edit → json → bin):
    python3 garden_bin.py deserialize romfs/Strc/data/file.bin out.json
    python3 garden_bin_special.py edit-grid out.json 3,4 height_nw=16912 flags=0x4002
    python3 garden_bin.py serialize out.json modified.bin
"""

import struct
import sys
import os
import json
import copy
from pathlib import Path


# ============================================================================
# STRC GRID - VIEW
# ============================================================================

def view_strc_grid(file_path):
    """Display a Strc/data grid file as a visual 16×16 map.
    Accepts either a .bin file (raw binary) or .json file (garden_bin.py output)."""

    grid_data = _load_grid(file_path)
    if grid_data is None:
        return

    name = os.path.basename(file_path)
    print(f"=== Structure Grid: {name} ===")
    print(f"Format: 16×16 grid, 10 bytes per cell")
    print(f"Fields: height_nw, height_ne, height_sw, height_se, flags")
    print()

    print("Visual map (. = empty, H = height, F = flags, # = both):")
    print("   " + " ".join(f"{c:X}" for c in range(16)))
    for row in range(16):
        line = f"{row:X}: "
        for col in range(16):
            cell = grid_data[row][col]
            has_h = any(cell.get(k, 0) != 0 for k in
                        ['height_nw', 'height_ne', 'height_sw', 'height_se'])
            has_f = cell.get('flags', 0) != 0

            if has_h and has_f:
                line += "# "
            elif has_h:
                line += "H "
            elif has_f:
                line += "F "
            else:
                line += ". "
        print(line)

    # Details for non-empty cells
    non_empty = []
    for row in range(16):
        for col in range(16):
            cell = grid_data[row][col]
            has_data = (any(cell.get(k, 0) != 0 for k in
                           ['height_nw', 'height_ne', 'height_sw', 'height_se'])
                        or cell.get('flags', 0) != 0)
            if has_data:
                non_empty.append((row, col, cell))

    if non_empty:
        print(f"\nNon-empty cells ({len(non_empty)}):")
        for row, col, cell in non_empty:
            h = (cell.get('height_nw', 0), cell.get('height_ne', 0),
                 cell.get('height_sw', 0), cell.get('height_se', 0))
            f = cell.get('flags', 0)
            print(f"  [{row:X},{col:X}] heights=({h[0]},{h[1]},{h[2]},{h[3]}) "
                  f"flags=0x{f:04X}")
    else:
        print("\nAll cells are empty.")


def _load_grid(file_path):
    """Load grid data from either .bin or .json. Returns 16×16 list of dicts."""
    if file_path.endswith('.json'):
        with open(file_path) as f:
            data = json.load(f)
        return data.get('grid', [])
    else:
        with open(file_path, 'rb') as f:
            raw = f.read()
        if len(raw) != 2560:
            print(f"ERROR: Expected 2560 bytes for strc grid, got {len(raw)}")
            return None
        grid = []
        for row in range(16):
            row_data = []
            for col in range(16):
                off = (row * 16 + col) * 10
                h = struct.unpack_from('<HHHH', raw, off)
                flags = struct.unpack_from('<H', raw, off + 8)[0]
                row_data.append({
                    'height_nw': h[0], 'height_ne': h[1],
                    'height_sw': h[2], 'height_se': h[3],
                    'flags': flags
                })
            grid.append(row_data)
        return grid


# ============================================================================
# STRC GRID - EDIT
# ============================================================================

def edit_grid_cell(json_path, row, col, **kwargs):
    """Edit a single cell in a strc grid JSON file.
    kwargs: height_nw, height_ne, height_sw, height_se, flags."""
    with open(json_path) as f:
        data = json.load(f)

    grid = data.get('grid', [])
    if row < 0 or row >= len(grid) or col < 0 or col >= len(grid[0]):
        print(f"ERROR: Cell [{row},{col}] out of range")
        return False

    cell = grid[row][col]
    for key, val in kwargs.items():
        if key in ('height_nw', 'height_ne', 'height_sw', 'height_se', 'flags'):
            cell[key] = val
        else:
            print(f"WARNING: Unknown field '{key}', ignoring")

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Updated [{row:X},{col:X}]: {kwargs}")
    return True


def clear_grid(json_path):
    """Clear all cells in a strc grid to default (all zeros)."""
    with open(json_path) as f:
        data = json.load(f)

    for row in data.get('grid', []):
        for cell in row:
            cell['height_nw'] = 0
            cell['height_ne'] = 0
            cell['height_sw'] = 0
            cell['height_se'] = 0
            cell['flags'] = 0

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Cleared all 256 cells in {json_path}")


def fill_grid_rect(json_path, r1, c1, r2, c2, **kwargs):
    """Fill a rectangular region of the grid with specified values."""
    with open(json_path) as f:
        data = json.load(f)

    grid = data.get('grid', [])
    count = 0
    for row in range(min(r1, r2), max(r1, r2) + 1):
        for col in range(min(c1, c2), max(c1, c2) + 1):
            if 0 <= row < len(grid) and 0 <= col < len(grid[0]):
                for key, val in kwargs.items():
                    if key in ('height_nw', 'height_ne', 'height_sw',
                               'height_se', 'flags'):
                        grid[row][col][key] = val
                count += 1

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Filled {count} cells [{r1},{c1}]-[{r2},{c2}]: {kwargs}")


def copy_grid_rect(json_path, r1, c1, r2, c2, dr, dc):
    """Copy a rectangular region to a new position (offset by dr, dc)."""
    with open(json_path) as f:
        data = json.load(f)

    grid = data.get('grid', [])
    # Read source cells first
    source = {}
    for row in range(min(r1, r2), max(r1, r2) + 1):
        for col in range(min(c1, c2), max(c1, c2) + 1):
            if 0 <= row < len(grid) and 0 <= col < len(grid[0]):
                source[(row, col)] = copy.deepcopy(grid[row][col])

    # Write to destination
    count = 0
    for (row, col), cell in source.items():
        nr, nc = row + dr, col + dc
        if 0 <= nr < len(grid) and 0 <= nc < len(grid[0]):
            grid[nr][nc] = cell
            count += 1

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Copied {count} cells from [{r1},{c1}]-[{r2},{c2}] to offset ({dr},{dc})")


# ============================================================================
# MYDESIGN PALETTE - VIEW
# ============================================================================

def view_palette(file_path):
    """Display MyDesign palette colors from .bin or .json."""
    if file_path.endswith('.json'):
        with open(file_path) as f:
            data = json.load(f)
        colors = data.get('colors', [])
        print(f"=== MyDesign Palette: {os.path.basename(file_path)} ===")
        print(f"Colors: {len(colors)}")
        print()
        for i, c in enumerate(colors):
            r5, g6, b5 = c.get('r5', 0), c.get('g6', 0), c.get('b5', 0)
            r8 = (r5 << 3) | (r5 >> 2)
            g8 = (g6 << 2) | (g6 >> 4)
            b8 = (b5 << 3) | (b5 >> 2)
            raw = c.get('raw', 0)
            print(f"  [{i:3d}] 0x{raw:04X}  R={r8:3d} G={g8:3d} B={b8:3d} "
                  f"\033[48;2;{r8};{g8};{b8}m    \033[0m")
            if (i + 1) % 16 == 0:
                print()
    else:
        with open(file_path, 'rb') as f:
            raw_data = f.read()
        num_colors = len(raw_data) // 2
        print(f"=== MyDesign Palette: {os.path.basename(file_path)} ===")
        print(f"Colors: {num_colors}")
        print()
        for i in range(num_colors):
            rgb565 = struct.unpack_from('<H', raw_data, i * 2)[0]
            r5 = (rgb565 >> 11) & 0x1F
            g6 = (rgb565 >> 5) & 0x3F
            b5 = rgb565 & 0x1F
            r8 = (r5 << 3) | (r5 >> 2)
            g8 = (g6 << 2) | (g6 >> 4)
            b8 = (b5 << 3) | (b5 >> 2)
            print(f"  [{i:3d}] 0x{rgb565:04X}  R={r8:3d} G={g8:3d} B={b8:3d} "
                  f"\033[48;2;{r8};{g8};{b8}m    \033[0m")
            if (i + 1) % 16 == 0:
                print()


# ============================================================================
# MYDESIGN PALETTE - EDIT
# ============================================================================

def edit_palette_color(json_path, index, r, g, b):
    """Set a palette color by index using 8-bit RGB values.
    Automatically converts to RGB565."""
    with open(json_path) as f:
        data = json.load(f)

    colors = data.get('colors', [])
    if index < 0 or index >= len(colors):
        print(f"ERROR: Index {index} out of range (0-{len(colors)-1})")
        return False

    r5 = min(31, max(0, r >> 3))
    g6 = min(63, max(0, g >> 2))
    b5 = min(31, max(0, b >> 3))
    raw = (r5 << 11) | (g6 << 5) | b5

    colors[index] = {'raw': raw, 'r5': r5, 'g6': g6, 'b5': b5}

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)

    r8 = (r5 << 3) | (r5 >> 2)
    g8 = (g6 << 2) | (g6 >> 4)
    b8 = (b5 << 3) | (b5 >> 2)
    print(f"Set color [{index}] = RGB({r8},{g8},{b8}) "
          f"\033[48;2;{r8};{g8};{b8}m    \033[0m")
    return True


def add_palette_color(json_path, r, g, b):
    """Add a new color to the palette."""
    with open(json_path) as f:
        data = json.load(f)

    r5 = min(31, max(0, r >> 3))
    g6 = min(63, max(0, g >> 2))
    b5 = min(31, max(0, b >> 3))
    raw = (r5 << 11) | (g6 << 5) | b5

    data.setdefault('colors', []).append({'raw': raw, 'r5': r5, 'g6': g6, 'b5': b5})

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Added color [{len(data['colors'])-1}] = RGB565(0x{raw:04X})")
    return True


# ============================================================================
# FGDATA - VIEW & EDIT
# ============================================================================

def _parse_fgdata_rooms(data):
    """Parse FgData binary into room list.

    FgData room format:
    - u16 LE: room count
    - Per room (fixed-size records):
      - 1 byte: room_style (wallpaper/floor type)
      - N × 6-byte furniture entries: [type(1), item_id(u16 LE), flags(1), x(1), y(1)]
      - Unused slots filled with 0x0C bytes
    Returns (room_count, record_size, rooms_list) or None.
    """
    if len(data) < 2:
        return None

    room_count = struct.unpack_from('<H', data, 0)[0]
    remaining = len(data) - 2

    if room_count == 0:
        return None

    # Check if fixed-size records
    if remaining % room_count == 0:
        record_size = remaining // room_count
        max_items = (record_size - 1) // 6
        if max_items < 1 or (record_size - 1) % 6 != 0:
            return None

        rooms = []
        for i in range(room_count):
            off = 2 + i * record_size
            room_data = data[off:off + record_size]
            room_style = room_data[0]

            entries = []
            for j in range(max_items):
                ent_off = 1 + j * 6
                ent = room_data[ent_off:ent_off + 6]
                is_filler = all(b == 0x0C for b in ent)
                item_type = ent[0]
                item_id = struct.unpack_from('<H', ent, 1)[0]
                flags = ent[3]
                x = ent[4]
                y = ent[5]
                entries.append({
                    'type': item_type,
                    'item_id': item_id,
                    'flags': flags,
                    'x': x,
                    'y': y,
                    'empty': is_filler
                })

            rooms.append({
                'room_style': room_style,
                'max_items': max_items,
                'entries': entries
            })
        return room_count, record_size, rooms
    return None


def view_fgdata(file_path):
    """Display FgData room/field layout info with furniture parsing."""
    if file_path.endswith('.json'):
        with open(file_path) as f:
            data = json.load(f)
        fmt = data.get('_format', 'unknown')
        print(f"=== FgData: {os.path.basename(file_path)} ===")
        print(f"Format: {fmt}")

        if 'rooms' in data:
            rooms = data['rooms']
            print(f"Room count: {len(rooms)}")
            for i, room in enumerate(rooms[:30]):
                entries = room.get('entries', [])
                placed = [e for e in entries if not e.get('empty', False)]
                if placed:
                    style = room.get('room_style', 0)
                    print(f"\n  Room {i} (style=0x{style:02X}, "
                          f"{len(placed)}/{len(entries)} slots used):")
                    for e in placed:
                        print(f"    type={e['type']} id=0x{e['item_id']:04X} "
                              f"flags=0x{e['flags']:02X} pos=({e['x']},{e['y']})")
            if len(rooms) > 30:
                print(f"\n  ... +{len(rooms)-30} more rooms")
        elif 'raw_hex' in data:
            raw = bytes.fromhex(data['raw_hex'])
            parsed = _parse_fgdata_rooms(raw)
            if parsed:
                room_count, rec_size, rooms = parsed
                print(f"Detected: {room_count} rooms × {rec_size} bytes")
                for i, room in enumerate(rooms[:30]):
                    placed = [e for e in room['entries'] if not e['empty']]
                    if placed:
                        print(f"\n  Room {i} (style=0x{room['room_style']:02X}, "
                              f"{len(placed)} items):")
                        for e in placed:
                            print(f"    type={e['type']} id=0x{e['item_id']:04X} "
                                  f"flags=0x{e['flags']:02X} pos=({e['x']},{e['y']})")
            else:
                hex_str = data['raw_hex']
                print(f"Data: {len(hex_str)//2} bytes (variable-length/unknown format)")
                for i in range(0, min(512, len(hex_str)), 64):
                    print(f"  {i//2:04X}: {hex_str[i:i+64]}")
    else:
        with open(file_path, 'rb') as f:
            raw = f.read()
        print(f"=== FgData: {os.path.basename(file_path)} ===")
        print(f"Size: {len(raw)} bytes")

        parsed = _parse_fgdata_rooms(raw)
        if parsed:
            room_count, rec_size, rooms = parsed
            print(f"Format: {room_count} rooms × {rec_size} bytes per room "
                  f"({(rec_size - 1) // 6} item slots)")
            for i, room in enumerate(rooms[:30]):
                placed = [e for e in room['entries'] if not e['empty']]
                if placed:
                    print(f"\n  Room {i} (style=0x{room['room_style']:02X}, "
                          f"{len(placed)}/{room['max_items']} slots used):")
                    for e in placed:
                        print(f"    type={e['type']} id=0x{e['item_id']:04X} "
                              f"flags=0x{e['flags']:02X} pos=({e['x']},{e['y']})")
            if len(rooms) > 30:
                print(f"\n  ... +{len(rooms)-30} more rooms")
        else:
            # Show hex dump for unknown formats
            u16_0 = struct.unpack_from('<H', raw, 0)[0]
            print(f"Header u16: {u16_0} (0x{u16_0:04X})")
            for off in range(0, min(128, len(raw)), 16):
                chunk = raw[off:off+16]
                hexs = ' '.join(f'{b:02X}' for b in chunk)
                asci = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
                print(f"  {off:04X}: {hexs:<48s} {asci}")
            if len(raw) > 128:
                print(f"  ... ({len(raw) - 128} more bytes)")


def edit_fgdata_room(json_path, room_index, slot_index, **kwargs):
    """Edit a furniture slot in an FgData room.

    Works with JSON files from garden_bin.py (raw_hex format).
    kwargs: type, item_id, flags, x, y (all integers), or room_style for the room header.
    """
    with open(json_path) as f:
        data = json.load(f)

    raw_hex = data.get('raw_hex', '')
    if not raw_hex:
        print("ERROR: No raw_hex data in JSON")
        return False

    raw = bytearray.fromhex(raw_hex)
    parsed = _parse_fgdata_rooms(bytes(raw))
    if not parsed:
        print("ERROR: Cannot parse FgData format (not fixed-size rooms)")
        return False

    room_count, rec_size, rooms = parsed
    if room_index < 0 or room_index >= room_count:
        print(f"ERROR: Room index {room_index} out of range (0-{room_count-1})")
        return False

    max_items = (rec_size - 1) // 6
    room_base = 2 + room_index * rec_size

    # Handle room_style modification
    if 'room_style' in kwargs:
        raw[room_base] = kwargs['room_style'] & 0xFF
        print(f"Set room {room_index} style = 0x{kwargs['room_style']:02X}")

    if slot_index < 0 or slot_index >= max_items:
        if slot_index != -1:  # -1 means room_style only
            print(f"ERROR: Slot index {slot_index} out of range (0-{max_items-1})")
            return False
    elif slot_index >= 0:
        entry = rooms[room_index]['entries'][slot_index]
        base = room_base + 1 + slot_index * 6

        if 'type' in kwargs:
            raw[base] = kwargs['type'] & 0xFF
            entry['type'] = kwargs['type']
        if 'item_id' in kwargs:
            struct.pack_into('<H', raw, base + 1, kwargs['item_id'] & 0xFFFF)
            entry['item_id'] = kwargs['item_id']
        if 'flags' in kwargs:
            raw[base + 3] = kwargs['flags'] & 0xFF
            entry['flags'] = kwargs['flags']
        if 'x' in kwargs:
            raw[base + 4] = kwargs['x'] & 0xFF
            entry['x'] = kwargs['x']
        if 'y' in kwargs:
            raw[base + 5] = kwargs['y'] & 0xFF
            entry['y'] = kwargs['y']

        print(f"Updated room {room_index} slot {slot_index}: "
              f"type={entry['type']} id=0x{entry['item_id']:04X} "
              f"flags=0x{entry['flags']:02X} pos=({entry['x']},{entry['y']})")

    data['raw_hex'] = raw.hex()
    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    return True


def clear_fgdata_room(json_path, room_index):
    """Clear all furniture from a room (set to 0x0C0C empty pattern)."""
    with open(json_path) as f:
        data = json.load(f)

    raw_hex = data.get('raw_hex', '')
    if not raw_hex:
        print("ERROR: No raw_hex data")
        return False

    raw = bytearray.fromhex(raw_hex)
    parsed = _parse_fgdata_rooms(bytes(raw))
    if not parsed:
        print("ERROR: Cannot parse FgData format")
        return False

    room_count, rec_size, _ = parsed
    if room_index < 0 or room_index >= room_count:
        print(f"ERROR: Room index out of range")
        return False

    # Fill room data with 0x0C (empty pattern)
    base = 2 + room_index * rec_size
    for i in range(rec_size):
        raw[base + i] = 0x0C

    data['raw_hex'] = raw.hex()
    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)

    print(f"Cleared room {room_index} ({rec_size} bytes set to empty)")
    return True


# ============================================================================
# TEMPLATEDATA - VIEW & EDIT
# ============================================================================

def view_template(file_path):
    """Display TemplateData terrain/grid info."""
    if file_path.endswith('.json'):
        with open(file_path) as f:
            data = json.load(f)
    else:
        # Read the JSON produced by garden_bin.py
        import tempfile
        import importlib
        try:
            garden_bin = importlib.import_module('garden_bin')
            tmpdir = tempfile.mkdtemp()
            jp = os.path.join(tmpdir, 'tmp.json')
            garden_bin.deserialize(file_path, jp)
            with open(jp) as f:
                data = json.load(f)
            import shutil
            shutil.rmtree(tmpdir)
        except Exception:
            # Fallback: show raw info
            show_file_info(file_path)
            return

    fmt = data.get('_format', 'unknown')
    name = os.path.basename(file_path)
    print(f"=== TemplateData: {name} ===")
    print(f"Format: {fmt}")

    if fmt == 'template_grid':
        rows = data.get('rows', [])
        width = data.get('_row_width', 0)
        print(f"Grid: {len(rows)} rows × {width} columns")
        print()
        # Visual display
        for i, row in enumerate(rows):
            vals = row if isinstance(row, list) else [row]
            line = ''.join('█' if v != 0 else '·' for v in vals)
            print(f"  {i:3d}: {line}")

    elif fmt == 'template_island_type':
        types = data.get('terrain_types', [])
        print(f"Terrain types: {len(types)}")
        for i, t in enumerate(types):
            if isinstance(t, dict):
                print(f"  [{i}] {t}")
            else:
                print(f"  [{i}] {t}")

    else:
        print(f"Unknown template format: {fmt}")


def edit_template_cell(json_path, row, col, value):
    """Edit a single cell in a TemplateData grid."""
    with open(json_path) as f:
        data = json.load(f)

    if data.get('_format') != 'template_grid':
        print("ERROR: Not a template_grid format file")
        return False

    rows = data.get('rows', [])
    if row < 0 or row >= len(rows):
        print(f"ERROR: Row {row} out of range (0-{len(rows)-1})")
        return False

    row_data = rows[row]
    if col < 0 or col >= len(row_data):
        print(f"ERROR: Col {col} out of range (0-{len(row_data)-1})")
        return False

    rows[row][col] = value

    with open(json_path, 'w') as f:
        json.dump(data, f, indent=2)
    print(f"Set template [{row},{col}] = {value}")
    return True


# ============================================================================
# FILE INFO
# ============================================================================

def show_file_info(file_path):
    """Show detailed format information about any .bin file."""
    with open(file_path, 'rb') as f:
        data = f.read()

    rel = str(file_path).replace('\\', '/')
    if 'romfs/' in rel:
        rel = rel.split('romfs/', 1)[1]

    print(f"=== File Info: {rel} ===")
    print(f"Size: {len(data)} bytes (0x{len(data):X})")

    if len(data) >= 16:
        u32s = struct.unpack_from('<4I', data, 0)
        print(f"Header u32s: {', '.join(f'0x{v:08X}' for v in u32s)}")

        if u32s[0] == 0xBB8 and u32s[1] == 0x3E8:
            print("  → Standard Parameter Table (0xBB8/0x3E8 header)")
        elif data[0:4] == b'MapP':
            print("  → MiniGame MapParam")

    if len(data) >= 4:
        u16s = struct.unpack_from('<2H', data, 0)
        print(f"Header u16s: {u16s[0]}, {u16s[1]}")

    if len(data) > 4:
        if data[0] == 0x11:
            decomp_size = struct.unpack_from('<I', data, 0)[0] >> 8
            print(f"  → LZ11 compressed (decompressed: {decomp_size} bytes)")
        elif data[0] == 0x10:
            decomp_size = struct.unpack_from('<I', data, 0)[0] >> 8
            print(f"  → LZ10 compressed (decompressed: {decomp_size} bytes)")

    # Pattern detection
    if len(data) == 2560:
        print("  → Strc grid (16×16 × 10 bytes)")
    elif len(data) == 256:
        print("  → NpcCampingCarInfo (256 bytes)")

    # Content analysis
    printable = sum(1 for b in data if 32 <= b < 127)
    null_count = data.count(0)
    print(f"Content: {printable}/{len(data)} printable ({100*printable//max(1,len(data))}%), "
          f"{null_count} nulls")

    print(f"\nHex dump (first 128 bytes):")
    for off in range(0, min(128, len(data)), 16):
        chunk = data[off:off+16]
        hexs = ' '.join(f'{b:02X}' for b in chunk)
        asci = ''.join(chr(b) if 32 <= b < 127 else '.' for b in chunk)
        print(f"  {off:04X}: {hexs:<48s} {asci}")


# ============================================================================
# BATCH VIEW / ANALYSIS
# ============================================================================

def analyze_grids(romfs_dir):
    """Analyze all Strc grid files and print summary statistics."""
    grid_dir = os.path.join(romfs_dir, 'Strc', 'data')
    if not os.path.isdir(grid_dir):
        print(f"ERROR: {grid_dir} not found")
        return

    files = sorted(f for f in os.listdir(grid_dir) if f.endswith('.bin'))
    print(f"=== Strc Grid Analysis: {len(files)} files ===\n")

    # Categorize by prefix
    prefixes = {}
    for fn in files:
        prefix = fn.split('_')[0] if '_' in fn else fn.replace('.bin', '')
        prefixes.setdefault(prefix, []).append(fn)

    print(f"Categories:")
    for prefix, fns in sorted(prefixes.items()):
        print(f"  {prefix}: {len(fns)} files")

    # Summarize non-empty cell statistics
    print(f"\nGrid occupancy:")
    total_non_empty = 0
    for fn in files:
        path = os.path.join(grid_dir, fn)
        with open(path, 'rb') as f:
            raw = f.read()
        if len(raw) != 2560:
            continue
        non_empty = 0
        for i in range(256):
            cell = raw[i*10:(i+1)*10]
            if any(b != 0 for b in cell):
                non_empty += 1
        total_non_empty += non_empty
        if non_empty > 0:
            pct = 100 * non_empty / 256
            bar = '#' * int(pct / 5) + '.' * (20 - int(pct / 5))
            print(f"  {fn:40s} {non_empty:3d}/256 [{bar}] {pct:.0f}%")

    print(f"\nTotal non-empty cells across all files: {total_non_empty}")


def batch_view(romfs_dir, file_type):
    """View all files of a given type."""
    type_dirs = {
        'grid': [('Strc/data', '*.bin')],
        'fgdata': [('FgData', '**/room.bin'), ('FgDataTour', '**/*.bin'),
                   ('FgDataPresen', '**/field.bin'), ('FgDataTrial', '**/field.bin')],
        'palette': [('MyDesign/plt', '*.bin')],
        'texture': [('MyDesign/tex', '*.bin')],
        'sound': [('Sound/asr', '**/*.bin')],
    }

    if file_type not in type_dirs:
        print(f"Unknown type: {file_type}")
        print(f"Available: {', '.join(type_dirs.keys())}")
        return

    for subdir, pattern in type_dirs[file_type]:
        base = os.path.join(romfs_dir, subdir)
        if not os.path.exists(base):
            continue
        from glob import glob
        files = sorted(glob(os.path.join(base, pattern), recursive=True))
        for fp in files:
            print("=" * 60)
            view_file(fp)
            print()


# ============================================================================
# GENERIC VIEWER
# ============================================================================

def view_file(file_path):
    """Auto-detect file type and display appropriate view."""
    rel = str(file_path).replace('\\', '/')

    if 'Strc/data/' in rel or (file_path.endswith('.json') and _is_grid_json(file_path)):
        view_strc_grid(file_path)
    elif any(x in rel for x in ['FgData/', 'FgDataTour/', 'FgDataPresen/', 'FgDataTrial/']):
        view_fgdata(file_path)
    elif any(x in rel for x in ['TemplateData/']):
        view_template(file_path)
    elif 'MyDesign/plt/' in rel:
        view_palette(file_path)
    else:
        show_file_info(file_path)


def _is_grid_json(path):
    """Check if a JSON file is a strc grid."""
    try:
        with open(path) as f:
            data = json.load(f)
        return data.get('_format') == 'strc_grid'
    except Exception:
        return False


# ============================================================================
# HELPERS
# ============================================================================

def _parse_coord(s):
    """Parse 'row,col' string to (int, int)."""
    parts = s.split(',')
    if len(parts) != 2:
        raise ValueError(f"Expected 'row,col', got '{s}'")
    return int(parts[0], 0), int(parts[1], 0)


def _parse_kv(s):
    """Parse 'field=value' string to (str, int)."""
    if '=' not in s:
        raise ValueError(f"Expected 'field=value', got '{s}'")
    key, val = s.split('=', 1)
    return key.strip(), int(val, 0)


# ============================================================================
# MAIN
# ============================================================================

USAGE = """
Usage:
  View:
    garden_bin_special.py view <file>
    garden_bin_special.py grid <strc_file>
    garden_bin_special.py palette <palette_file>
    garden_bin_special.py fgdata <fgdata_file>
    garden_bin_special.py template <template_file>
    garden_bin_special.py info <file>

  Edit grid (JSON from garden_bin.py):
    garden_bin_special.py edit-grid <json> <row,col> field=value [field=value ...]
    garden_bin_special.py clear-grid <json>
    garden_bin_special.py fill-grid <json> <r1,c1> <r2,c2> field=value [...]
    garden_bin_special.py copy-grid <json> <r1,c1> <r2,c2> <dr,dc>

  Edit palette (JSON from garden_bin.py):
    garden_bin_special.py edit-palette <json> <index> <r> <g> <b>
    garden_bin_special.py add-palette <json> <r> <g> <b>

  Edit FgData rooms (JSON from garden_bin.py):
    garden_bin_special.py edit-room <json> <room> <slot> field=value [...]
      fields: type, item_id, flags, x, y
    garden_bin_special.py clear-room <json> <room>

  Edit TemplateData grids (JSON from garden_bin.py):
    garden_bin_special.py edit-template <json> <row,col> <value>

  Batch:
    garden_bin_special.py analyze-grids <romfs_dir>
    garden_bin_special.py batch-view <romfs_dir> <type>
      types: grid, fgdata, palette, texture, sound
""".strip()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(USAGE)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd in ('view', 'grid', 'palette', 'fgdata', 'template', 'info') and len(sys.argv) >= 3:
        fp = sys.argv[2]
        if not os.path.exists(fp):
            print(f"ERROR: File not found: {fp}")
            sys.exit(1)
        if cmd == 'view':
            view_file(fp)
        elif cmd == 'grid':
            view_strc_grid(fp)
        elif cmd == 'palette':
            view_palette(fp)
        elif cmd == 'fgdata':
            view_fgdata(fp)
        elif cmd == 'template':
            view_template(fp)
        elif cmd == 'info':
            show_file_info(fp)

    elif cmd == 'edit-grid' and len(sys.argv) >= 5:
        jp = sys.argv[2]
        row, col = _parse_coord(sys.argv[3])
        fields = {}
        for arg in sys.argv[4:]:
            k, v = _parse_kv(arg)
            fields[k] = v
        edit_grid_cell(jp, row, col, **fields)

    elif cmd == 'clear-grid' and len(sys.argv) >= 3:
        clear_grid(sys.argv[2])

    elif cmd == 'fill-grid' and len(sys.argv) >= 6:
        jp = sys.argv[2]
        r1, c1 = _parse_coord(sys.argv[3])
        r2, c2 = _parse_coord(sys.argv[4])
        fields = {}
        for arg in sys.argv[5:]:
            k, v = _parse_kv(arg)
            fields[k] = v
        fill_grid_rect(jp, r1, c1, r2, c2, **fields)

    elif cmd == 'copy-grid' and len(sys.argv) >= 6:
        jp = sys.argv[2]
        r1, c1 = _parse_coord(sys.argv[3])
        r2, c2 = _parse_coord(sys.argv[4])
        dr, dc = _parse_coord(sys.argv[5])
        copy_grid_rect(jp, r1, c1, r2, c2, dr, dc)

    elif cmd == 'edit-palette' and len(sys.argv) >= 6:
        jp = sys.argv[2]
        idx = int(sys.argv[3], 0)
        r, g, b = int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])
        edit_palette_color(jp, idx, r, g, b)

    elif cmd == 'add-palette' and len(sys.argv) >= 5:
        jp = sys.argv[2]
        r, g, b = int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
        add_palette_color(jp, r, g, b)

    elif cmd == 'edit-room' and len(sys.argv) >= 5:
        jp = sys.argv[2]
        room_idx = int(sys.argv[3], 0)
        slot_idx = int(sys.argv[4], 0)
        fields = {}
        for arg in sys.argv[5:]:
            k, v = _parse_kv(arg)
            fields[k] = v
        edit_fgdata_room(jp, room_idx, slot_idx, **fields)

    elif cmd == 'clear-room' and len(sys.argv) >= 4:
        jp = sys.argv[2]
        room_idx = int(sys.argv[3], 0)
        clear_fgdata_room(jp, room_idx)

    elif cmd == 'edit-template' and len(sys.argv) >= 5:
        jp = sys.argv[2]
        row, col = _parse_coord(sys.argv[3])
        value = int(sys.argv[4], 0)
        edit_template_cell(jp, row, col, value)

    elif cmd == 'analyze-grids' and len(sys.argv) >= 3:
        analyze_grids(sys.argv[2])

    elif cmd == 'batch-view' and len(sys.argv) >= 4:
        batch_view(sys.argv[2], sys.argv[3])

    else:
        print(USAGE)
        sys.exit(1)
