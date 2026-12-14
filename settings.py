import json
import os

from circadian import PROFILE
from pathlib import Path


SETTINGS_PATH = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AmbiControl" / "settings.json"
DEFAULTS = {"mode": "auto", "temperature": 4500, "hsv": [260, 85, 100], "scene": "northern", "profile": [list(p) for p in PROFILE]}
MODES = ("auto", "white", "rgb", "scene")
SCENES = {
    "northern": "Северное сияние", "romance": "Романтика", "fire": "Огонь",
    "lava_lamp": "Лава-лампа", "night": "Ночь", "reading": "Чтение",
    "rainbow": "Радуга", "breath": "Дыхание", "pulse": "Пульс",
    "pendulum": "Маятник", "summer": "Лето", "christmas_tree": "Ёлочка",
    "miracle": "Чудо", "christmas": "Рождество",
}


def load_settings():
    settings = dict(DEFAULTS)
    settings["profile"] = [list(p) for p in PROFILE]
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        if data.get("mode") in MODES:
            settings["mode"] = data["mode"]
        if isinstance(data.get("temperature"), int):
            settings["temperature"] = max(2700, min(6500, data["temperature"]))
        hsv = data.get("hsv")
        if isinstance(hsv, list) and len(hsv) == 3 and all(isinstance(v, int) for v in hsv):
            settings["hsv"] = [max(0, min(359, hsv[0])), max(0, min(100, hsv[1])), max(0, min(100, hsv[2]))]
        profile = data.get("profile")
        if valid_profile(profile):
            settings["profile"] = profile
        if data.get("scene") in SCENES:
            settings["scene"] = data["scene"]
    except (OSError, ValueError, AttributeError):
        pass
    return settings


def save_settings(settings):
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(SETTINGS_PATH)


def valid_profile(profile):
    return (isinstance(profile, list) and len(profile) == len(PROFILE)
            and all(isinstance(p, list) and len(p) == 2
                    and p[0] == default[0] and type(p[1]) is int
                    and 2700 <= p[1] <= 6500 and p[1] % 100 == 0
                    for p, default in zip(profile, PROFILE))
            and profile[0][1] == profile[-1][1])
