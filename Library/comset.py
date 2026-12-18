from Library.file import read_file, write_file
from typing import Union
from os.path import join, exists
from Library.registry import read_registry, write_registry
import copy
from Library.Settings.standardSettings import (
    standard_display_settings,
    standard_table_settings,
    standard_proj_plot_Settings,
    windowsizes,
    standard_curve_settings,
    standard_sql_settings
)

DEFAULT_SETTINGS_MAP = {
    "display_settings": standard_display_settings,
    "project_table_settings": standard_table_settings,
    "proj_plot_Settings": standard_proj_plot_Settings,
    "windowsizes": windowsizes,
    "curve_settings" : standard_curve_settings,
    "sql" : standard_sql_settings
}


# Old location of the settings files (inside the install folder). Only used
# to migrate existing settings into the registry once.
settingspath = join('Library','Settings')


def _load_stored(file_name: str, path: Union[str, None]) -> Union[dict, None]:
    if path is not None:
        return read_file(file_name=file_name, path=path, file_format="json")
    data = read_registry(file_name)
    if data is None and exists(join(settingspath, '%s.json' % file_name)):
        # one-time migration from the old JSON file
        data = read_file(file_name=file_name, path=settingspath, file_format="json")
        if data is not None:
            write_registry(data, file_name)
    return data


def read_settings(file_name: str, path: Union[str, None] = None) -> dict:
    """Read settings from the user's registry (HKCU\\Software\\RATS).

    If `path` is given, the settings are read from '<path>/<file_name>.json'
    instead (used for importing settings from a file).
    """
    default_entry = DEFAULT_SETTINGS_MAP.get(file_name)
    if default_entry is None and path is None:
        raise ValueError(
            f"No default settings registered for '{file_name}'. "
            f"Available: {list(DEFAULT_SETTINGS_MAP.keys())}"
        )
    data = _load_stored(file_name, path)
    if default_entry is None:
        # importing a user-chosen file: nothing to fill in
        return data
    default_data = default_entry() if callable(default_entry) else default_entry
    if data is None:
        data = copy.deepcopy(default_data)
        write_settings(data=data, file_name=file_name, path=path)
    else:
        updated = False
        for key in default_data.keys():
            if key not in data:
                data[key] = copy.deepcopy(default_data[key])
                updated = True
        if updated:
            write_settings(data=data, file_name=file_name, path=path)
    return data


def write_settings(data: dict, file_name: str, path: Union[str, None] = None) -> None:
    """Write settings to the user's registry, or to '<path>/<file_name>.json' if `path` is given."""
    if path is None:
        return write_registry(data, file_name)
    return write_file(data=data, file_name=file_name, path=path, file_format='json')


def read_data(file_name: str, path: str = "Data") -> Union[dict, None]:
    return read_file(file_name=file_name, path=path, file_format='pickle')


def write_data(data: dict, file_name: str, path: str = "Data") -> None:
    return write_file(data=data, file_name=file_name, path=path, file_format='pickle')

