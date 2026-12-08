"""Translate the intended Pick object before the first recorded gripper contact."""
import hashlib

from ..common import sha
from . import SpanRejected, horizontal_translations


def propose(contacts, objects, fingers, source, episode, start, end, directions):
    contact = next(((frame, max(found, key=found.get)) for frame, found in contacts if found), None)
    if contact is None:
        raise SpanRejected('NO_NATIVE_GRIPPER_OBJECT_CONTACT')
    first, role = contact
    proposals = []
    for margin in (5, 8, 12):
        event = first - margin
        if event < start + 8 or event + 16 >= end:
            continue
        certificate = dict(
            status='NATIVE_PRECONTACT_CERTIFIED', version='evert-native-parent-scan/2',
            target_object=role, target_collision_geom_ids=sorted(objects[role]),
            gripper_collision_geom_ids=sorted(fingers), first_native_contact_frame=first,
            intervention_frame=event, margin_frames=margin, source_root=str(source['root']),
            source_episode_index=episode, source_parquet_sha256=sha(source['parquet_path']),
            source_event_state_sha256=hashlib.sha256(source['states'][event].tobytes()).hexdigest(),
            contact_sampling='OFFICIAL_RECORDED_STATE_GEOMETRY_EVERY_NATIVE_OBSERVATION_FRAME',
        )
        proposals.extend(horizontal_translations(event, role, directions, certificate))
    if not proposals:
        raise SpanRejected('CONTACT_HAS_NO_COMPLETE_CONTEXT')
    return proposals
