"""Per-user Windows startup registration, without admin privileges."""
import sys
import subprocess
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "AmbiControl"


def startup_command():
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        args = [str(executable), "--minimized"]
    else:
        pythonw = executable.with_name("pythonw.exe")
        args = [str(pythonw if pythonw.exists() else executable),
                str(Path(__file__).resolve().with_name("main.py")), "--minimized"]
    return subprocess.list2cmdline(args)


def startup_enabled():
    if sys.platform != "win32":
        raise OSError("Автозапуск доступен только на Windows")
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, NAME)
            return value == startup_command()
    except FileNotFoundError:
        return False


def set_startup(enabled):
    if sys.platform != "win32":
        raise OSError("Автозапуск доступен только на Windows")
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
