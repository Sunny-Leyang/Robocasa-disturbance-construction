"""Sign-aware cabinet-door closing check for an isolated D4 worker version."""


def closing_toward_zero(joint: str, start: float, target: float, limits) -> bool:
    low, high = limits
    if not (low <= start <= high and low <= target <= high):
        return False
    if joint.endswith('rightdoorhinge'):
        return 0 < target < start
    if joint.endswith('leftdoorhinge'):
        return start < target < 0
    return False
