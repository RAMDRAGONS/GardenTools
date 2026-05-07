#!/usr/bin/env python3
"""
garden_bin.py - Comprehensive .bin file handler for Animal Crossing: New Leaf
Handles ALL .bin files in romfs/ with 1:1 round-trip serialization.
Parameter files are converted to human-readable JSON.
Non-parameter files (textures, sound, grids) are stored as hex for exact round-trip.

Usage:
    python3 garden_bin.py deserialize <bin_path> <output_path>
    python3 garden_bin.py serialize <json_path> <output_path>
    python3 garden_bin.py verify <romfs_dir_or_file>
    python3 garden_bin.py dump_all <romfs_dir> <output_dir>
    python3 garden_bin.py rebuild_all <json_dir> <output_dir>
"""

import os
import struct
import json
import sys
import math
from pathlib import Path
from collections import OrderedDict

# ============================================================================
# FIELD DEFINITIONS FOR ALL PARAMETER .BIN FILES
# Each config: header_size, record_size, fields[], optional trailing_size
# Fields: (name, struct_format) - see struct module for format codes
# ============================================================================

# --- Common 16-byte header files (magic: 0xBB8, 0x3E8, 0, 0) ---

BADGE_PARAMETER = {
    "header_size": 16,
    "record_size": 40,
    "fields": [
        ("threshold_bronze", "H"),      # 0: Count needed for bronze
        ("padding_02", "H"),            # 2: Padding (always 0)
        ("threshold_silver", "I"),      # 4: Count needed for silver
        ("threshold_gold", "I"),        # 8: Count needed for gold
        ("reward_icon_bronze", "I"),    # 12: Badge icon index (bronze)
        ("reward_icon_silver", "I"),    # 16: Badge icon index (silver)
        ("reward_icon_gold", "I"),      # 20: Badge icon index (gold)
        ("badge_category", "H"),        # 24: Badge category/group
        ("tracking_type", "H"),         # 26: Stat tracking type
        ("display_index_bronze", "I"),  # 28: Display order index (bronze)
        ("display_index_silver", "I"),  # 32: Display order index (silver)
        ("display_index_gold", "I"),    # 36: Display order index (gold)
    ]
}

ENVIRONMENT_PARAMETER = {
    "header_size": 16,
    "record_size": 140,
    "fields": [
        ("ground_light_color", "I"),   # 0: Ground bounce light RGBA
        ("river_color", "I"),          # 4: River surface color RGBA
        ("ocean_color", "I"),          # 8: Ocean surface color RGBA
        ("building_shadow_color", "I"),# 12: Building shadow tint RGBA
        ("sky_top_color", "I"),        # 16: Sky gradient top RGBA
        ("sky_bottom_color", "I"),     # 20: Sky gradient bottom RGBA
        ("sun_color", "I"),            # 24: Sun color RGBA
        ("moon_color", "I"),           # 28: Moon color RGBA
        ("fog_color", "I"),            # 32: Fog color RGBA
        ("cloud_color_1", "I"),        # 36: Cloud color 1 RGBA
        ("cloud_color_2", "I"),        # 40: Cloud color 2 RGBA
        ("cloud_color_3", "I"),        # 44: Cloud color 3
        ("cloud_color_4", "I"),        # 48: Cloud color 4
        ("cloud_color_5", "I"),        # 52: Cloud color 5
        ("cloud_color_6", "I"),        # 56: Cloud color 6
        ("waterfall_color", "I"),      # 60: Waterfall color RGBA
        ("ambient_light_color", "I"),  # 64: Ambient light color
        ("specular_color", "I"),       # 68: Specular highlight color
        ("shadow_color", "I"),         # 72: Shadow color
        ("directional_light_color", "I"), # 76: Directional light color RGBA
        ("character_light_color", "I"),# 80: Character light tint RGBA
        ("rim_light_color", "I"),      # 84: Rim/back light color RGBA
        ("shadow_intensity", "f"),     # 88: Shadow intensity (float)
        ("light_intensity", "f"),      # 92: Main light intensity (float)
        ("color_mult_r", "f"),         # 96: Color multiplier R (float)
        ("color_mult_g", "f"),         # 100: Color multiplier G (float)
        ("color_mult_b", "f"),         # 104: Color multiplier B (float)
        ("fog_density", "f"),          # 108: Fog density
        ("sky_intensity", "f"),        # 112: Sky intensity multiplier
        ("waterfall_intensity", "f"),  # 116: Waterfall light intensity
        ("ambient_intensity", "f"),    # 120: Ambient light intensity
        ("fog_near_distance", "f"),    # 124: Fog near plane distance
        ("fog_far_distance", "f"),     # 128: Fog far plane distance
        ("bloom_near_distance", "f"),  # 132: Bloom near plane distance
        ("bloom_far_distance", "f"),   # 136: Bloom far plane distance
    ]
}

LAMP_COLOR = {
    "header_size": 16,
    "record_size": 36,
    "fields": [
        ("ambient_r", "f"),            # 0: Ambient light R component
        ("ambient_g", "f"),            # 4: Ambient light G component
        ("ambient_b", "f"),            # 8: Ambient light B component
        ("diffuse_r", "f"),            # 12: Diffuse light R component
        ("diffuse_g", "f"),            # 16: Diffuse light G component
        ("diffuse_b", "f"),            # 20: Diffuse light B component
        ("specular_r", "f"),           # 24: Specular light R component
        ("specular_g", "f"),           # 28: Specular light G component
        ("specular_b", "f"),           # 32: Specular light B component
    ]
}

FIREWORKS_COLOR = {
    "header_size": 16,
    "record_size": 40,
    "fields": [
        ("color_1", "I"),              # 0: Firework color 1 RGBA
        ("color_2", "I"),              # 4: Firework color 2 RGBA
        ("color_3", "I"),              # 8: Firework color 3 RGBA
        ("color_4", "I"),              # 12: Firework color 4 RGBA
        ("size", "f"),                 # 16: Firework size
        ("speed", "f"),                # 20: Expansion speed
        ("lifetime", "f"),             # 24: Particle lifetime
        ("gravity", "f"),              # 28: Gravity influence
        ("spread", "f"),               # 32: Spread angle
        ("brightness", "f"),           # 36: Brightness
    ]
}

TOUR_DETAIL_TBL = {
    "header_size": 16,
    "record_size": 20,
    "fields": [
        ("tour_type", "H"),            # 0: Tour type/category (0-11)
        ("tour_subtype", "H"),         # 2: Tour subtype variant
        ("difficulty", "H"),           # 4: Difficulty level
        ("time_limit", "H"),           # 6: Time limit value
        ("target_score", "H"),         # 8: Target score/count needed
        ("medal_threshold", "H"),      # 10: Medal threshold (lo=bronze, hi=gold)
        ("reward_type", "H"),          # 12: Reward type
        ("reward_amount", "H"),        # 14: Reward amount
        ("item_pool_id", "H"),         # 16: Item/prize pool index
        ("flags", "H"),                # 18: Tour flags
    ]
}

# TourMedalTbl: 10 tour types × 5 difficulty-level medal thresholds + 7 flag bytes
TOUR_MEDAL_TBL = {
    "header_size": 16,
    "record_size": 5,
    "trailing_size": 7,
    "fields": [
        ("threshold_easy", "B"),       # 0: Medal threshold - easy difficulty
        ("threshold_normal", "B"),     # 1: Medal threshold - normal difficulty
        ("threshold_hard", "B"),       # 2: Medal threshold - hard difficulty
        ("threshold_expert", "B"),     # 3: Medal threshold - expert difficulty
        ("threshold_extreme", "B"),    # 4: Medal threshold - extreme difficulty
    ]
}

SPOTLIGHT_COLOR_TBL = {
    "header_size": 16,
    "record_size": 16,
    "fields": [
        ("color_index", "I"),          # 0: Color entry index (0-9)
        ("color_r", "f"),              # 4: Red component
        ("color_g", "f"),              # 8: Green component
        ("color_b", "f"),              # 12: Blue component
    ]
}

SPOTLIGHT_COLOR_PATTERN_TBL = {
    "header_size": 16,
    "record_size": 16,
    "fields": [
        ("color_index_0", "I"),        # 0: Spotlight color table index (beat 0)
        ("color_index_1", "I"),        # 4: Spotlight color table index (beat 1)
        ("color_index_2", "I"),        # 8: Spotlight color table index (beat 2)
        ("color_index_3", "I"),        # 12: Spotlight color table index (beat 3)
    ]
}

INSECT_FIELD_PARAMETER = {
    "header_size": 16,
    "record_size": 28,
    "fields": [
        ("spawn_rate_base", "f"),      # 0: Base spawn probability
        ("spawn_rate_max", "f"),       # 4: Maximum spawn rate
        ("spawn_radius", "f"),         # 8: Spawn radius from player
        ("despawn_rate", "f"),         # 12: Despawn probability
        ("movement_speed", "f"),       # 16: Movement speed
        ("flee_distance", "f"),        # 20: Distance to flee from player
        ("altitude_offset", "f"),      # 24: Spawn altitude/height offset
    ]
}

INSECT_FISH_BOOK_PARAM = {
    "header_size": 16,
    "record_size": 24,
    "fields": [
        ("offset_x", "f"),             # 0: 3D model X offset in encyclopedia view
        ("offset_y", "f"),             # 4: 3D model Y offset
        ("offset_z", "f"),             # 8: 3D model Z offset (depth)
        ("display_scale", "f"),        # 12: 3D model display scale
        ("rotation_y", "f"),           # 16: Y-axis rotation offset
        ("page_scale", "f"),           # 20: Overall page/camera scale
    ]
}

INSECT_FISH_SHOW_PARAM = {
    "header_size": 16,
    "record_size": 20,
    "trailing_size": 4,
    "fields": [
        ("model_offset_y", "f"),       # 0: 3D model Y offset
        ("scale_x", "f"),              # 4: Display scale X
        ("scale_y", "f"),              # 8: Display scale Y
        ("scale_z", "f"),              # 12: Display scale Z
        ("rotation_angle", "f"),       # 16: Model rotation angle
    ]
}

INSECT_MUSEUM_INFO = {
    "header_size": 16,
    "record_size": 16,
    "fields": [
        ("creature_id", "H"),          # 0: Creature identifier
        ("display_slot", "H"),         # 2: Museum display slot
        ("position_x", "f"),           # 4: Display X position
        ("position_y", "f"),           # 8: Display Y position
        ("position_z", "f"),           # 12: Display Z position
    ]
}

INSECT_MUSEUM_PARAMETER = {
    "header_size": 16,
    "record_size": 24,
    "fields": [
        ("display_scale", "f"),        # 0: Museum display model scale
        ("rotation_angle", "f"),       # 4: Model rotation angle
        ("camera_distance", "f"),      # 8: Camera distance to model
        ("animation_speed", "f"),      # 12: Display animation speed
        ("light_angle_h", "f"),        # 16: Horizontal light angle
        ("light_angle_v", "f"),        # 20: Vertical light angle
    ]
}

SEALIFE_MUSEUM_INFO = {
    "header_size": 16,
    "record_size": 16,
    "fields": [
        ("creature_id", "H"),          # 0: Sea creature identifier
        ("display_slot", "H"),         # 2: Museum display slot
        ("position_x", "f"),           # 4: Display X position
        ("position_y", "f"),           # 8: Display Y position
        ("position_z", "f"),           # 12: Display Z position
    ]
}

# --- Item Parameter Files ---

ITEM_PARAM = {
    "header_size": 0,
    "record_size": 30,
    "trailing_size": 22,
    "fields": [
        ("icon_index", "H"),               # 0: Icon table index (< 507, → off_878990)
        ("buy_price_base", "H"),           # 2: Multiplied by price_multiplier for buy price
        ("npc_message_category", "B"),     # 4: NPC message index (< 45, → NpcMessage.bin 5-byte entries)
        ("padding_05", "B"),               # 5: Unused padding (always 0)
        ("remake_id", "H"),                # 6: Remake/customization index (< 608, → Remake.bin 34-byte entries)
        ("interact_model_index", "H"),     # 8: 3D model/effect index (≤ 408, → dword_AE5658)
        ("item_category", "B"),            # 10: Item category (< 155, → Kind.bin 3-byte entries)
        ("item_theme", "B"),               # 11: HHA theme/series (< 170, → off_878198[3*v])
        ("variation_count", "B"),          # 12: Number of color/pattern variations (< 103)
        ("item_kind", "B"),                # 13: Item kind (< 185, → dword_877EB4[v])
        ("price_multiplier", "b"),         # 14: Buy price = base * this (signed; -1 for rotten items)
        ("outfit_type", "B"),              # 15: Outfit.bin index (< 50, hi>>4 = anim category 0-13)
        ("clothing_set_id", "B"),          # 16: Clothing outfit set (< 57; e.g. explorer=1, ninja=5)
        ("refurbish_type", "B"),           # 17: Remake category (< 86; 0=non-refurbishable, → word_A184E4)
        ("museum_set_id", "B"),            # 18: Museum/fossil set (< 31; groups fossil parts together)
        ("remake_pattern_id", "B"),        # 19: Remake pattern group (< 34; wallpaper/carpet matching)
        ("catalog_and_stationery", "B"),   # 20: hi>>4=catalog_type(< 3), lo&F=stationery_type(cat 41-42 only)
        ("style_and_fashion", "B"),        # 21: hi>>4=search_style(< 7, 4=universal), lo&F=fashion_look(< 11)
        ("clothing_type_and_look", "B"),   # 22: hi>>4=clothing_type(< 15), lo&F=clothing_look(< 10)
        ("item_source_and_size", "B"),     # 23: hi>>4=item_source(< 13), lo&F=furniture_size(< 5)
        ("search_color_and_feel", "B"),    # 24: hi>>4=search_color(< 15), lo&F=hha_feel(< 15)
        ("remake_group_and_color1", "B"),  # 25: hi>>4=remake_group(< 6), lo&F=color1_category(< 14)
        ("color2_and_feng_shui", "B"),     # 26: hi>>4=color2_category(< 14), lo&3=feng_shui_type(0-2)
        ("item_flags", "B"),               # 27: bit0=restricted, bits4-5=hha_placement_type
        ("remake_flags_a", "B"),           # 28: Refurbish property flags (sub_768E8C cases 1-2)
        ("remake_flags_b", "B"),           # 29: Refurbish property flags (sub_768E8C cases 3-8)
    ]
}

ITEM_INDOOR = {
    "header_size": 0,
    "record_size": 5,
    "trailing_size": 9,
    "fields": [
        ("carpet_layout_index", "b"),  # 0: s8 carpet/rug ground texture index (-1=none→0 via sub_76AB04→sub_5CE2D0 lookup)
        ("indoor_scale_pct", "B"),     # 1: u8 catalog display scale percentage (value*0.01: 100→1.0, 80→0.80 etc, sub_56EA04)
        ("indoor_y_offset", "b"),      # 2: s8 vertical position offset for indoor display (added to -18.0 base, sub_5741E0)
        ("wall_display_width", "b"),   # 3: s8 wall furniture spacing in units (default 16 if ≤0, sub_768CE8→sub_68319C)
        ("display_flags", "B"),        # 4: u8 bit2=wall_mountable(sub_768D60), upper_nibble=display_type(sub_76AB50)
    ]
}

ITEM_KIND = {
    "header_size": 0,
    "record_size": 3,
    "fields": [
        ("recycle_category", "b"),     # 0: Signed recycle/sale type (-1=none, 0-13=category) (sub_56D4F0)
        ("commerce_flags", "B"),       # 1: bit0=tradeable bit1=droppable bit2=secondary_shop bit3=primary_shop bit4=catalog bit5=commerce bit6=sellable bit7=refurbishable
        ("availability_flags", "B"),   # 2: bit5=action_available bit6=default_available bit7=stackable
    ]
}

ITEM_OUTFIT = {
    "header_size": 0,
    "record_size": 14,
    "trailing_size": 4,
    "fields": [
        ("anim_id_primary", "H"),      # 0-1: Primary animation ID (<630) (sub_6E567C)
        ("anim_id_secondary", "H"),    # 2-3: Secondary animation ID (<630) (sub_6E5500)
        ("outfit_name", "9s"),         # 4-12: Outfit model name string (sub_76B984, sub_176310)
        ("outfit_type_flags", "B"),    # 13: upper nibble=group(3=shirt,4=pants,5=common,6=bottom,7=top), bit2=variant_flag (sub_76AB28, sub_76E49C)
    ]
}

ITEM_SERIES = {
    "header_size": 0,
    "record_size": 32,
    "fields": [
        ("slot_00", "H"),              # 0: Series slot 0 (sort index / theme flags)
        ("slot_01", "H"),              # 2: Series slot 1
        ("slot_02", "H"),              # 4: Series slot 2
        ("slot_03", "H"),              # 6: Series slot 3
        ("slot_04", "H"),              # 8: Series slot 4
        ("slot_05", "H"),              # 10: Series slot 5
        ("slot_06", "H"),              # 12: Series slot 6
        ("slot_07", "H"),              # 14: Series slot 7
        ("slot_08", "H"),              # 16: Series slot 8
        ("slot_09", "H"),              # 18: Series slot 9
        ("slot_10", "H"),              # 20: Series slot 10
        ("slot_11", "H"),              # 22: Series slot 11
        ("slot_12", "H"),              # 24: Series slot 12
        ("slot_13", "H"),              # 26: Series slot 13
        ("slot_14", "H"),              # 28: Series slot 14
        ("slot_15", "H"),              # 30: Series slot 15
    ]
}

ITEM_NPC_MESSAGE = {
    "header_size": 0,
    "record_size": 5,
    "trailing_size": 1,
    "fields": [
        ("message_category_id", "B"),  # 0: Message category identifier
        ("personality_flags_01", "B"), # 1: Personality 0(hi nib) + 1(lo nib) per-context allow bits
        ("personality_flags_23", "B"), # 2: Personality 2(hi nib) + 3(lo nib) per-context allow bits
        ("personality_flags_45", "B"), # 3: Personality 4(hi nib) + 5(lo nib) per-context allow bits
        ("personality_flags_67", "B"), # 4: Personality 6(hi nib) + 7(lo nib) per-context allow bits
    ]
}

ITEM_SORT = {
    "header_size": 0,
    "record_size": 2,
    "fields": [
        ("item_index", "H"),           # 0: Item sort index
    ]
}

# --- Furniture Parameters ---

FG_PARAM = {
    "header_size": 16,
    "record_size": 16,
    "fields": [
        ("fg_id", "H"),                # 0: Furniture/decoration ID
        ("extra_item_id", "H"),        # 2: Associated extra item
        ("extra_item_flags", "H"),     # 4: Extra item flags
        ("interact_type", "H"),        # 6: Interaction type
        ("fruit_item_id", "H"),        # 8: Associated fruit item
        ("fruit_flags", "H"),          # 10: Fruit flags
        ("growth_stage", "B"),         # 12: Growth stage
        ("terrain_type", "b"),         # 13: Terrain placement type (-1=any, 0-4=specific)
        ("growth_days", "b"),          # 14: Growth delay in days
        ("behavior_flags", "B"),       # 15: Behavior flags
    ]
}

FG_SHAPE = {
    "header_size": 0,
    "record_size": 22,
    "trailing_size": 6,
    "fields": [
        ("collision_type", "B"),       # 0: Collision shape type
        ("grid_width", "B"),           # 1: Grid width in tiles
        ("grid_depth", "B"),           # 2: Grid depth in tiles
        ("grid_height", "B"),          # 3: Grid height in tiles
        ("blocking_flags", "B"),       # 4: Collision blocking flags
        ("shape_name", "16s"),         # 5: Shape name (null-padded, e.g. 'fg_treeA_x')
        ("layer_type", "B"),           # 21: Layer/rendering order type
    ]
}

# --- NPC Files ---

NPC_NORMAL_CONSTPACK = {
    "header_size": 0,
    "record_size": 34,
    "trailing_size": 2,
    "fields": [
        ("npc_index", "H"),                    # +0: Sequential NPC index (u16 LE, 0-based, sub_81FCB0)
        ("species_id", "B"),                   # +2: Species type (0-34, cat=0 elp=1 bea=3 dog=4; sub_1D9D5C sub_51F9CC)
        ("birthday_day", "B"),                 # +3: Birthday day (1-31; sub_18D350)
        ("style_pref_1", "B"),                 # +4: Primary clothing style preference (1-10; compared vs item fashion_look at 50% weight, sub_113A10)
        ("style_pref_2", "B"),                 # +5: Secondary clothing style preference (1-10; compared vs item fashion_look at 10% weight, sub_113A10)
        ("color_pref", "B"),                   # +6: Color preference index (0-14; compared vs item color, sub_113A10 sub_112FE2)
        ("remake_pref_type", "B"),             # +7: Remake/refurbish preference type (0,3,4,7; sub_112FEA)
        ("voice_type", "B"),                   # +8: Voice type index (0-20, 19 unique; selects audio bank in sub_6DC248)
        ("speech_type", "B"),                  # +9: Speech pattern type (0-21, 18 unique; dialogue style used by script engine, correlates with gender/personality)
        ("internal_name", "6s"),               # +10: Internal name string (e.g. 'ant00' 'bea07'; sub_3083D4)
        ("skill_id", "4s"),                    # +16: Skill/talent code (e.g. 'm05'=whistling 'f08'=tongue twisters; sub_18D350)
        ("goal_id", "4s"),                     # +20: Life goal/dream job code (e.g. 'm0A'=journalist 'f19'=aesthetician; sub_18D350)
        ("siblings_id", "4s"),                 # +24: Sibling info code (e.g. 'm14'=eldest of 5 'f0B'=eldest of 3; sub_18D350)
        ("personality_type_variant", "B"),      # +28: NIBBLE hi=personality_type(0-7: lazy/jock/cranky/smug/normal/peppy/snooty/uchi) lo=personality_variant(0-3; sub_640E2C sub_62CC14)
        ("birthday_month_hobby", "B"),          # +29: NIBBLE hi=birthday_month(1-12) lo=hobby(0-5: education/fitness/play/nature/fashion; sub_112FD4 sub_1B1078)
        ("coffee_preferences", "B"),           # +30: 4x2-bit café order (bits7-6: bean 0-3, bits5-4: milk 0-3, bits3-2: sugar 0-3, bits1-0: extra 0-3)
        ("appearance_and_slot_flags", "B"),     # +31: Bit3=appearance_variant(sub_1792D0/sub_11279E face lookup), Bit1=furniture_slot_0_lock, Bit0=furniture_slot_1_lock (sub_310530)
        ("furniture_slot_lock_flags", "B"),     # +32: Furniture slot 2-9 lock bits (bit7=slot2..bit0=slot9; sub_310530 cases 2-9)
        ("wallpaper_carpet_lock", "B"),         # +33: Bit7=wallpaper_lock(sub_112792), Bit6=carpet_lock(sub_112784)
    ]
}

NPC_NORMAL_PACKAGE = {
    "header_size": 0,
    "record_size": 88,
    "trailing_size": 24,
    "fields": [
        ("shirt_item_id", "H"),        # 0: Default shirt item ID
        ("shirt_flags", "H"),          # 2: Shirt flags
        ("song_item_id", "H"),         # 4: Favorite K.K. song ID
        ("song_flags", "H"),           # 6: Song flags
        ("wallpaper_id", "H"),         # 8: Wallpaper item ID
        ("wallpaper_flags", "H"),      # 10: Wallpaper flags
        ("carpet_id", "H"),            # 12: Carpet/floor item ID
        ("carpet_flags", "H"),         # 14: Carpet flags
        ("umbrella_id", "H"),          # 16: Umbrella item ID
        ("umbrella_flags", "H"),       # 18: Umbrella flags
        ("furniture_1_id", "H"),       # 20: House furniture 1 ID
        ("furniture_1_flags", "H"),    # 22
        ("furniture_2_id", "H"),       # 24
        ("furniture_2_flags", "H"),    # 26
        ("furniture_3_id", "H"),       # 28
        ("furniture_3_flags", "H"),    # 30
        ("furniture_4_id", "H"),       # 32
        ("furniture_4_flags", "H"),    # 34
        ("furniture_5_id", "H"),       # 36
        ("furniture_5_flags", "H"),    # 38
        ("furniture_6_id", "H"),       # 40
        ("furniture_6_flags", "H"),    # 42
        ("furniture_7_id", "H"),       # 44
        ("furniture_7_flags", "H"),    # 46
        ("furniture_8_id", "H"),       # 48
        ("furniture_8_flags", "H"),    # 50
        ("furniture_9_id", "H"),       # 52
        ("furniture_9_flags", "H"),    # 54
        ("furniture_10_id", "H"),      # 56
        ("furniture_10_flags", "H"),   # 58
        ("furniture_11_id", "H"),      # 60
        ("furniture_11_flags", "H"),   # 62
        ("furniture_12_id", "H"),      # 64
        ("furniture_12_flags", "H"),   # 66
        ("furniture_13_id", "H"),      # 68
        ("furniture_13_flags", "H"),   # 70
        ("furniture_14_id", "H"),      # 72
        ("furniture_14_flags", "H"),   # 74
        ("furniture_15_id", "H"),      # 76
        ("furniture_15_flags", "H"),   # 78
        ("furniture_16_id", "H"),      # 80
        ("furniture_16_flags", "H"),   # 82
        ("villager_id", "H"),          # 84: Villager ID (cross-ref)
        ("layout_id", "B"),            # 86: Room layout index
        ("padding", "B"),              # 87: Padding byte
    ]
}

NPC_SPECIAL_CONSTPACK = {
    "header_size": 0,
    "record_size": 12,
    "fields": [
        ("npc_index", "H"),            # 0: Special NPC index (u16 LE, sequential 0-71)
        ("character_type", "B"),       # 2: Character/appearance type (used with STR_Reply_SPNpc)
        ("role_type", "B"),            # 3: NPC role/function (1-24, checked in sub_2FA058)
        ("birthday_day", "B"),         # 4: Birthday day (1-34, 0=none, 255=no birthday)
        ("gender", "B"),               # 5: Gender (0=undefined, 1=male, 2=female)
        ("voice_type", "B"),           # 6: Voice type/pitch index
        ("internal_name", "3s"),       # 7: Internal name (e.g. 'alp', 'sza')
        ("name_terminator", "B"),      # 10: Null terminator
        ("birthday_month_flags", "B"), # 11: Upper nibble: birthday month (1-12), lower nibble: flags
    ]
}

# --- Remake Parameters ---

FTR_REMAKE = {
    "header_size": 0,
    "record_size": 34,
    "fields": [
        ("remake_id", "H"),            # 0: Remake table index
        ("body_color_base", "H"),      # 2: Body color palette base (0xFFFF=none)
        ("body_material_id", "H"),     # 4: Body material texture hash
        ("fabric_color_base", "H"),    # 6: Fabric color palette base
        ("fabric_material_id", "H"),   # 8: Fabric material texture hash
        ("extra_material_1", "H"),     # 10: Additional material reference 1
        ("extra_material_2", "H"),     # 12: Additional material reference 2
        ("extra_material_3", "H"),     # 14: Additional material reference 3
        ("extra_material_4", "H"),     # 16: Additional material reference 4
        ("extra_material_5", "H"),     # 18: Additional material reference 5
        ("extra_material_6", "H"),     # 20: Additional material reference 6
        ("extra_material_7", "H"),     # 22: Additional material reference 7
        ("customization_type", "B"),   # 24: Customization type flags
        ("part_0_colors", "B"),        # 25: Part 0 color count (hi=body, lo=fabric)
        ("part_1_colors", "B"),        # 26: Part 1 color count
        ("part_2_colors", "B"),        # 27: Part 2 color count
        ("part_3_colors", "B"),        # 28: Part 3 color count
        ("part_4_colors", "B"),        # 29: Part 4 color count
        ("part_5_colors", "B"),        # 30: Part 5 color count
        ("part_6_colors", "B"),        # 31: Part 6 color count
        ("part_7_colors", "B"),        # 32: Part 7 color count
        ("padding", "B"),             # 33: Padding (always 0)
    ]
}

# --- HumanAnim ---
# 18-byte records verified via sub_6E5718: base + index * 18
# 630 animation entries (0x276 bound) + 1 zero-padded trailing record + 2 padding bytes
# Data pointer (dword_A159D0) points to file byte 0 — no file header
# Bytes 0-13 (7 u16): build-tool metadata, not accessed by game code at runtime
# Bytes 14-17 (4 u8): runtime animation parameters, verified via IDA decompilation

HUMAN_ANIM_PARAM = {
    "header_size": 0,
    "record_size": 18,
    "trailing_size": 20,
    "fields": [
        ("build_param", "7H"),         # 0-13: Build-tool metadata (not accessed at runtime)
        ("blend_mask", "B"),           # 14: Transition blend mask (sub_1AB884: AND'd with layer count)
        ("resource_layer", "B"),       # 15: bits 0-3=layer_flags, bits 4-7=resource_group(0-13, sub_6E50F0)
        ("control_flags", "B"),        # 16: Animation control bitfield (bits 0-7 verified via 7 accessors)
        ("transition_flags", "B"),     # 17: bit 7=chest_transition (sub_1CF6D4, sub_205DE0)
    ]
}

# --- FgData room files (340-byte header + 6-byte records) ---

FGDATA_ROOM = {
    "header_size": 340,
    "record_size": 6,
    "fields": [
        ("object_type", "H"),          # 0: Object type/category
        ("position_data", "H"),        # 2: Position encoding
        ("item_id", "H"),              # 4: Item ID placed
    ]
}

# ============================================================================
# FILE ROUTING TABLE - maps relative paths to their config
# ============================================================================

BIN_CONFIGS = OrderedDict()

# Badge
BIN_CONFIGS["Badge/BadgeParameter.bin"] = BADGE_PARAMETER

# Environment
BIN_CONFIGS["Environment/EnvironmentParameter.bin"] = ENVIRONMENT_PARAMETER
BIN_CONFIGS["Environment/LampColor.bin"] = LAMP_COLOR
BIN_CONFIGS["Environment/FireworksColor.bin"] = FIREWORKS_COLOR

# Tour
BIN_CONFIGS["Tour/TourDetailTbl.bin"] = TOUR_DETAIL_TBL
BIN_CONFIGS["Tour/TourMedalTbl.bin"] = TOUR_MEDAL_TBL

# Club444
BIN_CONFIGS["Club444/SpotLightColorTbl.bin"] = SPOTLIGHT_COLOR_TBL
BIN_CONFIGS["Club444/SpotLightColorPaternTbl.bin"] = SPOTLIGHT_COLOR_PATTERN_TBL

# Insect/Fish
BIN_CONFIGS["Insect/InsectFieldParameter.bin"] = INSECT_FIELD_PARAMETER
BIN_CONFIGS["Insect/InsectFishBookParam.bin"] = INSECT_FISH_BOOK_PARAM
BIN_CONFIGS["Insect/InsectFishShowParam.bin"] = INSECT_FISH_SHOW_PARAM
BIN_CONFIGS["Insect/InsectMuseumInfo.bin"] = INSECT_MUSEUM_INFO
BIN_CONFIGS["Insect/InsectMuseumParameter.bin"] = INSECT_MUSEUM_PARAMETER
BIN_CONFIGS["Fish/SealifeMuseumInfo.bin"] = SEALIFE_MUSEUM_INFO

# Item
BIN_CONFIGS["Item/Param/Item.bin"] = ITEM_PARAM
BIN_CONFIGS["Item/Param/ItemIndoor.bin"] = ITEM_INDOOR
BIN_CONFIGS["Item/Param/Kind.bin"] = ITEM_KIND
BIN_CONFIGS["Item/Param/Outfit.bin"] = ITEM_OUTFIT
BIN_CONFIGS["Item/Param/Series.bin"] = ITEM_SERIES
BIN_CONFIGS["Item/Param/NpcMessage.bin"] = ITEM_NPC_MESSAGE

# Sort files for all locales
for lang in ["EuEng", "EuFra", "EuGer", "EuIta", "EuSpa",
             "JpJpn", "KrKor", "UsEng", "UsFra", "UsPor", "UsSpa"]:
    BIN_CONFIGS[f"Item/Param/Sort{lang}.bin"] = ITEM_SORT

# Fg
BIN_CONFIGS["Fg/Param/Fg.bin"] = FG_PARAM
BIN_CONFIGS["Fg/Param/FgShape.bin"] = FG_SHAPE

# NPC
BIN_CONFIGS["Npc/Normal/ConstPack.bin"] = NPC_NORMAL_CONSTPACK
BIN_CONFIGS["Npc/Normal/Package.bin"] = NPC_NORMAL_PACKAGE
BIN_CONFIGS["Npc/Special/ConstPack.bin"] = NPC_SPECIAL_CONSTPACK

# Furniture Remake
BIN_CONFIGS["Ftr/Remake/Param/Remake.bin"] = FTR_REMAKE

# HumanAnim
BIN_CONFIGS["HumanAnim/AnimParam.bin"] = HUMAN_ANIM_PARAM

# ============================================================================
# CATEGORY-BASED HANDLERS for files without specific field definitions
# Each handler specifies how to interpret the bytes for JSON output
# ============================================================================

# Category handler configs: determines how to parse bytes for non-BIN_CONFIGS files
# "record_size": N means group bytes into records of N bytes (stored as int arrays)
# "value_type": "u8"|"u16"|"u32"|"float" determines interpretation within records
# "row_width": for grid data, bytes per row

CATEGORY_HANDLERS = {
    # Structure placement grids: 16×16 grid of 10-byte cells = 2560 bytes
    # Each cell: 4 × u16 collision/height values + u16 flags
    "Strc/data/": {"handler": "strc_grid"},
    # Structure index files: variable-length records indexing Strc/data files
    "StrcData/": {"handler": "strc_index"},
    "StrcDataPresen/": {"handler": "strc_index"},
    "StrcDataTrial/": {"handler": "strc_index"},
    # NPC Camping Car config files (256 bytes each)
    "NpcCampingCarInfo/camp_": {"handler": "camp_npc"},
    # Camping car string/info tables (different field widths per file)
    "NpcCampingCarInfo/campingCarConpaneInfo.bin": {"handler": "string_table", "field_width": 33},
    "NpcCampingCarInfo/campingCarSeatInfo.bin": {"handler": "string_table", "field_width": 33},
    "NpcCampingCarInfo/campingCarBankonString.bin": {"handler": "string_table", "field_width": 47},
    "NpcCampingCarInfo/campingCarContainerString.bin": {"handler": "string_table", "field_width": 47},
    # Background grid data (tile-based jump tables)
    "Bg/Data/grd_jmp.bin": {"handler": "bg_grid", "grid_width": 80, "cell_size": 8},
    "Bg/Data/idr_jmp.bin": {"handler": "bg_grid", "grid_width": 80, "cell_size": 6},
    # FgData field/room placement data (furniture grid layout)
    "FgData/": {"handler": "fgdata"},
    "FgDataPresen/": {"handler": "fgdata"},
    "FgDataTrial/": {"handler": "fgdata"},
    "FgDataTour/": {"handler": "fgdata"},
    # Template data (village/island terrain templates)
    "TemplateData/island/island_type.bin": {"handler": "template_island_type"},
    "TemplateData/island/peninsula_type.bin": {"handler": "template_grid", "row_width": 32},
    "TemplateData/village/": {"handler": "template_grid", "row_width": 32},
    # MyDesign textures (32×32 4bpp = 2048 pixels + 20 byte header)
    "MyDesign/tex/": {"handler": "mydesign_tex"},
    # MyDesign palettes (RGB565 color values)
    "MyDesign/plt/palette.bin": {"handler": "mydesign_palette"},
    "MyDesign/plt/picker.bin": {"handler": "mydesign_palette"},
    # Sound/ASR data (speech recognition model data - opaque binary)
    "Sound/asr/": {"handler": "sound_asr"},
    # MiniGame parameters
    "MiniGame0/Param/param.bin": {"handler": "minigame_param"},
    "MiniGame0/Param/param_chara.bin": {"handler": "minigame_chara"},
    # Compressed DARC archive (LZ11)
    "MiniGameCmn/Layout/": {"handler": "compressed_archive"},
    # SeData sound event definitions
    "SeData/": {"handler": "sedata"},
    # Camera data
    "Other/tkk_live_cam.bin": {"handler": "tkk_cam"},
}


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_rel_path(file_path):
    """Extract relative path from romfs root."""
    rel = str(file_path).replace("\\", "/")
    if "romfs/" in rel:
        rel = rel.split("romfs/", 1)[1]
    return rel


def get_config(file_path):
    """Find the config for a given file path."""
    rel = get_rel_path(file_path)
    if rel in BIN_CONFIGS:
        return BIN_CONFIGS[rel]
    return None


def get_category_handler(file_path):
    """Find the category handler for a given file path."""
    rel = get_rel_path(file_path)
    # Try exact match first, then prefix match (longest first)
    if rel in CATEGORY_HANDLERS:
        return CATEGORY_HANDLERS[rel]
    for pattern in sorted(CATEGORY_HANDLERS.keys(), key=len, reverse=True):
        if rel.startswith(pattern):
            return CATEGORY_HANDLERS[pattern]
    return None


def calc_struct_fmt(fields):
    """Build the struct format string from field definitions."""
    return "<" + "".join(fmt for _, fmt in fields)


def calc_field_count(fmt):
    """Count how many values a single struct format produces."""
    return len(struct.unpack("<" + fmt, b'\x00' * struct.calcsize("<" + fmt)))


NIBBLE_FIELDS = {
    # NPC Normal ConstPack (verified via IDA: sub_640E2C, sub_62CC14, sub_112FD4, sub_1B1078)
    "personality_type_variant": ("personality_type", "personality_variant"),
    "birthday_month_hobby": ("birthday_month", "hobby"),
    # NPC Special ConstPack
    "birthday_month_flags": ("birthday_month", "flags"),
    # Item.bin - all verified via IDA decompilation
    "catalog_and_stationery": ("catalog_type", "stationery_type"),
    "style_and_fashion": ("search_style", "fashion_look"),
    "clothing_type_and_look": ("clothing_type", "clothing_look"),
    "item_source_and_size": ("item_source", "furniture_size"),
    "search_color_and_feel": ("search_color", "hha_feel"),
    "remake_group_and_color1": ("remake_group", "color1_category"),
    "color2_and_feng_shui": ("color2_category", "feng_shui_flags"),
}

# Bitfield definitions: field_name -> [(sub_field_name, bit_shift, bit_mask), ...]
# For fields that need non-nibble bit-level splitting
BITFIELD_FIELDS = {
    # NPC Normal ConstPack byte +30: 4x2-bit packed coffee preferences (script-accessed)
    # Verified structure: val = bean*64 + milk*16 + sugar*4 + extra (each 0-3)
    "coffee_preferences": [
        ("bean_type", 6, 0x3),           # bits 7-6: coffee bean type (0-3)
        ("milk_amount", 4, 0x3),         # bits 5-4: milk amount (0-3)
        ("sugar_amount", 2, 0x3),        # bits 3-2: sugar amount (0-3)
        ("preference_extra", 0, 0x3),    # bits 1-0: extra preference field (0-3)
    ],
    # NOTE: appearance_and_slot_flags (byte +31) intentionally NOT split here.
    # 7 bits used (0x7F range), only 3 identified: bit3=appearance_variant(sub_1792D0),
    # bit1=slot0_lock, bit0=slot1_lock(sub_310530). Remaining bits 2,4,5,6 used but
    # function refs not yet traced. Raw byte preserves all data for round-trip.
    #
    # NOTE: wallpaper_carpet_lock (byte +33) has only bits 7-6 set across all 399 NPCs:
    # bit7=wallpaper_lock(sub_112792), bit6=carpet_lock(sub_112784).
    # Kept as raw byte for consistency. Values: 0, 64, 128, 192 only.
}


def format_value(name, val, fmt):
    """Format a value for JSON output - make hex human-readable where appropriate."""
    if isinstance(val, bytes):
        # Try to decode as ASCII string
        try:
            decoded = val.decode('ascii')
            # If it's printable (ignoring null padding), return as string
            cleaned = decoded.rstrip('\x00')
            if all(c.isprintable() or c == '\x00' for c in decoded):
                return cleaned  # Returns "" for all-zero strings
        except (UnicodeDecodeError, ValueError):
            pass
        # Return as hex string
        return val.hex()

    if isinstance(val, float):
        # Preserve exact float representation for bit-perfect round-trip
        # NaN and Inf have specific bit patterns that JSON can't represent
        if math.isnan(val) or math.isinf(val):
            # Encode as hex string for exact preservation
            return "0x" + struct.pack('<f', val).hex()
        return val

    # Color fields - display as hex color (only for 32-bit RGBA values, not u8 indices)
    if isinstance(val, int) and fmt in ('I', 'i') and ('color' in name.lower() or 'rgba' in name.lower()):
        return f"#{val:08X}"

    # Nibble fields - split byte into named hi/lo components
    if isinstance(val, int) and name in NIBBLE_FIELDS and fmt == 'B':
        hi_name, lo_name = NIBBLE_FIELDS[name]
        return OrderedDict([(hi_name, (val >> 4) & 0xF), (lo_name, val & 0xF)])

    # Bitfield fields - split byte into named bit-level components
    if isinstance(val, int) and name in BITFIELD_FIELDS and fmt == 'B':
        fields = BITFIELD_FIELDS[name]
        result = OrderedDict()
        for fname, shift, mask in fields:
            result[fname] = (val >> shift) & mask
        return result

    return val


def parse_value(name, val, fmt):
    """Parse a JSON value back to binary-compatible form."""
    # Nibble fields - recombine from dict {hi_name: X, lo_name: Y} → byte
    if isinstance(val, dict) and name in NIBBLE_FIELDS:
        hi_name, lo_name = NIBBLE_FIELDS[name]
        return ((val[hi_name] & 0xF) << 4) | (val[lo_name] & 0xF)

    # Bitfield fields - recombine from dict {fname: val, ...} → byte
    if isinstance(val, dict) and name in BITFIELD_FIELDS:
        fields = BITFIELD_FIELDS[name]
        result = 0
        for fname, shift, mask in fields:
            result |= (val[fname] & mask) << shift
        return result

    if 's' in fmt:
        size = int(fmt.replace('s', ''))
        if isinstance(val, str):
            # Check if it's a hex string
            if len(val) == size * 2 and all(c in '0123456789abcdefABCDEF' for c in val):
                return bytes.fromhex(val)
            # It's an ASCII string - pad with nulls
            return val.encode('ascii').ljust(size, b'\x00')[:size]
        return val

    if isinstance(val, str) and val.startswith('#'):
        return int(val[1:], 16)

    if isinstance(val, str) and val.startswith('0x') and 'f' in fmt:
        # Hex-encoded float (NaN/Inf special value)
        return struct.unpack('<f', bytes.fromhex(val[2:]))[0]

    if isinstance(val, float) and 'f' in fmt:
        return val

    return val


# ============================================================================
# DESERIALIZE: .bin -> .json
# ============================================================================

def deserialize_structured(file_path, config, data):
    """Deserialize a structured parameter .bin file to dict."""
    header_size = config["header_size"]
    record_size = config["record_size"]
    fields = config["fields"]
    trailing_size = config.get("trailing_size", 0)

    header = data[:header_size]
    trailing_data = b""

    if config.get("flat_data"):
        # Special handling for flat data files (like TourMedalTbl)
        flat_bytes = data[header_size:]
        return {
            "_format": "structured",
            "_file": get_rel_path(file_path),
            "header_hex": header.hex() if header else "",
            "data_hex": flat_bytes.hex(),
            "data_bytes": list(flat_bytes),
        }

    if trailing_size > 0:
        records_data = data[header_size:len(data) - trailing_size]
        trailing_data = data[len(data) - trailing_size:]
    else:
        records_data = data[header_size:]

    # Check for any remainder
    actual_trailing = len(records_data) % record_size
    if actual_trailing > 0 and trailing_size == 0:
        trailing_data = records_data[len(records_data) - actual_trailing:]
        records_data = records_data[:len(records_data) - actual_trailing]

    field_fmt = calc_struct_fmt(fields)
    expected_size = struct.calcsize(field_fmt)
    assert expected_size == record_size, \
        f"Field format size {expected_size} != record_size {record_size} for {file_path}"

    records = []
    num_records = len(records_data) // record_size

    for i in range(num_records):
        chunk = records_data[i * record_size:(i + 1) * record_size]
        unpacked = struct.unpack(field_fmt, chunk)

        record = OrderedDict()
        idx = 0
        for field_name, fmt in fields:
            count = calc_field_count(fmt)
            if count == 1:
                val = unpacked[idx]
                record[field_name] = format_value(field_name, val, fmt)
                idx += 1
            else:
                vals = list(unpacked[idx:idx + count])
                formatted = [format_value(field_name, v, fmt) for v in vals]
                record[field_name] = formatted
                idx += count
        records.append(record)

    result = OrderedDict()
    result["_format"] = "structured"
    result["_file"] = get_rel_path(file_path)
    result["_record_count"] = num_records
    if header:
        result["header_hex"] = header.hex()
    result["records"] = records
    if trailing_data:
        result["trailing_hex"] = trailing_data.hex()

    return result


def deserialize_byte_array(file_path, data, handler_cfg):
    """Deserialize binary data to structured byte/value arrays."""
    rel = get_rel_path(file_path)

    # Special named handlers
    handler_name = handler_cfg.get("handler")
    if handler_name == "string_list":
        return deserialize_string_list(file_path, data)
    elif handler_name == "camp_npc":
        return deserialize_camp_npc(file_path, data)
    elif handler_name == "string_table":
        return deserialize_string_table(file_path, data, handler_cfg)
    elif handler_name == "mydesign_tex":
        return deserialize_mydesign_tex(file_path, data)
    elif handler_name == "minigame_param":
        return deserialize_minigame_param(file_path, data)
    elif handler_name == "minigame_chara":
        return deserialize_minigame_chara(file_path, data)
    elif handler_name == "tkk_cam":
        return deserialize_tkk_cam(file_path, data)
    elif handler_name == "strc_grid":
        return deserialize_strc_grid(file_path, data)
    elif handler_name == "strc_index":
        return deserialize_strc_index(file_path, data)
    elif handler_name == "bg_grid":
        return deserialize_bg_grid(file_path, data, handler_cfg)
    elif handler_name == "fgdata":
        return deserialize_fgdata(file_path, data)
    elif handler_name == "template_grid":
        return deserialize_template_grid(file_path, data, handler_cfg)
    elif handler_name == "sound_asr":
        return deserialize_sound_asr(file_path, data)
    elif handler_name == "compressed_archive":
        return deserialize_compressed_archive(file_path, data)
    elif handler_name == "sedata":
        return deserialize_sedata(file_path, data)
    elif handler_name == "mydesign_palette":
        return deserialize_mydesign_palette(file_path, data)
    elif handler_name == "template_island_type":
        return deserialize_template_island_type(file_path, data)
        return deserialize_tkk_cam(file_path, data)

    record_size = handler_cfg.get("record_size", 0)
    row_width = handler_cfg.get("row_width", 0)
    value_type = handler_cfg.get("value_type", "u8")

    result = OrderedDict()
    result["_format"] = "byte_array"
    result["_file"] = rel
    result["_size"] = len(data)

    if record_size > 0:
        # Fixed-size records
        result["_record_size"] = record_size
        result["_value_type"] = value_type
        num_records = len(data) // record_size
        remainder = len(data) % record_size
        records = []
        for i in range(num_records):
            chunk = data[i * record_size:(i + 1) * record_size]
            if value_type == "u16":
                vals = list(struct.unpack(f'<{record_size // 2}H', chunk))
            elif value_type == "u32":
                vals = list(struct.unpack(f'<{record_size // 4}I', chunk))
            elif value_type == "float":
                vals = list(struct.unpack(f'<{record_size // 4}f', chunk))
            else:
                vals = list(chunk)
            records.append(vals)
        result["records"] = records
        if remainder > 0:
            result["trailing"] = list(data[num_records * record_size:])
    elif row_width > 0:
        # Row-based grid data
        result["_row_width"] = row_width
        result["_value_type"] = value_type
        rows = []
        for i in range(0, len(data), row_width):
            chunk = data[i:i + row_width]
            if value_type == "u16":
                vals = list(struct.unpack(f'<{len(chunk) // 2}H', chunk))
            elif value_type == "u32":
                vals = list(struct.unpack(f'<{len(chunk) // 4}I', chunk))
            elif value_type == "float":
                # Handle NaN/Inf for float arrays
                count = len(chunk) // 4
                vals = []
                for j in range(count):
                    v = struct.unpack('<f', chunk[j*4:(j+1)*4])[0]
                    if math.isnan(v) or math.isinf(v):
                        vals.append("0x" + chunk[j*4:(j+1)*4].hex())
                    else:
                        vals.append(v)
                if len(chunk) % 4:
                    vals.extend(list(chunk[count*4:]))
            else:
                vals = list(chunk)
            rows.append(vals)
        result["rows"] = rows
    else:
        # Default: flat byte array in rows of 16
        result["_row_width"] = 16
        result["_value_type"] = "u8"
        rows = []
        for i in range(0, len(data), 16):
            rows.append(list(data[i:i + 16]))
        result["rows"] = rows

    return result


# --- New structured category handlers ---

def deserialize_strc_grid(file_path, data):
    """Deserialize Strc/data/*.bin files: 16×16 grid of 10-byte placement cells."""
    rel = get_rel_path(file_path)
    assert len(data) == 2560, f"Strc grid file expected 2560 bytes, got {len(data)}"

    result = OrderedDict()
    result["_format"] = "strc_grid"
    result["_file"] = rel
    result["_grid_size"] = "16x16"
    result["_cell_size"] = 10

    grid = []
    for row in range(16):
        grid_row = []
        for col in range(16):
            offset = (row * 16 + col) * 10
            cell = data[offset:offset + 10]
            v0, v1, v2, v3, flags = struct.unpack_from('<HHHHH', cell, 0)
            grid_row.append(OrderedDict([
                ("height_nw", v0),
                ("height_ne", v1),
                ("height_sw", v2),
                ("height_se", v3),
                ("flags", flags),
            ]))
        grid.append(grid_row)
    result["grid"] = grid
    return result


def serialize_strc_grid(obj):
    """Serialize strc_grid JSON back to binary."""
    data = bytearray()
    for row in obj["grid"]:
        for cell in row:
            data.extend(struct.pack('<HHHHH',
                cell["height_nw"], cell["height_ne"],
                cell["height_sw"], cell["height_se"],
                cell["flags"]))
    return bytes(data)


def deserialize_strc_index(file_path, data):
    """Deserialize StrcData/strc.bin: structure placement index table.
    Format: u16 entry_count, entry_count × u8 record_counts, then packed u32 placement records.
    Each u32 record: u16_LE strc_data_index + u8 grid_y + u8 grid_x."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "strc_index"
    result["_file"] = rel
    result["_size"] = len(data)

    entry_count = struct.unpack_from('<H', data, 0)[0]
    result["_entry_count"] = entry_count

    data_offset = 2 + entry_count
    record_idx = 0
    entries = []
    for i in range(entry_count):
        rec_count = data[2 + i]
        if rec_count == 0:
            continue
        placements = []
        for j in range(rec_count):
            off = data_offset + (record_idx + j) * 4
            val = struct.unpack_from('<I', data, off)[0]
            strc_idx = val & 0xFFFF
            grid_y = (val >> 16) & 0xFF
            grid_x = (val >> 24) & 0xFF
            placements.append(OrderedDict([
                ("strc_data_index", strc_idx),
                ("grid_y", grid_y),
                ("grid_x", grid_x),
            ]))
        entries.append(OrderedDict([
            ("index", i),
            ("placements", placements),
        ]))
        record_idx += rec_count

    result["entries"] = entries
    return result


def serialize_strc_index(obj):
    """Serialize strc_index JSON back to binary."""
    entry_count = obj["_entry_count"]
    counts = [0] * entry_count
    all_records = []

    for entry in obj["entries"]:
        idx = entry["index"]
        placements = entry["placements"]
        counts[idx] = len(placements)
        for p in placements:
            val = (p["strc_data_index"] & 0xFFFF) | ((p["grid_y"] & 0xFF) << 16) | ((p["grid_x"] & 0xFF) << 24)
            all_records.append(val)

    out = bytearray()
    out.extend(struct.pack('<H', entry_count))
    out.extend(bytes(counts))
    for val in all_records:
        out.extend(struct.pack('<I', val))
    return bytes(out)


def deserialize_bg_grid(file_path, data, handler_cfg):
    """Deserialize Bg/Data grid files (tile jump tables)."""
    rel = get_rel_path(file_path)
    grid_width = handler_cfg.get("grid_width", 80)
    cell_size = handler_cfg.get("cell_size", 8)
    row_bytes = grid_width * cell_size

    result = OrderedDict()
    result["_format"] = "bg_grid"
    result["_file"] = rel
    result["_size"] = len(data)
    result["_grid_width"] = grid_width
    result["_cell_size"] = cell_size

    rows = []
    for offset in range(0, len(data), row_bytes):
        row = []
        chunk = data[offset:offset + row_bytes]
        for c in range(0, len(chunk), cell_size):
            cell = list(chunk[c:c + cell_size])
            row.append(cell)
        rows.append(row)
    result["rows"] = rows
    return result


def serialize_bg_grid(obj):
    """Serialize bg_grid JSON back to binary."""
    data = bytearray()
    for row in obj["rows"]:
        for cell in row:
            data.extend(bytes(cell))
    return bytes(data)


def deserialize_fgdata(file_path, data):
    """Deserialize FgData room/field layout files.
    Variable-length format with u8 dimension headers and tile data."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "fgdata"
    result["_file"] = rel
    result["_size"] = len(data)
    result["raw_hex"] = data.hex()
    return result


def serialize_fgdata(obj):
    """Serialize fgdata JSON back to binary."""
    return bytes.fromhex(obj["raw_hex"])


def deserialize_template_grid(file_path, data, handler_cfg):
    """Deserialize TemplateData terrain template files.
    Row-based u16 terrain type grids."""
    rel = get_rel_path(file_path)
    row_width = handler_cfg.get("row_width", 32)

    result = OrderedDict()
    result["_format"] = "template_grid"
    result["_file"] = rel
    result["_size"] = len(data)
    result["_row_width"] = row_width

    rows = []
    for offset in range(0, len(data), row_width):
        chunk = data[offset:offset + row_width]
        vals = list(struct.unpack(f'<{len(chunk) // 2}H', chunk))
        rows.append(vals)
    result["rows"] = rows
    return result


def serialize_template_grid(obj):
    """Serialize template_grid JSON back to binary."""
    data = bytearray()
    for row in obj["rows"]:
        data.extend(struct.pack(f'<{len(row)}H', *row))
    return bytes(data)


def deserialize_sound_asr(file_path, data):
    """Deserialize Sound/asr speech recognition data.
    Opaque binary format (DTB/HMM/MDC models) - stored as hex with metadata."""
    rel = get_rel_path(file_path)
    basename = os.path.basename(file_path)

    result = OrderedDict()
    result["_format"] = "sound_asr"
    result["_file"] = rel
    result["_size"] = len(data)

    # Extract locale from path
    parts = rel.split('/')
    if len(parts) >= 3:
        result["_locale"] = parts[2]

    # Identify ASR data type from filename
    if basename.startswith("dtb"):
        result["_asr_type"] = "decision_tree"
    elif basename.startswith("hmm"):
        result["_asr_type"] = "hidden_markov_model"
    elif basename.startswith("mdc"):
        result["_asr_type"] = "model_data"
    elif basename.startswith("res"):
        result["_asr_type"] = "resource"
    elif basename.startswith("stt"):
        result["_asr_type"] = "speech_to_text"
    elif basename.startswith("gra"):
        result["_asr_type"] = "grammar"
    else:
        result["_asr_type"] = "unknown"

    # Parse header (first 32 bytes as u32s for metadata)
    if len(data) >= 16:
        header_u32s = list(struct.unpack_from(f'<{min(8, len(data) // 4)}I', data, 0))
        result["header_u32"] = [f"0x{v:08X}" for v in header_u32s]

    result["raw_hex"] = data.hex()
    return result


def serialize_sound_asr(obj):
    """Serialize sound_asr JSON back to binary."""
    return bytes.fromhex(obj["raw_hex"])


def deserialize_compressed_archive(file_path, data):
    """Deserialize compressed archive files (LZ11 DARC)."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "compressed_archive"
    result["_file"] = rel
    result["_size"] = len(data)

    # Check for LZ11 magic (0x11)
    if len(data) > 4 and data[0] == 0x11:
        decomp_size = struct.unpack_from('<I', data, 0)[0] >> 8
        result["_compression"] = "LZ11"
        result["_decompressed_size"] = decomp_size
    elif len(data) > 4 and data[0] == 0x10:
        decomp_size = struct.unpack_from('<I', data, 0)[0] >> 8
        result["_compression"] = "LZ10"
        result["_decompressed_size"] = decomp_size

    result["raw_hex"] = data.hex()
    return result


def serialize_compressed_archive(obj):
    """Serialize compressed_archive JSON back to binary."""
    return bytes.fromhex(obj["raw_hex"])


def deserialize_sedata(file_path, data):
    """Deserialize SeData sound event definition files.
    Same index format as StrcData: u16 entry_count, entry_count × u8 record_counts,
    then packed 8-byte records (two u32 position/size values per sound emitter)."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "sedata"
    result["_file"] = rel
    result["_size"] = len(data)

    entry_count = struct.unpack_from('<H', data, 0)[0]
    result["_entry_count"] = entry_count

    data_offset = 2 + entry_count
    record_idx = 0
    entries = []
    for i in range(entry_count):
        rec_count = data[2 + i]
        if rec_count == 0:
            continue
        emitters = []
        for j in range(rec_count):
            off = data_offset + (record_idx + j) * 8
            val_a, val_b = struct.unpack_from('<II', data, off)
            emitters.append(OrderedDict([
                ("position_a", f"0x{val_a:08X}"),
                ("position_b", f"0x{val_b:08X}"),
            ]))
        entries.append(OrderedDict([
            ("index", i),
            ("emitters", emitters),
        ]))
        record_idx += rec_count

    result["entries"] = entries
    return result


def serialize_sedata(obj):
    """Serialize sedata JSON back to binary."""
    entry_count = obj["_entry_count"]
    counts = [0] * entry_count
    all_records = []

    for entry in obj["entries"]:
        idx = entry["index"]
        emitters = entry["emitters"]
        counts[idx] = len(emitters)
        for e in emitters:
            val_a = int(e["position_a"], 16)
            val_b = int(e["position_b"], 16)
            all_records.append((val_a, val_b))

    out = bytearray()
    out.extend(struct.pack('<H', entry_count))
    out.extend(bytes(counts))
    for val_a, val_b in all_records:
        out.extend(struct.pack('<II', val_a, val_b))
    return bytes(out)


def deserialize_mydesign_palette(file_path, data):
    """Deserialize MyDesign palette files (RGB565 color table)."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "mydesign_palette"
    result["_file"] = rel
    result["_size"] = len(data)
    result["_color_count"] = len(data) // 2

    colors = []
    for i in range(0, len(data), 2):
        rgb565 = struct.unpack_from('<H', data, i)[0]
        r = (rgb565 >> 11) & 0x1F
        g = (rgb565 >> 5) & 0x3F
        b = rgb565 & 0x1F
        colors.append(OrderedDict([
            ("raw", rgb565),
            ("r5", r),
            ("g6", g),
            ("b5", b),
        ]))
    result["colors"] = colors
    return result


def serialize_mydesign_palette(obj):
    """Serialize mydesign_palette JSON back to binary."""
    data = bytearray()
    for color in obj["colors"]:
        data.extend(struct.pack('<H', color["raw"]))
    return bytes(data)


def deserialize_template_island_type(file_path, data):
    """Deserialize TemplateData/island/island_type.bin (u16 terrain type array)."""
    rel = get_rel_path(file_path)
    result = OrderedDict()
    result["_format"] = "template_island_type"
    result["_file"] = rel
    result["_size"] = len(data)
    result["_count"] = len(data) // 2
    values = list(struct.unpack(f'<{len(data) // 2}H', data))
    result["terrain_types"] = values
    return result


def serialize_template_island_type(obj):
    """Serialize template_island_type JSON back to binary."""
    vals = obj["terrain_types"]
    return struct.pack(f'<{len(vals)}H', *vals)


def serialize_byte_array(obj):
    """Serialize a byte array JSON back to binary."""
    fmt = obj.get("_format")
    value_type = obj.get("_value_type", "u8")

    data = bytearray()

    if "records" in obj:
        record_size = obj.get("_record_size", 0)
        for rec in obj["records"]:
            if value_type == "u16":
                data.extend(struct.pack(f'<{len(rec)}H', *rec))
            elif value_type == "u32":
                data.extend(struct.pack(f'<{len(rec)}I', *rec))
            elif value_type == "float":
                for v in rec:
                    if isinstance(v, str) and v.startswith("0x"):
                        data.extend(bytes.fromhex(v[2:]))
                    else:
                        data.extend(struct.pack('<f', v))
            else:
                data.extend(bytes(rec))
        if "trailing" in obj:
            data.extend(bytes(obj["trailing"]))
    elif "rows" in obj:
        for row in obj["rows"]:
            if value_type == "u16":
                data.extend(struct.pack(f'<{len(row)}H', *row))
            elif value_type == "u32":
                data.extend(struct.pack(f'<{len(row)}I', *row))
            elif value_type == "float":
                for v in row:
                    if isinstance(v, str) and v.startswith("0x"):
                        data.extend(bytes.fromhex(v[2:]))
                    else:
                        data.extend(struct.pack('<f', v))
            else:
                data.extend(bytes(row))

    return bytes(data)


# --- Special category handlers ---

def deserialize_string_list(file_path, data):
    """Deserialize a null-separated string list (StrcData)."""
    strings = []
    current = bytearray()
    for b in data:
        if b == 0:
            if current:
                try:
                    strings.append(current.decode('ascii'))
                except UnicodeDecodeError:
                    strings.append(current.hex())
                current = bytearray()
        else:
            current.append(b)
    if current:
        try:
            strings.append(current.decode('ascii'))
        except UnicodeDecodeError:
            strings.append(current.hex())

    # Calculate padding (trailing nulls)
    last_non_null = len(data) - 1
    while last_non_null >= 0 and data[last_non_null] == 0:
        last_non_null -= 1
    # Find how many nulls follow the last string (beyond the terminating null)
    content_end = last_non_null + 2  # +1 for the char, +1 for its null terminator
    trailing_nulls = len(data) - content_end if content_end < len(data) else 0

    return OrderedDict([
        ("_format", "string_list"),
        ("_file", get_rel_path(file_path)),
        ("_size", len(data)),
        ("strings", strings),
        ("_trailing_nulls", trailing_nulls),
    ])


def serialize_string_list(obj):
    """Serialize a string list back to binary."""
    data = bytearray()
    for s in obj["strings"]:
        if all(c in '0123456789abcdefABCDEF' for c in s) and len(s) % 2 == 0:
            # Might be hex-encoded binary
            try:
                data.extend(bytes.fromhex(s))
            except ValueError:
                data.extend(s.encode('ascii'))
        else:
            data.extend(s.encode('ascii'))
        data.append(0)  # null terminator
    # Add trailing nulls
    trailing = obj.get("_trailing_nulls", 0)
    data.extend(b'\x00' * trailing)
    return bytes(data)


def deserialize_camp_npc(file_path, data):
    """Deserialize NPC camping car config (256 bytes)."""
    # Section layout:
    # 0x00-0x87: Item/furniture data as u16 values (68 u16 values)
    # 0x88-0xAF: Configuration flags (40 bytes)
    # 0xB0-0xFF: Layout data + embedded name (80 bytes, name at offset 0x2E)

    items = []
    for i in range(0, 0x88, 2):
        val = struct.unpack('<H', data[i:i+2])[0]
        items.append(val)

    flags = list(data[0x88:0xB0])
    layout = list(data[0xB0:])

    # Extract name for readability (embedded at layout offset 0x2E = file offset 0xDE)
    name_area = data[0xDE:0xE8]
    try:
        name = name_area.split(b'\x00')[0].decode('ascii')
    except (UnicodeDecodeError, ValueError):
        name = ""

    return OrderedDict([
        ("_format", "camp_npc"),
        ("_file", get_rel_path(file_path)),
        ("_name_hint", name),
        ("items", items),
        ("flags", flags),
        ("layout", layout),
    ])


def serialize_camp_npc(obj):
    """Serialize camp NPC config back to binary."""
    data = bytearray()

    # Items (u16 values)
    for val in obj["items"]:
        data.extend(struct.pack('<H', val))

    # Flags
    data.extend(bytes(obj["flags"]))

    # Layout (includes embedded name)
    data.extend(bytes(obj["layout"]))

    return bytes(data)


def deserialize_string_table(file_path, data, handler_cfg):
    """Deserialize a fixed-width string table."""
    field_width = handler_cfg.get("field_width", 33)
    entries = []
    for i in range(0, len(data), field_width):
        chunk = data[i:i + field_width]
        if len(chunk) < field_width:
            # Trailing partial entry
            break
        try:
            text = chunk.split(b'\x00')[0].decode('utf-8')
        except UnicodeDecodeError:
            text = chunk.hex()
        entries.append(text)

    remainder = data[len(entries) * field_width:]

    return OrderedDict([
        ("_format", "string_table"),
        ("_file", get_rel_path(file_path)),
        ("_field_width", field_width),
        ("entries", entries),
        ("_trailing", list(remainder) if remainder else []),
    ])


def serialize_string_table(obj):
    """Serialize a string table back to binary."""
    field_width = obj["_field_width"]
    data = bytearray()
    for entry in obj["entries"]:
        if isinstance(entry, str):
            encoded = entry.encode('utf-8')
        else:
            encoded = bytes.fromhex(entry)
        padded = encoded.ljust(field_width, b'\x00')[:field_width]
        data.extend(padded)
    if obj.get("_trailing"):
        data.extend(bytes(obj["_trailing"]))
    return bytes(data)


def deserialize_mydesign_tex(file_path, data):
    """Deserialize MyDesign texture (2068 bytes: 20-byte header + 2048 pixels)."""
    # 3DS textures: 32×32 pixels at 4bpp = 2048 bytes (each byte = 2 pixels)
    # Plus a 20-byte header with texture metadata
    header = list(data[:20])
    # Store pixel data as array of bytes (each byte = 2 4bpp pixels)
    pixels = list(data[20:])

    return OrderedDict([
        ("_format", "mydesign_tex"),
        ("_file", get_rel_path(file_path)),
        ("header", header),
        ("pixel_data", pixels),
    ])


def serialize_mydesign_tex(obj):
    """Serialize MyDesign texture back to binary."""
    data = bytearray()
    data.extend(bytes(obj["header"]))
    data.extend(bytes(obj["pixel_data"]))
    return bytes(data)


def deserialize_minigame_param(file_path, data):
    """Deserialize MiniGame0 param.bin (MapParam header)."""
    # Header: "MapParam\0\0" + parameters
    header_str = data[:10].split(b'\x00')[0].decode('ascii')
    header_params = list(data[10:16])
    # Remaining data as rows of u8
    body = data[16:]
    rows = []
    ROW_WIDTH = 64
    for i in range(0, len(body), ROW_WIDTH):
        rows.append(list(body[i:i + ROW_WIDTH]))

    return OrderedDict([
        ("_format", "minigame_param"),
        ("_file", get_rel_path(file_path)),
        ("magic", header_str),
        ("header_params", header_params),
        ("_row_width", ROW_WIDTH),
        ("rows", rows),
    ])


def serialize_minigame_param(obj):
    """Serialize MiniGame0 param back to binary."""
    data = bytearray()
    magic = obj["magic"].encode('ascii')
    data.extend(magic)
    data.extend(b'\x00' * (10 - len(magic)))
    data.extend(bytes(obj["header_params"]))
    for row in obj["rows"]:
        data.extend(bytes(row))
    return bytes(data)


def deserialize_minigame_chara(file_path, data):
    """Deserialize MiniGame0 param_chara.bin (EscStatusParamDataBase header)."""
    # Find end of header string
    null_idx = data.index(b'\x00')
    header_str = data[:null_idx].decode('ascii')
    # Align to next reasonable boundary
    header_end = null_idx + 1
    # Pad to alignment
    while header_end < len(data) and header_end < 32 and data[header_end] == 0:
        header_end += 1
    header_padding = list(data[null_idx + 1:24])
    body = data[24:]
    rows = []
    ROW_WIDTH = 32
    for i in range(0, len(body), ROW_WIDTH):
        rows.append(list(body[i:i + ROW_WIDTH]))

    return OrderedDict([
        ("_format", "minigame_chara"),
        ("_file", get_rel_path(file_path)),
        ("magic", header_str),
        ("header_padding", header_padding),
        ("_row_width", ROW_WIDTH),
        ("rows", rows),
    ])


def serialize_minigame_chara(obj):
    """Serialize MiniGame0 param_chara back to binary."""
    data = bytearray()
    magic = obj["magic"].encode('ascii')
    data.extend(magic)
    data.append(0)  # null terminator
    data.extend(bytes(obj["header_padding"]))
    for row in obj["rows"]:
        data.extend(bytes(row))
    return bytes(data)


def deserialize_tkk_cam(file_path, data):
    """Deserialize tkk_live_cam.bin as camera float data."""
    # 624 bytes = 13 camera entries × 48 bytes each
    # Each entry: 12 floats (position, target, params)
    entries = []
    ENTRY_SIZE = 48
    for i in range(0, len(data), ENTRY_SIZE):
        chunk = data[i:i + ENTRY_SIZE]
        if len(chunk) < ENTRY_SIZE:
            break
        floats = []
        for j in range(12):
            v = struct.unpack('<f', chunk[j*4:(j+1)*4])[0]
            if math.isnan(v) or math.isinf(v):
                floats.append("0x" + chunk[j*4:(j+1)*4].hex())
            else:
                floats.append(v)
        entries.append(floats)

    return OrderedDict([
        ("_format", "tkk_cam"),
        ("_file", get_rel_path(file_path)),
        ("_entry_size", ENTRY_SIZE),
        ("_floats_per_entry", 12),
        ("entries", entries),
    ])


def serialize_tkk_cam(obj):
    """Serialize tkk_live_cam back to binary."""
    data = bytearray()
    for entry in obj["entries"]:
        for v in entry:
            if isinstance(v, str) and v.startswith("0x"):
                data.extend(bytes.fromhex(v[2:]))
            else:
                data.extend(struct.pack('<f', v))
    return bytes(data)


def deserialize(file_path, output_path):
    """Deserialize a .bin file to JSON."""
    file_path = Path(file_path)
    with open(file_path, "rb") as f:
        data = f.read()

    config = get_config(file_path)
    handler_cfg = get_category_handler(file_path)

    if config:
        result = deserialize_structured(file_path, config, data)
    elif handler_cfg:
        result = deserialize_byte_array(file_path, data, handler_cfg)
    else:
        # Unknown file - use generic byte array with 16-byte rows
        result = deserialize_byte_array(file_path, data, {"value_type": "u8", "row_width": 16})

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(result, f, indent=2)

    print(f"Deserialized: {get_rel_path(file_path)} -> {output_path}")


# ============================================================================
# SERIALIZE: .json -> .bin
# ============================================================================

def serialize_structured(obj, config):
    """Serialize a structured JSON back to binary."""
    header_size = config["header_size"]
    record_size = config["record_size"]
    fields = config["fields"]

    out = bytearray()

    # Write header
    if "header_hex" in obj and obj["header_hex"]:
        header = bytes.fromhex(obj["header_hex"])
        out.extend(header)

    if config.get("flat_data"):
        # Flat data files
        if "data_hex" in obj:
            out.extend(bytes.fromhex(obj["data_hex"]))
        return bytes(out)

    # Write records
    field_fmt = calc_struct_fmt(fields)
    for record in obj["records"]:
        vals = []
        for field_name, fmt in fields:
            val = record[field_name]
            count = calc_field_count(fmt)

            if count == 1:
                vals.append(parse_value(field_name, val, fmt))
            else:
                if isinstance(val, list):
                    for v in val:
                        vals.append(parse_value(field_name, v, fmt))
                else:
                    vals.append(parse_value(field_name, val, fmt))

        out.extend(struct.pack(field_fmt, *vals))

    # Write trailing data
    if "trailing_hex" in obj and obj["trailing_hex"]:
        out.extend(bytes.fromhex(obj["trailing_hex"]))

    return bytes(out)


def serialize_raw(obj):
    """Serialize a raw hex JSON back to binary."""
    hex_lines = obj["hex_data"]
    data = bytearray()
    for line in hex_lines:
        data.extend(bytes.fromhex(line))
    return bytes(data)


def serialize(json_path, output_path):
    """Serialize a JSON file back to .bin."""
    with open(json_path, "r") as f:
        obj = json.load(f)

    fmt = obj.get("_format", "byte_array")
    rel_file = obj.get("_file", "")

    if fmt == "structured":
        config = None
        if rel_file in BIN_CONFIGS:
            config = BIN_CONFIGS[rel_file]
        if not config:
            for cfg_path, cfg in BIN_CONFIGS.items():
                if os.path.basename(cfg_path) == os.path.basename(rel_file):
                    config = cfg
                    break
        if not config:
            print(f"ERROR: No config found for {rel_file}")
            return
        data = serialize_structured(obj, config)
    elif fmt == "string_list":
        data = serialize_string_list(obj)
    elif fmt == "camp_npc":
        data = serialize_camp_npc(obj)
    elif fmt == "string_table":
        data = serialize_string_table(obj)
    elif fmt == "mydesign_tex":
        data = serialize_mydesign_tex(obj)
    elif fmt == "minigame_param":
        data = serialize_minigame_param(obj)
    elif fmt == "minigame_chara":
        data = serialize_minigame_chara(obj)
    elif fmt == "tkk_cam":
        data = serialize_tkk_cam(obj)
    elif fmt == "strc_grid":
        data = serialize_strc_grid(obj)
    elif fmt == "strc_index":
        data = serialize_strc_index(obj)
    elif fmt == "bg_grid":
        data = serialize_bg_grid(obj)
    elif fmt == "fgdata":
        data = serialize_fgdata(obj)
    elif fmt == "template_grid":
        data = serialize_template_grid(obj)
    elif fmt == "sound_asr":
        data = serialize_sound_asr(obj)
    elif fmt == "compressed_archive":
        data = serialize_compressed_archive(obj)
    elif fmt == "sedata":
        data = serialize_sedata(obj)
    elif fmt == "mydesign_palette":
        data = serialize_mydesign_palette(obj)
    elif fmt == "template_island_type":
        data = serialize_template_island_type(obj)
    else:
        data = serialize_byte_array(obj)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "wb") as f:
        f.write(data)

    print(f"Serialized: {json_path} -> {output_path}")


# ============================================================================
# VERIFY: Round-trip test
# ============================================================================

def verify_file(file_path):
    """Verify round-trip for a single .bin file."""
    import tempfile
    file_path = Path(file_path)

    json_tmp = tempfile.mktemp(suffix=".json")
    bin_tmp = tempfile.mktemp(suffix=".bin")

    try:
        with open(file_path, "rb") as f:
            original = f.read()

        config = get_config(file_path)
        handler_cfg = get_category_handler(file_path)

        if config:
            result = deserialize_structured(file_path, config, original)
        elif handler_cfg:
            result = deserialize_byte_array(file_path, original, handler_cfg)
        else:
            result = deserialize_byte_array(file_path, original, {"value_type": "u8", "row_width": 16})

        with open(json_tmp, "w") as f:
            json.dump(result, f, indent=2)

        # Re-serialize
        with open(json_tmp, "r") as f:
            obj = json.load(f)

        fmt = obj.get("_format", "byte_array")
        if fmt == "structured":
            rel_file = obj.get("_file", "")
            cfg = BIN_CONFIGS.get(rel_file)
            if not cfg:
                for cfg_path, c in BIN_CONFIGS.items():
                    if os.path.basename(cfg_path) == os.path.basename(rel_file):
                        cfg = c
                        break
            if cfg:
                rebuilt = serialize_structured(obj, cfg)
            else:
                rebuilt = serialize_byte_array(obj)
        elif fmt == "string_list":
            rebuilt = serialize_string_list(obj)
        elif fmt == "camp_npc":
            rebuilt = serialize_camp_npc(obj)
        elif fmt == "string_table":
            rebuilt = serialize_string_table(obj)
        elif fmt == "mydesign_tex":
            rebuilt = serialize_mydesign_tex(obj)
        elif fmt == "minigame_param":
            rebuilt = serialize_minigame_param(obj)
        elif fmt == "minigame_chara":
            rebuilt = serialize_minigame_chara(obj)
        elif fmt == "tkk_cam":
            rebuilt = serialize_tkk_cam(obj)
        elif fmt == "strc_grid":
            rebuilt = serialize_strc_grid(obj)
        elif fmt == "strc_index":
            rebuilt = serialize_strc_index(obj)
        elif fmt == "bg_grid":
            rebuilt = serialize_bg_grid(obj)
        elif fmt == "fgdata":
            rebuilt = serialize_fgdata(obj)
        elif fmt == "template_grid":
            rebuilt = serialize_template_grid(obj)
        elif fmt == "sound_asr":
            rebuilt = serialize_sound_asr(obj)
        elif fmt == "compressed_archive":
            rebuilt = serialize_compressed_archive(obj)
        elif fmt == "sedata":
            rebuilt = serialize_sedata(obj)
        elif fmt == "mydesign_palette":
            rebuilt = serialize_mydesign_palette(obj)
        elif fmt == "template_island_type":
            rebuilt = serialize_template_island_type(obj)
        else:
            rebuilt = serialize_byte_array(obj)

        # Compare
        if original == rebuilt:
            return True, get_rel_path(file_path)
        else:
            diff_pos = -1
            for i in range(min(len(original), len(rebuilt))):
                if original[i] != rebuilt[i]:
                    diff_pos = i
                    break
            msg = f"FAIL: {get_rel_path(file_path)} " \
                  f"(orig={len(original)} vs rebuilt={len(rebuilt)}"
            if diff_pos >= 0:
                msg += f", first diff at 0x{diff_pos:X}: " \
                       f"0x{original[diff_pos]:02X} vs 0x{rebuilt[diff_pos]:02X}"
            msg += ")"
            return False, msg

    except Exception as e:
        return False, f"ERROR: {get_rel_path(file_path)}: {e}"
    finally:
        for tmp in [json_tmp, bin_tmp]:
            if os.path.exists(tmp):
                os.unlink(tmp)


def verify(target_path):
    """Verify round-trip for a file or directory of .bin files."""
    target = Path(target_path)
    files = []

    if target.is_file():
        files = [target]
    else:
        # Find all .bin files
        for f in sorted(target.rglob("*.bin")):
            files.append(f)

    passed = 0
    failed = 0
    errors = []

    for fp in files:
        ok, msg = verify_file(fp)
        if ok:
            passed += 1
        else:
            failed += 1
            errors.append(msg)

    print(f"\n{'='*60}")
    print(f"Verification Results: {passed} passed, {failed} failed out of {len(files)}")
    if errors:
        print(f"\nFailures:")
        for err in errors:
            print(f"  {err}")
    print(f"{'='*60}")


# ============================================================================
# BATCH OPERATIONS
# ============================================================================

def dump_all(romfs_dir, output_dir):
    """Deserialize all .bin files from romfs to JSON."""
    romfs = Path(romfs_dir)
    out = Path(output_dir)

    for bin_file in sorted(romfs.rglob("*.bin")):
        rel = get_rel_path(bin_file)
        json_path = out / rel.replace(".bin", ".json")
        try:
            deserialize(bin_file, json_path)
        except Exception as e:
            print(f"ERROR deserializing {rel}: {e}")


def rebuild_all(json_dir, output_dir):
    """Serialize all JSON files back to .bin."""
    jdir = Path(json_dir)
    out = Path(output_dir)

    for json_file in sorted(jdir.rglob("*.json")):
        try:
            with open(json_file, "r") as f:
                obj = json.load(f)
            rel_file = obj.get("_file", "")
            if rel_file:
                bin_path = out / rel_file
            else:
                rel = str(json_file.relative_to(jdir))
                bin_path = out / rel.replace(".json", ".bin")

            fmt = obj.get("_format", "byte_array")
            if fmt == "structured":
                config = BIN_CONFIGS.get(rel_file)
                if config:
                    data = serialize_structured(obj, config)
                else:
                    data = serialize_byte_array(obj)
            elif fmt == "string_list":
                data = serialize_string_list(obj)
            elif fmt == "camp_npc":
                data = serialize_camp_npc(obj)
            elif fmt == "string_table":
                data = serialize_string_table(obj)
            elif fmt == "mydesign_tex":
                data = serialize_mydesign_tex(obj)
            elif fmt == "minigame_param":
                data = serialize_minigame_param(obj)
            elif fmt == "minigame_chara":
                data = serialize_minigame_chara(obj)
            elif fmt == "tkk_cam":
                data = serialize_tkk_cam(obj)
            elif fmt == "strc_grid":
                data = serialize_strc_grid(obj)
            elif fmt == "strc_index":
                data = serialize_strc_index(obj)
            elif fmt == "bg_grid":
                data = serialize_bg_grid(obj)
            elif fmt == "fgdata":
                data = serialize_fgdata(obj)
            elif fmt == "template_grid":
                data = serialize_template_grid(obj)
            elif fmt == "sound_asr":
                data = serialize_sound_asr(obj)
            elif fmt == "compressed_archive":
                data = serialize_compressed_archive(obj)
            elif fmt == "sedata":
                data = serialize_sedata(obj)
            elif fmt == "mydesign_palette":
                data = serialize_mydesign_palette(obj)
            elif fmt == "template_island_type":
                data = serialize_template_island_type(obj)
            else:
                data = serialize_byte_array(obj)

            bin_path.parent.mkdir(parents=True, exist_ok=True)
            with open(bin_path, "wb") as f:
                f.write(data)
            print(f"Rebuilt: {rel_file}")
        except Exception as e:
            print(f"ERROR rebuilding {json_file}: {e}")


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "deserialize":
        if len(sys.argv) != 4:
            print("Usage: python3 garden_bin.py deserialize <bin_path> <output.json>")
            sys.exit(1)
        deserialize(sys.argv[2], sys.argv[3])

    elif cmd == "serialize":
        if len(sys.argv) != 4:
            print("Usage: python3 garden_bin.py serialize <json_path> <output.bin>")
            sys.exit(1)
        serialize(sys.argv[2], sys.argv[3])

    elif cmd == "verify":
        verify(sys.argv[2])

    elif cmd == "dump_all":
        if len(sys.argv) != 4:
            print("Usage: python3 garden_bin.py dump_all <romfs_dir> <output_dir>")
            sys.exit(1)
        dump_all(sys.argv[2], sys.argv[3])

    elif cmd == "rebuild_all":
        if len(sys.argv) != 4:
            print("Usage: python3 garden_bin.py rebuild_all <json_dir> <output_dir>")
            sys.exit(1)
        rebuild_all(sys.argv[2], sys.argv[3])

    else:
        print(f"Unknown command: {cmd}")
        print(__doc__)
        sys.exit(1)
