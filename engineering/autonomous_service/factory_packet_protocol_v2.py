"""Strict CPU factory stdout protocol; never a physical admission validator."""
from __future__ import annotations
import json
from pathlib import Path
import re

VERSION='rpcl-factory-packet-protocol/2'
MAX_STDOUT_BYTES=8*1024*1024


def _pairs(values):
    result={}
    for key,value in values:
        if key in result:raise ValueError('DUPLICATE_FACTORY_PACKET_KEY')
        result[key]=value
    return result


def _constant(value):raise ValueError('NONFINITE_FACTORY_PACKET_CONSTANT:'+value)


def parse_factory_packet(stdout):
    """Accept one complete JSON object after optional non-JSON log lines.

    Pretty JSON is decoded as a whole. A partial object, second packet,
    duplicate key, nonfinite value, or trailing non-whitespace is an error.
    A malformed object is not silently skipped in search of a favorable one.
    """
    if not isinstance(stdout,str) or len(stdout.encode())>MAX_STDOUT_BYTES:
        raise ValueError('BOUNDED_FACTORY_STDOUT_REQUIRED')
    decoder=json.JSONDecoder(object_pairs_hook=_pairs,parse_constant=_constant)
    offset=0
    for line in stdout.splitlines(keepends=True):
        stripped=line.lstrip()
        if stripped.startswith('{'):
            start=offset+len(line)-len(stripped)
            try:packet,end=decoder.raw_decode(stdout,start)
            except json.JSONDecodeError as error:
                raise ValueError('INCOMPLETE_OR_INVALID_FACTORY_PACKET')from error
            if not isinstance(packet,dict):raise ValueError('FACTORY_PACKET_OBJECT_REQUIRED')
            if stdout[end:].strip():raise ValueError('MULTIPLE_PACKETS_OR_TRAILING_FACTORY_OUTPUT')
            return packet
        offset+=len(line)
    raise ValueError('MISSING_FACTORY_PACKET')


def verify_factory_packet(packet,target,digest):
    target=Path(target).resolve(strict=True)
    if not isinstance(packet,dict):raise ValueError('FACTORY_PACKET_OBJECT_REQUIRED')
    if packet.get('path')!=str(target):raise ValueError('FACTORY_PACKET_TARGET_MISMATCH')
    expected=packet.get('spec_sha256')
    if not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected) or expected!=digest(target):
        raise ValueError('FACTORY_PACKET_SPEC_SHA_MISMATCH')
    if 'spec'in packet and packet['spec']!=str(target):raise ValueError('FACTORY_PACKET_SPEC_ALIAS_MISMATCH')
    if 'sha256'in packet and packet['sha256']!=expected:raise ValueError('FACTORY_PACKET_SHA_ALIAS_MISMATCH')
    if not isinstance(packet.get('status'),str) or not packet['status']:
        raise ValueError('FACTORY_PACKET_STATUS_REQUIRED')
    return packet
