PROFILE = {
    "name": "SteelSeries Rival 3", "vendor_id": 0x1038, "product_id": 0x1824,
    "battery_level_command": {"command": [0x92]},
    "settings": {
        "sensitivity": {"label": "Sensitivity presets", "value_type": "multidpi_range_choice",
                        "input_range": [200, 8500, 100], "max_preset_count": 5, "default": "800, 1600, 3200"},
        "polling_rate": {"label": "Polling rate", "value_type": "choice",
                         "choices": {125: 0x04, 250: 0x03, 500: 0x02, 1000: 0x01}, "default": 1000},
        "z1_color": {"label": "Strip top LED color", "value_type": "rgbcolor", "default": "red"},
        "light_effect": {"label": "Light effect", "value_type": "choice",
                         "choices": {"steady": 1, "breath": 2, "rainbow": 3}, "default": "steady"},
        "reset_settings": {"label": "Reset", "value_type": "none"},
    },
}


# Shapes copied from upstream rivalcfg profiles, one per handler type MouseForge maps
AEROX = {
    "name": "SteelSeries Aerox 3", "vendor_id": 0x1038, "product_id": 0x1836,
    "settings": {
        "sensitivity": {"label": "Sensitivity presets", "value_type": "multidpi_range_choice_xy",
                        "input_range": [100, 8500, 100], "max_preset_count": 5, "default": "400, 800"},
        "reactive_color": {"label": "Reactive color", "value_type": "reactive_rgbcolor", "default": "off"},
        "buttons_mapping": {"label": "Buttons mapping", "value_type": "buttons", "default": "buttons(...)"},
    },
}
RIVAL110 = {
    "name": "SteelSeries Rival 110", "vendor_id": 0x1038, "product_id": 0x1729,
    "settings": {
        "sensitivity": {"label": "Sensitivity", "value_type": "range_choice",
                        "input_range": [200, 7200, 100], "default": 800},
    },
}
RIVAL700 = {
    "name": "SteelSeries Rival 700", "vendor_id": 0x1038, "product_id": 0x1700,
    "settings": {
        "logo_color": {"label": "Logo LED colors and effects", "value_type": "rgbgradientv2", "default": "#ff1800"},
    },
}
PROFILES = {(p["vendor_id"], p["product_id"]): p for p in (PROFILE, AEROX, RIVAL110, RIVAL700)}


def get_profile(vendor_id=None, product_id=None):
    return PROFILES.get((vendor_id, product_id))
