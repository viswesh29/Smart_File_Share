"""
Central time provider supporting the Admin Time Machine simulated clock offset.
All time-sensitive logic (link expiry, lock expiry, expiry warnings, archive suggestions)
must call `core.clock.now()` instead of `timezone.now()` directly.
"""
from datetime import timedelta
from django.utils import timezone


_OFFSET_SETTING_KEY = "time_machine_offset_minutes"


def get_offset_minutes() -> int:
    """Read the simulated clock offset in minutes from SystemSetting (safe if DB unready)."""
    try:
        from core.models import SystemSetting
        setting = SystemSetting.objects.filter(key=_OFFSET_SETTING_KEY).first()
        if setting is not None:
            return int(setting.value)
    except Exception:
        pass
    return 0


def set_offset_minutes(minutes: int) -> int:
    """Persist the simulated clock offset in minutes."""
    from core.models import SystemSetting
    minutes = int(minutes)
    SystemSetting.objects.update_or_create(
        key=_OFFSET_SETTING_KEY,
        defaults={
            "value": str(minutes),
            "value_type": "int",
            "description": "Simulated Time Machine clock offset in minutes for demo testing.",
        },
    )
    return minutes


def advance_minutes(delta_minutes: int) -> int:
    """Advance the simulated clock by `delta_minutes`."""
    current = get_offset_minutes()
    return set_offset_minutes(current + int(delta_minutes))


def reset_clock() -> int:
    """Reset the simulated clock offset back to 0."""
    return set_offset_minutes(0)


def now():
    """Return the current effective datetime (real UTC now + Time Machine offset)."""
    offset = get_offset_minutes()
    current = timezone.now()
    if offset:
        return current + timedelta(minutes=offset)
    return current
