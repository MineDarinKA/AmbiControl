from datetime import datetime

PROFILE = [(0, 2700), (6, 3200), (9, 4500), (12, 6500),
           (15, 5700), (18, 3800), (21, 2700), (24, 2700)]
UPDATE_INTERVAL = 30
POLL_INTERVAL = 10
TEMPERATURE_STEP = 100
TEMPERATURE_TOLERANCE = 50


def get_target_temperature(now=None, profile=None):
    profile = PROFILE if profile is None else profile
    now = now or datetime.now()
    hour = now.hour + now.minute / 60 + now.second / 3600
    for (a, x), (b, y) in zip(profile, profile[1:]):
        if a <= hour < b:
            value = x + (y - x) * (hour - a) / (b - a)
            return int(round(value / TEMPERATURE_STEP) * TEMPERATURE_STEP)
    return 2700


def needs_update(state, target):
    current = state.get("temperature_k")
    return (state.get("online") and state.get("on") is True
            and (current is None or abs(current - target) >= TEMPERATURE_TOLERANCE))


def update_lamp(api, device_id):
    state = api.get_state(device_id)
    target = get_target_temperature()
    if not state["online"]:
        return "Лампа недоступна"
    if state["on"] is not True:
        return "Лампа выключена"
    if needs_update(state, target):
        api.set_temperature(device_id, target)
        return f"Температура обновлена: {state['temperature_k']} -> {target} K"
    return f"Температура актуальна: {state['temperature_k']} K"
