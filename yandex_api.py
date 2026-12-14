
import requests


class YandexAPIError(Exception):
    pass


class YandexAPI:
    BASE_URL = "https://api.iot.yandex.net/v1.0"

    def __init__(self, token: str):
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        })

    def _request(self, method, endpoint, **kwargs):
        try:
            response = self.session.request(
                method,
                self.BASE_URL + endpoint,
                timeout=10,
                **kwargs
            )

            if response.status_code == 401:
                raise YandexAPIError("Недействительный OAuth-токен")

            if response.status_code == 403:
                raise YandexAPIError("Недостаточно прав доступа")

            response.raise_for_status()
            data = response.json()

        except requests.RequestException as error:
            raise YandexAPIError(
                f"Ошибка подключения к API: {error}"
            ) from error

        except ValueError as error:
            raise YandexAPIError(
                "Некорректный ответ API"
            ) from error

        if data.get("status") != "ok":
            raise YandexAPIError(
                data.get("message", "Неизвестная ошибка API")
            )

        return data

    def get_devices(self):
        data = self._request("GET", "/user/info")
        return data.get("devices", [])

    def find_lamp(self):
        lamps = [
            device for device in self.get_devices()
            if device.get("device_info", {}).get("model")
            == "YNDX-00560"
        ]

        if not lamps:
            raise YandexAPIError("Эмби лампа не найдена")

        if len(lamps) > 1:
            raise YandexAPIError("Найдено несколько Эмби ламп")

        return lamps[0]

    def get_device(self, device_id):
        return self._request(
            "GET",
            f"/devices/{device_id}"
        )

    def get_state(self, device_id):
        device = self.get_device(device_id)

        state = {
            "name": device.get("name"),
            "online": device.get("state") == "online",
            "on": None,
            "brightness": None,
            "temperature_k": None,
            "hsv": None,
            "scene": None,
            "color_animation": None
        }

        for capability in device.get("capabilities", []):
            capability_state = capability.get("state") or {}
            instance = capability_state.get("instance")

            if instance in state:
                state[instance] = capability_state.get("value")

        return state

    def _set_action(self, device_id, capability, instance, value):
        capability_type = f"devices.capabilities.{capability}"

        payload = {
            "devices": [
                {
                    "id": device_id,
                    "actions": [
                        {
                            "type": capability_type,
                            "state": {
                                "instance": instance,
                                "value": value
                            }
                        }
                    ]
                }
            ]
        }

        data = self._request(
            "POST",
            "/devices/actions",
            json=payload
        )

        for device in data.get("devices", []):
            if device.get("id") != device_id:
                continue

            for item in device.get("capabilities", []):
                state = item.get("state", {})

                if (
                    item.get("type") == capability_type
                    and state.get("instance") == instance
                ):
                    result = state.get("action_result", {})

                    if result.get("status") == "DONE":
                        return True

                    raise YandexAPIError(
                        result.get("error_message")
                        or result.get("error_code")
                        or "Команда не выполнена"
                    )

        raise YandexAPIError("Нет подтверждения выполнения команды")

    def set_power(self, device_id, enabled):
        return self._set_action(
            device_id, "on_off", "on", bool(enabled)
        )

    def set_brightness(self, device_id, brightness):
        brightness = max(1, min(100, int(brightness)))

        return self._set_action(
            device_id, "range", "brightness", brightness
        )

    def set_temperature(self, device_id, temperature):
        temperature = max(2700, min(6500, int(temperature)))

        return self._set_action(
            device_id, "color_setting",
            "temperature_k", temperature
        )

    def set_color(self, device_id, h, s, v):
        color = {
            "h": max(0, min(360, int(h))),
            "s": max(0, min(100, int(s))),
            "v": max(0, min(100, int(v)))
        }

        return self._set_action(
            device_id, "color_setting", "hsv", color
        )

    def set_scene(self, device_id, scene):
        return self._set_action(
            device_id, "color_setting", "scene", scene
        )

    def close(self):
        self.session.close()
