PROFILE = {
    "name": "SteelSeries Rival 3", "vendor_id": 0x1038, "product_id": 0x1824,
    "battery_level_command": {"command": [0x92]},
    "settings": {
        "sensitivity": {"label": "Sensitivity presets", "value_type": "multidpi_range",
                        "input_range": [200, 8500, 100], "max_preset_count": 5, "default": "800, 1600, 3200"},
        "polling_rate": {"label": "Polling rate", "value_type": "choice",
                         "choices": {125: 0x04, 250: 0x03, 500: 0x02, 1000: 0x01}, "default": 1000},
        "z1_color": {"label": "Strip top LED color", "value_type": "rgbcolor", "default": "red"},
        "light_effect": {"label": "Light effect", "value_type": "choice",
                         "choices": {"steady": 1, "breath": 2, "rainbow": 3}, "default": "steady"},
        "reset_settings": {"label": "Reset", "value_type": "none"},
    },
}


def get_profile(vendor_id=None, product_id=None):
    return PROFILE if (vendor_id, product_id) == (0x1038, 0x1824) else None
