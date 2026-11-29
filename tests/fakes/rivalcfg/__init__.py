"""Minimal stand-in for rivalcfg's Python API, as used by MouseForge's rivalcfg backend."""

from . import devices

CALLS = []


class _Mouse:
    battery = {"is_charging": False, "level": 55}
    firmware_version_tuple = (1, 34)

    def __getattr__(self, name):
        if name.startswith("set_"):
            return lambda v: CALLS.append((name, v))
        raise AttributeError(name)

    def save(self):
        CALLS.append(("save", None))

    def close(self):
        CALLS.append(("close", None))


def get_mouse(vendor_id=None, product_id=None):
    if devices.get_profile(vendor_id=vendor_id, product_id=product_id) is None:
        raise RuntimeError("unsupported")
    return _Mouse()
