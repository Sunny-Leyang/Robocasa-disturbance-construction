"""Family-specific proposal rules. Shared geometry and replay gates run in discovery."""


class SpanRejected(ValueError):
    """A family could not ground a legal proposal in this subtask span."""


def horizontal_translations(event, role, directions, certificate=None):
    """Enumerate D1/D2 offsets in the original distance and direction order."""
    return [
        (event, role, dict(object_name=role, joint_name=None,
                           delta_xyz=(distance * direction).tolist()), certificate)
        for distance in (.10, .07, .14)
        for direction in directions
    ]
