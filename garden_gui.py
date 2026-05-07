#!/usr/bin/env python3
"""
garden_gui.py - Tkinter GUI editor for Animal Crossing: New Leaf .bin files

Works with JSON files produced by garden_bin.py deserialize.
After editing, save the JSON then use garden_bin.py serialize to produce the .bin.

Supported editor modes (auto-detected from JSON _format field):
  - strc_grid:          16×16 grid editor for Strc/data collision/placement cells
  - mydesign_palette:   Color swatch grid editor for MyDesign palettes
  - fgdata:             Room layout editor for FgData furniture placement
  - template_grid:      Terrain template grid editor for TemplateData
  - structured:         Generic record table editor for any parameter .bin
  - (fallback):         Generic record/field editor for all other formats

Usage:
  python3 garden_gui.py                    Launch with empty window
  python3 garden_gui.py <file.json>        Open a specific JSON file
"""

import json
import os
import sys
import copy
import struct
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser, simpledialog
from collections import OrderedDict


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def rgb565_to_rgb8(r5, g6, b5):
    """Convert RGB565 components to 8-bit RGB."""
    return ((r5 << 3) | (r5 >> 2),
            (g6 << 2) | (g6 >> 4),
            (b5 << 3) | (b5 >> 2))


def rgb8_to_rgb565(r8, g8, b8):
    """Convert 8-bit RGB to RGB565 components and raw u16."""
    r5 = min(31, max(0, r8 >> 3))
    g6 = min(63, max(0, g8 >> 2))
    b5 = min(31, max(0, b8 >> 3))
    raw = (r5 << 11) | (g6 << 5) | b5
    return r5, g6, b5, raw


def rgb_to_hex(r, g, b):
    """Convert RGB to #RRGGBB hex string."""
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_fgdata_rooms(raw_bytes):
    """Parse FgData binary bytes into room list."""
    if len(raw_bytes) < 2:
        return None
    room_count = struct.unpack_from('<H', raw_bytes, 0)[0]
    remaining = len(raw_bytes) - 2
    if room_count == 0 or remaining % room_count != 0:
        return None
    record_size = remaining // room_count
    max_items = (record_size - 1) // 6
    if max_items < 1 or (record_size - 1) % 6 != 0:
        return None
    rooms = []
    for i in range(room_count):
        off = 2 + i * record_size
        room_data = raw_bytes[off:off + record_size]
        room_style = room_data[0]
        entries = []
        for j in range(max_items):
            ent_off = 1 + j * 6
            ent = room_data[ent_off:ent_off + 6]
            is_filler = all(b == 0x0C for b in ent)
            entries.append({
                'type': ent[0],
                'item_id': struct.unpack_from('<H', ent, 1)[0],
                'flags': ent[3],
                'x': ent[4],
                'y': ent[5],
                'empty': is_filler
            })
        rooms.append({
            'room_style': room_style,
            'max_items': max_items,
            'entries': entries
        })
    return room_count, record_size, rooms


def rooms_to_raw_hex(rooms, record_size):
    """Serialize rooms list back to raw hex string."""
    raw = bytearray()
    raw.extend(struct.pack('<H', len(rooms)))
    for room in rooms:
        raw.append(room['room_style'] & 0xFF)
        for entry in room['entries']:
            if entry.get('empty', False):
                raw.extend(b'\x0c' * 6)
            else:
                raw.append(entry['type'] & 0xFF)
                raw.extend(struct.pack('<H', entry['item_id'] & 0xFFFF))
                raw.append(entry['flags'] & 0xFF)
                raw.append(entry['x'] & 0xFF)
                raw.append(entry['y'] & 0xFF)
    return raw.hex()


# ---------------------------------------------------------------------------
# Detect editor type from JSON data
# ---------------------------------------------------------------------------

def detect_format(data):
    """Return the format string from JSON data."""
    return data.get("_format", "unknown")


# ============================================================================
# STRC GRID EDITOR
# ============================================================================

class StrcGridEditor(ttk.Frame):
    """16×16 grid editor for Strc/data collision/placement cells."""

    CELL_SIZE = 34
    COLORS = {
        'empty': '#d9d9d9',
        'height': '#66bb6a',
        'flags': '#42a5f5',
        'both': '#ffa726',
        'select': '#ef5350',
    }

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.grid_data = []
        self.selected = None  # (row, col)
        self.drag_start = None
        self.drag_end = None
        self.clipboard = None
        self._build_ui()

    def _build_ui(self):
        # Main horizontal split: canvas left, properties right
        pw = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True)

        # Left: canvas with grid
        left = ttk.Frame(pw)
        pw.add(left, weight=3)

        toolbar = ttk.Frame(left)
        toolbar.pack(fill=tk.X, padx=4, pady=2)
        ttk.Button(toolbar, text="Clear All", command=self._clear_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Fill Selection", command=self._fill_selection).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Copy Region", command=self._copy_region).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Paste Region", command=self._paste_region).pack(side=tk.LEFT, padx=2)

        canvas_frame = ttk.Frame(left)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        sz = self.CELL_SIZE * 16 + 30
        self.canvas = tk.Canvas(canvas_frame, width=sz, height=sz, bg='white')
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)

        # Right: property panel
        right = ttk.Frame(pw, padding=8)
        pw.add(right, weight=1)

        ttk.Label(right, text="Cell Properties", font=('', 11, 'bold')).pack(anchor=tk.W)
        self.prop_label = ttk.Label(right, text="No cell selected")
        self.prop_label.pack(anchor=tk.W, pady=(4, 8))

        self.field_vars = {}
        for field in ('height_nw', 'height_ne', 'height_sw', 'height_se', 'flags'):
            f = ttk.Frame(right)
            f.pack(fill=tk.X, pady=2)
            ttk.Label(f, text=field, width=12).pack(side=tk.LEFT)
            var = tk.StringVar(value='0')
            entry = ttk.Entry(f, textvariable=var, width=10)
            entry.pack(side=tk.LEFT, padx=4)
            entry.bind('<Return>', lambda e, fn=field: self._on_field_change(fn))
            entry.bind('<FocusOut>', lambda e, fn=field: self._on_field_change(fn))
            self.field_vars[field] = var

        ttk.Button(right, text="Apply to Cell", command=self._apply_fields).pack(pady=8, anchor=tk.W)

        # Legend
        leg = ttk.LabelFrame(right, text="Legend", padding=4)
        leg.pack(fill=tk.X, pady=8)
        for label, color in [("Empty", self.COLORS['empty']),
                             ("Height data", self.COLORS['height']),
                             ("Flags only", self.COLORS['flags']),
                             ("Height + Flags", self.COLORS['both']),
                             ("Selected", self.COLORS['select'])]:
            row_f = ttk.Frame(leg)
            row_f.pack(fill=tk.X, pady=1)
            swatch = tk.Canvas(row_f, width=16, height=16, highlightthickness=0)
            swatch.create_rectangle(0, 0, 16, 16, fill=color, outline='')
            swatch.pack(side=tk.LEFT, padx=(0, 6))
            ttk.Label(row_f, text=label).pack(side=tk.LEFT)

    def load(self, data):
        """Load grid data from JSON dict."""
        self.grid_data = data.get('grid', [])
        self.selected = None
        self.drag_start = None
        self.drag_end = None
        self._redraw()

    def get_data(self):
        """Return the current grid data for saving."""
        return self.grid_data

    def _cell_color(self, cell):
        has_h = any(cell.get(k, 0) != 0 for k in
                    ('height_nw', 'height_ne', 'height_sw', 'height_se'))
        has_f = cell.get('flags', 0) != 0
        if has_h and has_f:
            return self.COLORS['both']
        elif has_h:
            return self.COLORS['height']
        elif has_f:
            return self.COLORS['flags']
        return self.COLORS['empty']

    def _redraw(self):
        self.canvas.delete('all')
        cs = self.CELL_SIZE
        ox, oy = 24, 24

        # Column headers
        for c in range(16):
            self.canvas.create_text(ox + c * cs + cs // 2, 10,
                                    text=f"{c:X}", font=('Consolas', 9))
        # Row headers
        for r in range(16):
            self.canvas.create_text(10, oy + r * cs + cs // 2,
                                    text=f"{r:X}", font=('Consolas', 9))

        for r in range(16):
            if r >= len(self.grid_data):
                break
            for c in range(16):
                if c >= len(self.grid_data[r]):
                    break
                cell = self.grid_data[r][c]
                x0 = ox + c * cs
                y0 = oy + r * cs
                color = self._cell_color(cell)

                # Highlight drag region
                if self.drag_start and self.drag_end:
                    r1, c1 = self.drag_start
                    r2, c2 = self.drag_end
                    rmin, rmax = min(r1, r2), max(r1, r2)
                    cmin, cmax = min(c1, c2), max(c1, c2)
                    if rmin <= r <= rmax and cmin <= c <= cmax:
                        color = '#ffcc80'

                if self.selected == (r, c):
                    color = self.COLORS['select']

                self.canvas.create_rectangle(x0, y0, x0 + cs, y0 + cs,
                                             fill=color, outline='#888', width=1)

                # Show abbreviated cell info
                flags = cell.get('flags', 0)
                if flags:
                    self.canvas.create_text(x0 + cs // 2, y0 + cs // 2,
                                            text=f"{flags:X}", font=('Consolas', 7),
                                            fill='#333')

    def _rc_from_xy(self, x, y):
        cs = self.CELL_SIZE
        ox, oy = 24, 24
        col = (x - ox) // cs
        row = (y - oy) // cs
        if 0 <= row < 16 and 0 <= col < 16:
            return row, col
        return None

    def _on_click(self, event):
        rc = self._rc_from_xy(event.x, event.y)
        if rc:
            self.selected = rc
            self.drag_start = rc
            self.drag_end = rc
            self._update_props()
            self._redraw()

    def _on_drag(self, event):
        rc = self._rc_from_xy(event.x, event.y)
        if rc and self.drag_start:
            self.drag_end = rc
            self._redraw()

    def _on_release(self, event):
        rc = self._rc_from_xy(event.x, event.y)
        if rc and self.drag_start:
            self.drag_end = rc
            if self.drag_start == self.drag_end:
                self.drag_start = None
                self.drag_end = None
            self._redraw()

    def _update_props(self):
        if self.selected is None:
            self.prop_label.config(text="No cell selected")
            return
        r, c = self.selected
        cell = self.grid_data[r][c]
        self.prop_label.config(text=f"Cell [{r:X}, {c:X}]")
        for field, var in self.field_vars.items():
            val = cell.get(field, 0)
            if field == 'flags':
                var.set(f"0x{val:04X}")
            else:
                var.set(str(val))

    def _parse_int(self, s):
        """Parse an integer from string, supporting 0x prefix."""
        s = s.strip()
        if s.startswith('0x') or s.startswith('0X'):
            return int(s, 16)
        return int(s)

    def _on_field_change(self, field_name):
        pass  # Validation happens on apply

    def _apply_fields(self):
        if self.selected is None:
            return
        r, c = self.selected
        cell = self.grid_data[r][c]
        for field, var in self.field_vars.items():
            try:
                val = self._parse_int(var.get())
                if val < 0 or val > 0xFFFF:
                    messagebox.showwarning("Invalid Value",
                                           f"{field}: value must be 0-65535 (0x0000-0xFFFF)")
                    return
                cell[field] = val
            except ValueError:
                messagebox.showwarning("Invalid Value", f"{field}: not a valid integer")
                return
        self.app.mark_modified()
        self._redraw()
        self.app.status(f"Updated cell [{r:X},{c:X}]")

    def _clear_all(self):
        if not messagebox.askyesno("Confirm", "Clear ALL 256 cells to zero?"):
            return
        for row in self.grid_data:
            for cell in row:
                for k in ('height_nw', 'height_ne', 'height_sw', 'height_se', 'flags'):
                    cell[k] = 0
        self.app.mark_modified()
        self._redraw()
        self._update_props()
        self.app.status("Cleared all cells")

    def _get_selection_bounds(self):
        if self.drag_start and self.drag_end:
            r1, c1 = self.drag_start
            r2, c2 = self.drag_end
            return min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)
        if self.selected:
            r, c = self.selected
            return r, c, r, c
        return None

    def _fill_selection(self):
        bounds = self._get_selection_bounds()
        if not bounds:
            messagebox.showinfo("Fill", "Select a region first (click and drag).")
            return
        rmin, cmin, rmax, cmax = bounds

        # Ask for fill values
        fill_str = simpledialog.askstring(
            "Fill Selection",
            "Enter field=value pairs (comma-separated):\n"
            "e.g. height_nw=100,flags=0x4002",
            parent=self)
        if not fill_str:
            return

        updates = {}
        for part in fill_str.split(','):
            part = part.strip()
            if '=' not in part:
                continue
            k, v = part.split('=', 1)
            k = k.strip()
            if k in ('height_nw', 'height_ne', 'height_sw', 'height_se', 'flags'):
                try:
                    updates[k] = self._parse_int(v.strip())
                except ValueError:
                    messagebox.showwarning("Error", f"Invalid value for {k}")
                    return

        count = 0
        for r in range(rmin, rmax + 1):
            for c in range(cmin, cmax + 1):
                for k, v in updates.items():
                    self.grid_data[r][c][k] = v
                count += 1

        self.app.mark_modified()
        self._redraw()
        self.app.status(f"Filled {count} cells with {updates}")

    def _copy_region(self):
        bounds = self._get_selection_bounds()
        if not bounds:
            messagebox.showinfo("Copy", "Select a region first.")
            return
        rmin, cmin, rmax, cmax = bounds
        self.clipboard = {
            'rows': rmax - rmin + 1,
            'cols': cmax - cmin + 1,
            'cells': []
        }
        for r in range(rmin, rmax + 1):
            row = []
            for c in range(cmin, cmax + 1):
                row.append(copy.deepcopy(self.grid_data[r][c]))
            self.clipboard['cells'].append(row)
        self.app.status(f"Copied {self.clipboard['rows']}×{self.clipboard['cols']} region")

    def _paste_region(self):
        if self.clipboard is None:
            messagebox.showinfo("Paste", "Nothing in clipboard. Copy a region first.")
            return
        if self.selected is None:
            messagebox.showinfo("Paste", "Select a destination cell first.")
            return
        dr, dc = self.selected
        count = 0
        for ri, row in enumerate(self.clipboard['cells']):
            for ci, cell in enumerate(row):
                nr, nc = dr + ri, dc + ci
                if 0 <= nr < 16 and 0 <= nc < 16:
                    self.grid_data[nr][nc] = copy.deepcopy(cell)
                    count += 1
        self.app.mark_modified()
        self._redraw()
        self.app.status(f"Pasted {count} cells at [{dr:X},{dc:X}]")


# ============================================================================
# PALETTE EDITOR
# ============================================================================

class PaletteEditor(ttk.Frame):
    """Color swatch grid editor for MyDesign palette files."""

    SWATCH_SIZE = 40
    COLS = 16

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.colors = []
        self.selected_idx = None
        self._build_ui()

    def _build_ui(self):
        pw = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(pw)
        pw.add(left, weight=3)

        toolbar = ttk.Frame(left)
        toolbar.pack(fill=tk.X, padx=4, pady=2)
        ttk.Button(toolbar, text="Add Color", command=self._add_color).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Delete Color", command=self._delete_color).pack(side=tk.LEFT, padx=2)

        canvas_frame = ttk.Frame(left)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self.canvas = tk.Canvas(canvas_frame, bg='white')
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<Double-Button-1>', self._on_double_click)

        # Right panel
        right = ttk.Frame(pw, padding=8)
        pw.add(right, weight=1)
        ttk.Label(right, text="Color Properties", font=('', 11, 'bold')).pack(anchor=tk.W)
        self.color_label = ttk.Label(right, text="No color selected")
        self.color_label.pack(anchor=tk.W, pady=(4, 8))

        self.preview = tk.Canvas(right, width=80, height=80, bg='#ccc', highlightthickness=1)
        self.preview.pack(anchor=tk.W, pady=4)

        for lbl in ('Index:', 'RGB565 raw:', 'R (8-bit):', 'G (8-bit):', 'B (8-bit):'):
            f = ttk.Frame(right)
            f.pack(fill=tk.X, pady=1)
            ttk.Label(f, text=lbl, width=14).pack(side=tk.LEFT)
        # Rebuild info labels
        self.info_labels = {}
        # Clear and rebuild
        for w in right.winfo_children()[3:]:
            w.destroy()

        info_frame = ttk.Frame(right)
        info_frame.pack(fill=tk.X, pady=4)
        for key in ('index', 'raw', 'r8', 'g8', 'b8'):
            f = ttk.Frame(info_frame)
            f.pack(fill=tk.X, pady=1)
            names = {'index': 'Index', 'raw': 'RGB565 Raw', 'r8': 'Red (8-bit)',
                     'g8': 'Green (8-bit)', 'b8': 'Blue (8-bit)'}
            ttk.Label(f, text=names[key] + ":", width=14).pack(side=tk.LEFT)
            lbl = ttk.Label(f, text="-")
            lbl.pack(side=tk.LEFT)
            self.info_labels[key] = lbl

        ttk.Button(right, text="Edit Color…", command=self._pick_color).pack(pady=8, anchor=tk.W)

        ttk.Label(right, text="Double-click a swatch to edit.\n"
                  "Colors are stored as RGB565.",
                  wraplength=200, foreground='gray').pack(anchor=tk.W, pady=8)

    def load(self, data):
        self.colors = data.get('colors', [])
        self.selected_idx = None
        self._redraw()

    def get_data(self):
        return self.colors

    def _redraw(self):
        self.canvas.delete('all')
        ss = self.SWATCH_SIZE
        cols = self.COLS
        for i, c in enumerate(self.colors):
            row, col = divmod(i, cols)
            x0 = col * ss + 4
            y0 = row * ss + 4
            r8, g8, b8 = rgb565_to_rgb8(c.get('r5', 0), c.get('g6', 0), c.get('b5', 0))
            hex_color = rgb_to_hex(r8, g8, b8)
            outline = '#ef5350' if i == self.selected_idx else '#888'
            width = 3 if i == self.selected_idx else 1
            self.canvas.create_rectangle(x0, y0, x0 + ss - 2, y0 + ss - 2,
                                         fill=hex_color, outline=outline, width=width)
        # Resize canvas scroll region
        rows_needed = (len(self.colors) + cols - 1) // cols
        self.canvas.config(scrollregion=(0, 0, cols * ss + 8, rows_needed * ss + 8))

    def _idx_from_xy(self, x, y):
        ss = self.SWATCH_SIZE
        col = (x - 4) // ss
        row = (y - 4) // ss
        if col < 0 or col >= self.COLS:
            return None
        idx = row * self.COLS + col
        if 0 <= idx < len(self.colors):
            return idx
        return None

    def _on_click(self, event):
        idx = self._idx_from_xy(event.x, event.y)
        if idx is not None:
            self.selected_idx = idx
            self._redraw()
            self._update_info()

    def _on_double_click(self, event):
        idx = self._idx_from_xy(event.x, event.y)
        if idx is not None:
            self.selected_idx = idx
            self._pick_color()

    def _update_info(self):
        if self.selected_idx is None or self.selected_idx >= len(self.colors):
            self.color_label.config(text="No color selected")
            self.preview.delete('all')
            for lbl in self.info_labels.values():
                lbl.config(text="-")
            return
        c = self.colors[self.selected_idx]
        r8, g8, b8 = rgb565_to_rgb8(c.get('r5', 0), c.get('g6', 0), c.get('b5', 0))
        self.color_label.config(text=f"Color [{self.selected_idx}]")
        self.preview.delete('all')
        hex_c = rgb_to_hex(r8, g8, b8)
        self.preview.create_rectangle(2, 2, 78, 78, fill=hex_c, outline='')
        self.info_labels['index'].config(text=str(self.selected_idx))
        self.info_labels['raw'].config(text=f"0x{c.get('raw', 0):04X}")
        self.info_labels['r8'].config(text=str(r8))
        self.info_labels['g8'].config(text=str(g8))
        self.info_labels['b8'].config(text=str(b8))

    def _pick_color(self):
        if self.selected_idx is None:
            messagebox.showinfo("Edit Color", "Select a color first.")
            return
        c = self.colors[self.selected_idx]
        r8, g8, b8 = rgb565_to_rgb8(c.get('r5', 0), c.get('g6', 0), c.get('b5', 0))
        result = colorchooser.askcolor(initialcolor=rgb_to_hex(r8, g8, b8),
                                       title=f"Color [{self.selected_idx}]")
        if result[0] is not None:
            nr, ng, nb = (int(x) for x in result[0])
            r5, g6, b5, raw = rgb8_to_rgb565(nr, ng, nb)
            self.colors[self.selected_idx] = OrderedDict([
                ('raw', raw), ('r5', r5), ('g6', g6), ('b5', b5)
            ])
            self.app.mark_modified()
            self._redraw()
            self._update_info()
            self.app.status(f"Updated color [{self.selected_idx}]")

    def _add_color(self):
        result = colorchooser.askcolor(title="New Color")
        if result[0] is not None:
            nr, ng, nb = (int(x) for x in result[0])
            r5, g6, b5, raw = rgb8_to_rgb565(nr, ng, nb)
            self.colors.append(OrderedDict([
                ('raw', raw), ('r5', r5), ('g6', g6), ('b5', b5)
            ]))
            self.app.mark_modified()
            self._redraw()
            self.app.status(f"Added color [{len(self.colors) - 1}]")

    def _delete_color(self):
        if self.selected_idx is None:
            return
        if not messagebox.askyesno("Confirm", f"Delete color [{self.selected_idx}]?"):
            return
        del self.colors[self.selected_idx]
        self.selected_idx = None
        self.app.mark_modified()
        self._redraw()
        self._update_info()
        self.app.status("Deleted color")


# ============================================================================
# FGDATA ROOM EDITOR
# ============================================================================

class FgDataEditor(ttk.Frame):
    """Room layout editor for FgData furniture placement files."""

    MAP_CELL = 20

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.data = {}
        self.rooms = []
        self.record_size = 0
        self.current_room = 0
        self.selected_slot = None
        self._build_ui()

    def _build_ui(self):
        pw = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True)

        # Left: room list + map
        left = ttk.Frame(pw)
        pw.add(left, weight=3)

        # Room selector
        sel_frame = ttk.Frame(left)
        sel_frame.pack(fill=tk.X, padx=4, pady=4)
        ttk.Label(sel_frame, text="Room:").pack(side=tk.LEFT)
        self.room_var = tk.StringVar()
        self.room_combo = ttk.Combobox(sel_frame, textvariable=self.room_var,
                                       state='readonly', width=40)
        self.room_combo.pack(side=tk.LEFT, padx=4)
        self.room_combo.bind('<<ComboboxSelected>>', self._on_room_change)

        toolbar = ttk.Frame(left)
        toolbar.pack(fill=tk.X, padx=4, pady=2)
        ttk.Button(toolbar, text="Clear Room", command=self._clear_room).pack(side=tk.LEFT, padx=2)

        # Split: slot list + map
        inner_pw = ttk.PanedWindow(left, orient=tk.HORIZONTAL)
        inner_pw.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # Slot list
        slot_frame = ttk.Frame(inner_pw)
        inner_pw.add(slot_frame, weight=1)
        ttk.Label(slot_frame, text="Item Slots").pack(anchor=tk.W)
        self.slot_tree = ttk.Treeview(slot_frame, columns=('type', 'item_id', 'pos'),
                                       show='headings', height=15)
        self.slot_tree.heading('type', text='Type')
        self.slot_tree.heading('item_id', text='Item ID')
        self.slot_tree.heading('pos', text='Position')
        self.slot_tree.column('type', width=50)
        self.slot_tree.column('item_id', width=80)
        self.slot_tree.column('pos', width=80)
        self.slot_tree.pack(fill=tk.BOTH, expand=True)
        self.slot_tree.bind('<<TreeviewSelect>>', self._on_slot_select)

        slot_scroll = ttk.Scrollbar(slot_frame, orient=tk.VERTICAL, command=self.slot_tree.yview)
        self.slot_tree.configure(yscrollcommand=slot_scroll.set)
        slot_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # Map canvas
        map_frame = ttk.Frame(inner_pw)
        inner_pw.add(map_frame, weight=2)
        ttk.Label(map_frame, text="Position Map").pack(anchor=tk.W)
        self.map_canvas = tk.Canvas(map_frame, bg='#f5f5f5', width=300, height=300)
        self.map_canvas.pack(fill=tk.BOTH, expand=True)

        # Right: slot properties
        right = ttk.Frame(pw, padding=8)
        pw.add(right, weight=1)
        ttk.Label(right, text="Slot Properties", font=('', 11, 'bold')).pack(anchor=tk.W)
        self.slot_label = ttk.Label(right, text="No slot selected")
        self.slot_label.pack(anchor=tk.W, pady=(4, 8))

        self.slot_vars = {}
        for field in ('type', 'item_id', 'flags', 'x', 'y'):
            f = ttk.Frame(right)
            f.pack(fill=tk.X, pady=2)
            ttk.Label(f, text=field, width=10).pack(side=tk.LEFT)
            var = tk.StringVar(value='0')
            entry = ttk.Entry(f, textvariable=var, width=12)
            entry.pack(side=tk.LEFT, padx=4)
            self.slot_vars[field] = var

        btn_frame = ttk.Frame(right)
        btn_frame.pack(fill=tk.X, pady=8)
        ttk.Button(btn_frame, text="Apply", command=self._apply_slot).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text="Clear Slot", command=self._clear_slot).pack(side=tk.LEFT, padx=2)

        # Room style
        style_frame = ttk.LabelFrame(right, text="Room Style", padding=4)
        style_frame.pack(fill=tk.X, pady=8)
        sf = ttk.Frame(style_frame)
        sf.pack(fill=tk.X)
        ttk.Label(sf, text="Style:").pack(side=tk.LEFT)
        self.style_var = tk.StringVar(value='0')
        ttk.Entry(sf, textvariable=self.style_var, width=8).pack(side=tk.LEFT, padx=4)
        ttk.Button(sf, text="Set", command=self._set_room_style).pack(side=tk.LEFT, padx=2)

    def load(self, data):
        self.data = data
        raw_hex = data.get('raw_hex', '')
        if raw_hex:
            raw_bytes = bytes.fromhex(raw_hex)
            parsed = parse_fgdata_rooms(raw_bytes)
            if parsed:
                _, self.record_size, self.rooms = parsed
            else:
                self.rooms = []
                self.record_size = 0
        else:
            self.rooms = data.get('rooms', [])
            self.record_size = 0

        room_names = [f"Room {i} (style=0x{r['room_style']:02X})" for i, r in enumerate(self.rooms)]
        self.room_combo['values'] = room_names
        if room_names:
            self.room_combo.current(0)
            self.current_room = 0
        self._refresh_slots()

    def get_data(self):
        if self.record_size > 0:
            self.data['raw_hex'] = rooms_to_raw_hex(self.rooms, self.record_size)
        return None  # data modified in-place

    def _on_room_change(self, event=None):
        idx = self.room_combo.current()
        if idx >= 0:
            self.current_room = idx
            self._refresh_slots()

    def _refresh_slots(self):
        self.slot_tree.delete(*self.slot_tree.get_children())
        self.selected_slot = None
        if not self.rooms or self.current_room >= len(self.rooms):
            return
        room = self.rooms[self.current_room]
        self.style_var.set(f"0x{room['room_style']:02X}")
        for i, entry in enumerate(room['entries']):
            if entry.get('empty', False):
                self.slot_tree.insert('', 'end', iid=str(i),
                                      values=('--', '--', '--'))
            else:
                self.slot_tree.insert('', 'end', iid=str(i),
                                      values=(entry['type'],
                                              f"0x{entry['item_id']:04X}",
                                              f"({entry['x']},{entry['y']})"))
        self._redraw_map()

    def _on_slot_select(self, event=None):
        sel = self.slot_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        self.selected_slot = idx
        room = self.rooms[self.current_room]
        entry = room['entries'][idx]
        self.slot_label.config(text=f"Slot [{idx}]")
        if entry.get('empty', False):
            for var in self.slot_vars.values():
                var.set('0')
        else:
            self.slot_vars['type'].set(str(entry['type']))
            self.slot_vars['item_id'].set(f"0x{entry['item_id']:04X}")
            self.slot_vars['flags'].set(f"0x{entry['flags']:02X}")
            self.slot_vars['x'].set(str(entry['x']))
            self.slot_vars['y'].set(str(entry['y']))
        self._redraw_map()

    def _parse_int(self, s):
        s = s.strip()
        if s.startswith('0x') or s.startswith('0X'):
            return int(s, 16)
        return int(s)

    def _apply_slot(self):
        if self.selected_slot is None:
            return
        room = self.rooms[self.current_room]
        entry = room['entries'][self.selected_slot]
        try:
            entry['type'] = self._parse_int(self.slot_vars['type'].get()) & 0xFF
            entry['item_id'] = self._parse_int(self.slot_vars['item_id'].get()) & 0xFFFF
            entry['flags'] = self._parse_int(self.slot_vars['flags'].get()) & 0xFF
            entry['x'] = self._parse_int(self.slot_vars['x'].get()) & 0xFF
            entry['y'] = self._parse_int(self.slot_vars['y'].get()) & 0xFF
            entry['empty'] = False
        except ValueError:
            messagebox.showwarning("Error", "Invalid integer value")
            return
        self.app.mark_modified()
        self._refresh_slots()
        self.app.status(f"Updated room {self.current_room} slot {self.selected_slot}")

    def _clear_slot(self):
        if self.selected_slot is None:
            return
        room = self.rooms[self.current_room]
        entry = room['entries'][self.selected_slot]
        entry['type'] = 0x0C
        entry['item_id'] = 0x0C0C
        entry['flags'] = 0x0C
        entry['x'] = 0x0C
        entry['y'] = 0x0C
        entry['empty'] = True
        self.app.mark_modified()
        self._refresh_slots()

    def _clear_room(self):
        if not self.rooms:
            return
        if not messagebox.askyesno("Confirm", f"Clear all items in room {self.current_room}?"):
            return
        room = self.rooms[self.current_room]
        for entry in room['entries']:
            entry['type'] = 0x0C
            entry['item_id'] = 0x0C0C
            entry['flags'] = 0x0C
            entry['x'] = 0x0C
            entry['y'] = 0x0C
            entry['empty'] = True
        self.app.mark_modified()
        self._refresh_slots()
        self.app.status(f"Cleared room {self.current_room}")

    def _set_room_style(self):
        if not self.rooms:
            return
        try:
            val = self._parse_int(self.style_var.get()) & 0xFF
        except ValueError:
            messagebox.showwarning("Error", "Invalid style value")
            return
        self.rooms[self.current_room]['room_style'] = val
        self.app.mark_modified()
        # Update combo display
        names = [f"Room {i} (style=0x{r['room_style']:02X})" for i, r in enumerate(self.rooms)]
        self.room_combo['values'] = names
        self.room_combo.current(self.current_room)
        self.app.status(f"Set room {self.current_room} style = 0x{val:02X}")

    def _redraw_map(self):
        self.map_canvas.delete('all')
        if not self.rooms or self.current_room >= len(self.rooms):
            return
        room = self.rooms[self.current_room]
        placed = [(i, e) for i, e in enumerate(room['entries']) if not e.get('empty', False)]
        if not placed:
            self.map_canvas.create_text(150, 150, text="(empty room)", fill='gray')
            return

        cs = self.MAP_CELL
        # Draw grid background
        for gx in range(16):
            for gy in range(16):
                x0 = gx * cs + 4
                y0 = gy * cs + 4
                self.map_canvas.create_rectangle(x0, y0, x0 + cs, y0 + cs,
                                                 fill='#fafafa', outline='#e0e0e0')

        for i, entry in placed:
            x = entry['x']
            y = entry['y']
            x0 = x * cs + 4
            y0 = y * cs + 4
            color = '#ef5350' if i == self.selected_slot else '#42a5f5'
            self.map_canvas.create_rectangle(x0, y0, x0 + cs, y0 + cs,
                                             fill=color, outline='#333')
            self.map_canvas.create_text(x0 + cs // 2, y0 + cs // 2,
                                        text=str(i), font=('', 7), fill='white')


# ============================================================================
# TEMPLATE GRID EDITOR
# ============================================================================

class TemplateGridEditor(ttk.Frame):
    """Terrain template grid editor for TemplateData files."""

    CELL_SIZE = 20
    TERRAIN_COLORS = [
        '#d9d9d9',  # 0: empty/default
        '#66bb6a',  # 1: grass
        '#42a5f5',  # 2: water
        '#ffa726',  # 3: sand
        '#8d6e63',  # 4: dirt
        '#ab47bc',  # 5: cliff
        '#ef5350',  # 6: building
        '#26c6da',  # 7: bridge
        '#78909c',  # 8: rock
        '#ffee58',  # 9: flower
    ]

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.rows = []
        self.row_width = 0
        self.selected = None  # (row, col)
        self._build_ui()

    def _build_ui(self):
        pw = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(pw)
        pw.add(left, weight=3)

        toolbar = ttk.Frame(left)
        toolbar.pack(fill=tk.X, padx=4, pady=2)
        ttk.Button(toolbar, text="Clear All", command=self._clear_all).pack(side=tk.LEFT, padx=2)
        ttk.Label(toolbar, text="  Paint value:").pack(side=tk.LEFT, padx=2)
        self.paint_var = tk.StringVar(value='0')
        ttk.Entry(toolbar, textvariable=self.paint_var, width=6).pack(side=tk.LEFT, padx=2)

        canvas_frame = ttk.Frame(left)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # Scrollable canvas
        self.canvas = tk.Canvas(canvas_frame, bg='white')
        v_scroll = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self.canvas.yview)
        h_scroll = ttk.Scrollbar(canvas_frame, orient=tk.HORIZONTAL, command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        v_scroll.grid(row=0, column=1, sticky='ns')
        h_scroll.grid(row=1, column=0, sticky='ew')
        canvas_frame.rowconfigure(0, weight=1)
        canvas_frame.columnconfigure(0, weight=1)

        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_paint)

        # Right panel
        right = ttk.Frame(pw, padding=8)
        pw.add(right, weight=1)
        ttk.Label(right, text="Cell Properties", font=('', 11, 'bold')).pack(anchor=tk.W)
        self.prop_label = ttk.Label(right, text="No cell selected")
        self.prop_label.pack(anchor=tk.W, pady=(4, 8))

        f = ttk.Frame(right)
        f.pack(fill=tk.X, pady=2)
        ttk.Label(f, text="Value:", width=10).pack(side=tk.LEFT)
        self.val_var = tk.StringVar(value='0')
        ttk.Entry(f, textvariable=self.val_var, width=10).pack(side=tk.LEFT, padx=4)

        ttk.Button(right, text="Apply", command=self._apply_value).pack(pady=8, anchor=tk.W)

        # Info
        self.info_label = ttk.Label(right, text="", wraplength=200)
        self.info_label.pack(anchor=tk.W, pady=8)

    def load(self, data):
        self.rows = data.get('rows', [])
        self.row_width = data.get('_row_width', 0)
        self.selected = None
        num_cols = len(self.rows[0]) if self.rows else 0
        self.info_label.config(text=f"Grid: {len(self.rows)} rows × {num_cols} cols\n"
                               f"Row width: {self.row_width} bytes")
        self._redraw()

    def get_data(self):
        return self.rows

    def _color_for_value(self, val):
        if val == 0:
            return self.TERRAIN_COLORS[0]
        idx = (val % (len(self.TERRAIN_COLORS) - 1)) + 1
        return self.TERRAIN_COLORS[idx]

    def _redraw(self):
        self.canvas.delete('all')
        cs = self.CELL_SIZE
        for r, row in enumerate(self.rows):
            for c, val in enumerate(row):
                x0 = c * cs
                y0 = r * cs
                color = self._color_for_value(val)
                outline = '#ef5350' if self.selected == (r, c) else '#ccc'
                w = 2 if self.selected == (r, c) else 1
                self.canvas.create_rectangle(x0, y0, x0 + cs, y0 + cs,
                                             fill=color, outline=outline, width=w)
        num_cols = max((len(r) for r in self.rows), default=0)
        self.canvas.config(scrollregion=(0, 0, num_cols * cs, len(self.rows) * cs))

    def _rc_from_xy(self, x, y):
        cs = self.CELL_SIZE
        # Adjust for scroll position
        cx = self.canvas.canvasx(x)
        cy = self.canvas.canvasy(y)
        col = int(cx) // cs
        row = int(cy) // cs
        if 0 <= row < len(self.rows) and 0 <= col < len(self.rows[row]):
            return row, col
        return None

    def _on_click(self, event):
        rc = self._rc_from_xy(event.x, event.y)
        if rc:
            self.selected = rc
            r, c = rc
            self.prop_label.config(text=f"Cell [{r}, {c}]")
            self.val_var.set(str(self.rows[r][c]))
            self._redraw()

    def _on_paint(self, event):
        rc = self._rc_from_xy(event.x, event.y)
        if rc:
            r, c = rc
            try:
                val = int(self.paint_var.get().strip(), 0)
            except ValueError:
                return
            if self.rows[r][c] != val:
                self.rows[r][c] = val
                self.app.mark_modified()
                self._redraw()

    def _apply_value(self):
        if self.selected is None:
            return
        r, c = self.selected
        try:
            val = int(self.val_var.get().strip(), 0)
        except ValueError:
            messagebox.showwarning("Error", "Invalid integer")
            return
        if val < 0 or val > 0xFFFF:
            messagebox.showwarning("Error", "Value must be 0-65535")
            return
        self.rows[r][c] = val
        self.app.mark_modified()
        self._redraw()
        self.app.status(f"Set [{r},{c}] = {val}")

    def _clear_all(self):
        if not messagebox.askyesno("Confirm", "Clear all cells to 0?"):
            return
        for row in self.rows:
            for i in range(len(row)):
                row[i] = 0
        self.app.mark_modified()
        self._redraw()
        self.app.status("Cleared all cells")


# ============================================================================
# GENERIC RECORD EDITOR (table view)
# ============================================================================

class GenericRecordEditor(ttk.Frame):
    """Table view editor for structured parameter files and generic records."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.data = {}
        self.records = []
        self.columns = []
        self.sort_col = None
        self.sort_reverse = False
        self.filter_text = ''
        self._build_ui()

    def _build_ui(self):
        toolbar = ttk.Frame(self)
        toolbar.pack(fill=tk.X, padx=4, pady=2)
        ttk.Button(toolbar, text="Add Record", command=self._add_record).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Delete Record", command=self._delete_record).pack(side=tk.LEFT, padx=2)
        ttk.Button(toolbar, text="Duplicate Record", command=self._dup_record).pack(side=tk.LEFT, padx=2)
        ttk.Label(toolbar, text="  Filter:").pack(side=tk.LEFT, padx=2)
        self.filter_var = tk.StringVar()
        self.filter_var.trace_add('write', self._on_filter_change)
        ttk.Entry(toolbar, textvariable=self.filter_var, width=20).pack(side=tk.LEFT, padx=2)

        # Table
        table_frame = ttk.Frame(self)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        self.tree = ttk.Treeview(table_frame, show='headings', selectmode='browse')
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=y_scroll.set)

        x_scroll = ttk.Scrollbar(self, orient=tk.HORIZONTAL, command=self.tree.xview)
        x_scroll.pack(fill=tk.X, padx=4)
        self.tree.configure(xscrollcommand=x_scroll.set)

        self.tree.bind('<Double-1>', self._on_double_click)

        # Edit panel
        self.edit_frame = ttk.LabelFrame(self, text="Edit Record", padding=4)
        self.edit_frame.pack(fill=tk.X, padx=4, pady=4)
        self.edit_widgets = {}

    def load(self, data):
        self.data = data
        self.records = data.get('records', [])

        # Determine columns
        if self.records:
            first = self.records[0]
            if isinstance(first, dict):
                self.columns = list(first.keys())
            elif isinstance(first, list):
                self.columns = [f"[{i}]" for i in range(len(first))]
            else:
                self.columns = ["value"]
        else:
            self.columns = []

        self._setup_columns()
        self._refresh_table()

    def get_data(self):
        return self.records

    def _setup_columns(self):
        # Add index column
        all_cols = ['#'] + self.columns
        self.tree['columns'] = all_cols
        self.tree.column('#', width=50, stretch=False)
        self.tree.heading('#', text='#', command=lambda: self._sort_by('#'))
        for col in self.columns:
            self.tree.heading(col, text=col, command=lambda c=col: self._sort_by(c))
            self.tree.column(col, width=100, minwidth=60)

    def _refresh_table(self):
        self.tree.delete(*self.tree.get_children())
        filter_lower = self.filter_text.lower()

        for idx, record in enumerate(self.records):
            if isinstance(record, dict):
                vals = [self._format_cell(v) for v in record.values()]
            elif isinstance(record, list):
                vals = [self._format_cell(v) for v in record]
            else:
                vals = [self._format_cell(record)]

            row_str = ' '.join(str(v) for v in vals).lower()
            if filter_lower and filter_lower not in row_str:
                continue

            self.tree.insert('', 'end', iid=str(idx), values=[idx] + vals)

    def _format_cell(self, val):
        if isinstance(val, dict):
            # Nibble/bitfield sub-values
            return str(val)
        if isinstance(val, str) and val.startswith('#') and len(val) == 9:
            return val  # Color hex
        return str(val)

    def _sort_by(self, col):
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = False

        if col == '#':
            # Already in natural order; just reverse if needed
            self.records.reverse() if self.sort_reverse else None
        else:
            col_idx = self.columns.index(col) if col in self.columns else 0
            def key_fn(rec):
                if isinstance(rec, dict):
                    v = list(rec.values())[col_idx] if col_idx < len(rec) else ''
                elif isinstance(rec, list):
                    v = rec[col_idx] if col_idx < len(rec) else ''
                else:
                    v = rec
                if isinstance(v, (int, float)):
                    return (0, v)
                return (1, str(v))
            self.records.sort(key=key_fn, reverse=self.sort_reverse)

        self._refresh_table()

    def _on_filter_change(self, *args):
        self.filter_text = self.filter_var.get()
        self._refresh_table()

    def _on_double_click(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        self._show_edit_panel(idx)

    def _show_edit_panel(self, idx):
        # Clear old widgets
        for w in self.edit_frame.winfo_children():
            w.destroy()
        self.edit_widgets = {}

        record = self.records[idx]
        ttk.Label(self.edit_frame, text=f"Record #{idx}",
                  font=('', 10, 'bold')).grid(row=0, column=0, columnspan=2, sticky='w')

        if isinstance(record, dict):
            items = list(record.items())
        elif isinstance(record, list):
            items = [(f"[{i}]", v) for i, v in enumerate(record)]
        else:
            items = [("value", record)]

        # Create a scrollable area if many fields
        row_offset = 1
        for i, (key, val) in enumerate(items):
            r = row_offset + i
            ttk.Label(self.edit_frame, text=str(key)).grid(row=r, column=0, sticky='w', padx=(0, 8))
            if isinstance(val, dict):
                # Sub-fields (nibble/bitfield)
                sub_frame = ttk.Frame(self.edit_frame)
                sub_frame.grid(row=r, column=1, sticky='w')
                sub_vars = {}
                for j, (sk, sv) in enumerate(val.items()):
                    ttk.Label(sub_frame, text=f"{sk}:").grid(row=0, column=j * 2, padx=2)
                    sv_var = tk.StringVar(value=str(sv))
                    ttk.Entry(sub_frame, textvariable=sv_var, width=6).grid(row=0, column=j * 2 + 1, padx=2)
                    sub_vars[sk] = sv_var
                self.edit_widgets[key] = ('dict', sub_vars)
            else:
                var = tk.StringVar(value=str(val))
                ttk.Entry(self.edit_frame, textvariable=var, width=20).grid(row=r, column=1, sticky='w')
                self.edit_widgets[key] = ('scalar', var)

        btn_row = row_offset + len(items)
        ttk.Button(self.edit_frame, text="Save",
                   command=lambda: self._save_edit(idx)).grid(row=btn_row, column=0, pady=4, sticky='w')

    def _save_edit(self, idx):
        record = self.records[idx]
        if isinstance(record, dict):
            for key in record:
                if key not in self.edit_widgets:
                    continue
                kind, widget = self.edit_widgets[key]
                if kind == 'dict':
                    new_val = OrderedDict()
                    for sk, sv_var in widget.items():
                        try:
                            new_val[sk] = self._smart_parse(sv_var.get())
                        except ValueError:
                            messagebox.showwarning("Error", f"Invalid value for {key}.{sk}")
                            return
                    record[key] = new_val
                else:
                    try:
                        record[key] = self._smart_parse(widget.get())
                    except ValueError:
                        messagebox.showwarning("Error", f"Invalid value for {key}")
                        return
        elif isinstance(record, list):
            for i in range(len(record)):
                key = f"[{i}]"
                if key not in self.edit_widgets:
                    continue
                _, var = self.edit_widgets[key]
                try:
                    record[i] = self._smart_parse(var.get())
                except ValueError:
                    messagebox.showwarning("Error", f"Invalid value for index {i}")
                    return

        self.app.mark_modified()
        self._refresh_table()
        self.app.status(f"Updated record #{idx}")

    def _smart_parse(self, s):
        """Parse a value string, preserving type where possible."""
        s = s.strip()
        if not s:
            return s
        # Hex color
        if s.startswith('#') and len(s) == 9:
            return s
        # Hex int
        if s.startswith('0x') or s.startswith('0X'):
            return int(s, 16)
        # Float
        if '.' in s:
            try:
                return float(s)
            except ValueError:
                pass
        # Int
        try:
            return int(s)
        except ValueError:
            pass
        return s

    def _add_record(self):
        if not self.records:
            messagebox.showinfo("Add", "Cannot determine record structure (no existing records).")
            return
        template = self.records[-1]
        if isinstance(template, dict):
            new_rec = OrderedDict()
            for k, v in template.items():
                if isinstance(v, dict):
                    new_rec[k] = OrderedDict((sk, 0) for sk in v)
                elif isinstance(v, (int, float)):
                    new_rec[k] = 0
                elif isinstance(v, str):
                    new_rec[k] = ""
                else:
                    new_rec[k] = v
        elif isinstance(template, list):
            new_rec = [0] * len(template)
        else:
            new_rec = 0
        self.records.append(new_rec)
        self.app.mark_modified()
        self._refresh_table()
        self.app.status(f"Added record #{len(self.records) - 1}")

    def _delete_record(self):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if not messagebox.askyesno("Confirm", f"Delete record #{idx}?"):
            return
        del self.records[idx]
        self.app.mark_modified()
        self._refresh_table()
        self.app.status(f"Deleted record #{idx}")

    def _dup_record(self):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        new_rec = copy.deepcopy(self.records[idx])
        self.records.insert(idx + 1, new_rec)
        self.app.mark_modified()
        self._refresh_table()
        self.app.status(f"Duplicated record #{idx}")


# ============================================================================
# MAIN APPLICATION
# ============================================================================

class GardenGUI(tk.Tk):
    """Main application window."""

    def __init__(self):
        super().__init__()
        self.title("Garden GUI - ACNL .bin Editor")
        self.geometry("1100x700")
        self.minsize(800, 500)

        self.current_file = None
        self.data = None
        self.modified = False
        self.editor = None

        self._build_menu()
        self._build_layout()
        self._update_title()

    def _build_menu(self):
        menubar = tk.Menu(self)
        self.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open JSON…", command=self.open_file, accelerator="Ctrl+O")
        file_menu.add_command(label="Save JSON", command=self.save_file, accelerator="Ctrl+S")
        file_menu.add_command(label="Save JSON As…", command=self.save_file_as,
                              accelerator="Ctrl+Shift+S")
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_menu)

        self.bind_all('<Control-o>', lambda e: self.open_file())
        self.bind_all('<Control-s>', lambda e: self.save_file())
        self.bind_all('<Control-Shift-s>', lambda e: self.save_file_as())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_layout(self):
        # Main paned window: left info panel + center editor
        self.main_pw = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        self.main_pw.pack(fill=tk.BOTH, expand=True)

        # Left panel: file info
        left = ttk.Frame(self.main_pw, padding=8)
        self.main_pw.add(left, weight=0)

        ttk.Label(left, text="File Info", font=('', 11, 'bold')).pack(anchor=tk.W)
        self.info_tree = ttk.Treeview(left, show='tree', height=20)
        self.info_tree.pack(fill=tk.BOTH, expand=True, pady=4)
        self.info_tree.column('#0', width=220)

        # Center: editor area
        self.editor_frame = ttk.Frame(self.main_pw)
        self.main_pw.add(self.editor_frame, weight=1)

        # Placeholder
        self.placeholder = ttk.Label(self.editor_frame,
                                     text="Open a JSON file to begin editing.\n\n"
                                          "File → Open JSON  (Ctrl+O)\n\n"
                                          "Supported formats:\n"
                                          "  • Strc grid files (16×16 grid)\n"
                                          "  • MyDesign palettes (color swatches)\n"
                                          "  • FgData room layouts\n"
                                          "  • TemplateData terrain grids\n"
                                          "  • Any parameter .bin (table editor)",
                                     font=('', 12), foreground='gray',
                                     justify=tk.CENTER)
        self.placeholder.pack(expand=True)

        # Status bar
        self.statusbar = ttk.Label(self, text="Ready", relief=tk.SUNKEN, anchor=tk.W,
                                   padding=(4, 2))
        self.statusbar.pack(fill=tk.X, side=tk.BOTTOM)

    def status(self, msg):
        self.statusbar.config(text=msg)

    def mark_modified(self):
        self.modified = True
        self._update_title()

    def _update_title(self):
        mod = " *" if self.modified else ""
        fname = os.path.basename(self.current_file) if self.current_file else "(no file)"
        self.title(f"Garden GUI - {fname}{mod}")

    # ------------------------------------------------------------------
    # File operations
    # ------------------------------------------------------------------

    def open_file(self, path=None):
        if self.modified:
            ans = messagebox.askyesnocancel("Unsaved Changes",
                                            "Save changes before opening a new file?")
            if ans is None:
                return
            if ans:
                self.save_file()

        if path is None:
            path = filedialog.askopenfilename(
                title="Open JSON File",
                filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
                initialdir=os.getcwd())
        if not path:
            return

        try:
            with open(path) as f:
                self.data = json.load(f, object_pairs_hook=OrderedDict)
        except Exception as e:
            messagebox.showerror("Load Error", f"Failed to load {path}:\n{e}")
            return

        self.current_file = path
        self.modified = False
        self._update_title()
        self._populate_info()
        self._create_editor()
        self.status(f"Loaded: {path}")

    def save_file(self):
        if self.current_file is None:
            self.save_file_as()
            return
        self._collect_editor_data()
        try:
            with open(self.current_file, 'w') as f:
                json.dump(self.data, f, indent=2)
        except Exception as e:
            messagebox.showerror("Save Error", f"Failed to save:\n{e}")
            return
        self.modified = False
        self._update_title()
        self.status(f"Saved: {self.current_file}")

    def save_file_as(self):
        path = filedialog.asksaveasfilename(
            title="Save JSON As",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
            defaultextension=".json",
            initialdir=os.path.dirname(self.current_file) if self.current_file else os.getcwd())
        if not path:
            return
        self.current_file = path
        self.save_file()

    def _on_close(self):
        if self.modified:
            ans = messagebox.askyesnocancel("Unsaved Changes",
                                            "Save changes before exiting?")
            if ans is None:
                return
            if ans:
                self.save_file()
        self.destroy()

    # ------------------------------------------------------------------
    # Info panel
    # ------------------------------------------------------------------

    def _populate_info(self):
        self.info_tree.delete(*self.info_tree.get_children())
        if self.data is None:
            return

        for key, val in self.data.items():
            if key.startswith('_') or key in ('records', 'grid', 'colors', 'rows',
                                               'raw_hex', 'rooms', 'header_hex',
                                               'trailing_hex', 'entries', 'terrain_types'):
                display = ""
                if key == 'records':
                    display = f"({len(val)} records)"
                elif key == 'grid':
                    display = f"({len(val)} rows)"
                elif key == 'colors':
                    display = f"({len(val)} colors)"
                elif key == 'rows':
                    display = f"({len(val)} rows)"
                elif key == 'raw_hex':
                    display = f"({len(val) // 2} bytes)"
                elif key == 'terrain_types':
                    display = f"({len(val)} values)"
                elif key.startswith('_'):
                    display = str(val)
                self.info_tree.insert('', 'end', text=f"{key}: {display}")
            else:
                self.info_tree.insert('', 'end', text=f"{key}: {val}")

    # ------------------------------------------------------------------
    # Editor creation
    # ------------------------------------------------------------------

    def _create_editor(self):
        # Remove old editor
        if self.editor:
            self.editor.destroy()
            self.editor = None
        if self.placeholder:
            self.placeholder.destroy()
            self.placeholder = None

        fmt = detect_format(self.data)

        if fmt == 'strc_grid':
            self.editor = StrcGridEditor(self.editor_frame, self)
            self.editor.pack(fill=tk.BOTH, expand=True)
            self.editor.load(self.data)
            self.status(f"Strc Grid Editor - {self.data.get('_file', '')}")

        elif fmt == 'mydesign_palette':
            self.editor = PaletteEditor(self.editor_frame, self)
            self.editor.pack(fill=tk.BOTH, expand=True)
            self.editor.load(self.data)
            self.status(f"Palette Editor - {self.data.get('_file', '')}")

        elif fmt == 'fgdata':
            self.editor = FgDataEditor(self.editor_frame, self)
            self.editor.pack(fill=tk.BOTH, expand=True)
            self.editor.load(self.data)
            self.status(f"FgData Room Editor - {self.data.get('_file', '')}")

        elif fmt == 'template_grid':
            self.editor = TemplateGridEditor(self.editor_frame, self)
            self.editor.pack(fill=tk.BOTH, expand=True)
            self.editor.load(self.data)
            self.status(f"Template Grid Editor - {self.data.get('_file', '')}")

        elif fmt in ('structured', 'byte_array', 'camp_npc', 'string_table',
                      'bg_grid', 'strc_index', 'sedata', 'minigame_param',
                      'minigame_chara', 'template_island_type', 'string_list',
                      'tkk_cam'):
            # Use generic record editor if there are records
            if 'records' in self.data:
                self.editor = GenericRecordEditor(self.editor_frame, self)
                self.editor.pack(fill=tk.BOTH, expand=True)
                self.editor.load(self.data)
                self.status(f"Record Editor ({fmt}) - {self.data.get('_file', '')}")
            elif 'entries' in self.data:
                # Wrap entries as records for the generic editor
                wrapped = OrderedDict(self.data)
                wrapped['records'] = wrapped.pop('entries')
                self.data['records'] = self.data.get('entries', [])
                self.editor = GenericRecordEditor(self.editor_frame, self)
                self.editor.pack(fill=tk.BOTH, expand=True)
                self.editor.load(self.data)
                self.status(f"Record Editor ({fmt}) - {self.data.get('_file', '')}")
            else:
                self._show_raw_json()

        else:
            # Fallback: if data has records, use generic editor
            if 'records' in self.data:
                self.editor = GenericRecordEditor(self.editor_frame, self)
                self.editor.pack(fill=tk.BOTH, expand=True)
                self.editor.load(self.data)
                self.status(f"Record Editor - {self.data.get('_file', '')}")
            else:
                self._show_raw_json()

    def _show_raw_json(self):
        """Fallback: show raw JSON in a text widget."""
        frame = ttk.Frame(self.editor_frame)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="Raw JSON (read-only for unsupported formats)",
                  font=('', 10, 'bold')).pack(anchor=tk.W, padx=4, pady=4)

        text = tk.Text(frame, wrap=tk.NONE, font=('Consolas', 10))
        text.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        y_sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=text.yview)
        y_sb.pack(side=tk.RIGHT, fill=tk.Y)
        text.configure(yscrollcommand=y_sb.set)

        # Insert JSON
        pretty = json.dumps(self.data, indent=2)
        text.insert('1.0', pretty)
        text.config(state=tk.DISABLED)
        self.editor = frame

    def _collect_editor_data(self):
        """Collect modified data from the current editor back into self.data."""
        if self.editor is None or self.data is None:
            return

        fmt = detect_format(self.data)

        if fmt == 'strc_grid' and isinstance(self.editor, StrcGridEditor):
            self.data['grid'] = self.editor.get_data()

        elif fmt == 'mydesign_palette' and isinstance(self.editor, PaletteEditor):
            self.data['colors'] = self.editor.get_data()

        elif fmt == 'fgdata' and isinstance(self.editor, FgDataEditor):
            self.editor.get_data()  # modifies in-place

        elif fmt == 'template_grid' and isinstance(self.editor, TemplateGridEditor):
            self.data['rows'] = self.editor.get_data()

        elif isinstance(self.editor, GenericRecordEditor):
            self.data['records'] = self.editor.get_data()
            # Update record count metadata
            if '_record_count' in self.data:
                self.data['_record_count'] = len(self.data['records'])


# ============================================================================
# Entry point
# ============================================================================

def main():
    app = GardenGUI()

    if len(sys.argv) > 1:
        path = sys.argv[1]
        if os.path.isfile(path):
            app.after(100, lambda: app.open_file(path))
        else:
            print(f"Warning: File not found: {path}", file=sys.stderr)

    app.mainloop()


if __name__ == '__main__':
    main()
