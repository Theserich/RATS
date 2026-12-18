"""Store settings dictionaries in the current user's Windows registry.

Layout:  HKEY_CURRENT_USER\\Software\\RATS\\<settings name>
Each top-level key of the settings dict becomes one REG_SZ value holding
its JSON-encoded content, so the values stay readable in regedit and nested
data (lists, dicts, None, bools) survives a round trip unchanged.

HKCU is always writable by the user, unlike the installation folder under
Program Files.
"""
import json
import winreg
from typing import Union

REGISTRY_ROOT = winreg.HKEY_CURRENT_USER
REGISTRY_BASE = r"Software\RATS"


def _key_path(name: str) -> str:
    return "%s\\%s" % (REGISTRY_BASE, name)


def read_registry(name: str) -> Union[dict, None]:
    """Return the stored settings dict, or None if nothing is stored yet."""
    try:
        key = winreg.OpenKey(REGISTRY_ROOT, _key_path(name), 0, winreg.KEY_READ)
    except FileNotFoundError:
        return None

    data = {}
    with key:
        index = 0
        while True:
            try:
                value_name, value, _ = winreg.EnumValue(key, index)
            except OSError:  # no more values
                break
            index += 1
            try:
                data[value_name] = json.loads(value)
            except (TypeError, ValueError):
                # value was not written by us / is corrupt: skip it so the
                # default gets filled in again by read_settings
                print("ERROR, '%s': Could not decode registry value '%s\\%s'." %
                      (read_registry.__name__, name, value_name))
    return data or None


def write_registry(data: dict, name: str) -> None:
    """Replace the stored settings for `name` with `data`."""
    try:
        with winreg.CreateKeyEx(REGISTRY_ROOT, _key_path(name), 0,
                                winreg.KEY_READ | winreg.KEY_WRITE) as key:
            # drop values that are no longer part of the settings
            existing = []
            index = 0
            while True:
                try:
                    existing.append(winreg.EnumValue(key, index)[0])
                except OSError:
                    break
                index += 1
            for value_name in existing:
                if value_name not in data:
                    winreg.DeleteValue(key, value_name)

            for value_name, value in data.items():
                winreg.SetValueEx(key, str(value_name), 0, winreg.REG_SZ, json.dumps(value))
    except OSError as err:
        print("ERROR, '%s': Could not write settings '%s' to the registry. (%s)" %
              (write_registry.__name__, name, err))
