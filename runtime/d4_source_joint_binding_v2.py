"""Exact source-model compatibility; no joint renaming or geometry substitution."""
import gzip,hashlib,json,xml.etree.ElementTree as ET
from pathlib import Path
SINGLE_DOORS={
 '6da69f28302bc62d26b87ccb2430d17fdfd964858274dbb175158c434d82332d':
 dict(joint='singlecabinet_1_main_group_1_doorhinge',side='left',
      body='singlecabinet_1_main_group_1_hingedoor',axis=[0.,0.,1.],limits=[-1.57,0.],geom_count=10)
}

def verify_source_joint(path,expected_sha,joint,side):
    data=Path(path).read_bytes();actual=hashlib.sha256(data).hexdigest()
    if actual!=expected_sha:raise ValueError('D4_SOURCE_MODEL_SHA_CHANGED')
    if joint.endswith(side+'doorhinge'):
        return None # Original native axis/range/direction and sweep remain mandatory.
    binding=SINGLE_DOORS.get(actual)
    if not binding or (joint,side)!=(binding['joint'],binding['side']):
        raise ValueError('D4_UNVERIFIED_SINGLE_DOOR_VARIANT')
    root=ET.fromstring(gzip.decompress(data));parents={c:p for p in root.iter()for c in p}
    matches=[j for j in root.iter('joint')if j.get('name')==joint]
    if len(matches)!=1:raise ValueError('D4_XML_JOINT_NOT_UNIQUE')
    j=matches[0];body=parents[j]
    if (body.get('name')!=binding['body'] or j.get('limited')!='true'
        or j.get('type','hinge')!='hinge'
        or list(map(float,j.get('axis','').split()))!=binding['axis']
        or list(map(float,j.get('range','').split()))!=binding['limits']
        or len(list(body.iter('geom')))!=binding['geom_count']):
        raise ValueError('D4_XML_JOINT_GEOMETRY_BINDING')
    return dict(binding,source_model_gz_sha256=actual,
                door_geometry_substituted=False,physics_qualification_granted=False)

def patch_directed_contract(raw):
    # Preserve the entire original numeric contract; replace name grammar only.
    a="not joint.endswith(side + 'doorhinge')"
    b="not joint.endswith(side+'doorhinge')"
    if raw.count(a)!=1 or raw.count(b)!=1:raise ValueError('D4_DIRECTED_TEMPLATE_CHANGED')
    raw=raw.replace(a,'not _source_joint_matches(joint,side,limits)',1).replace(b,'not _source_joint_matches(joint,side,limits)',1)
    suffix='''\n_VERIFIED_SOURCE_SINGLE=None

def bind_source_model(path,expected_sha,joint,side):
    global _VERIFIED_SOURCE_SINGLE
    from d4_source_joint_binding_v2 import verify_source_joint
    _VERIFIED_SOURCE_SINGLE=None
    _VERIFIED_SOURCE_SINGLE=verify_source_joint(path,expected_sha,joint,side)
    return _VERIFIED_SOURCE_SINGLE

def _source_joint_matches(joint,side,limits):
    if joint.endswith(side+'doorhinge'):return True
    b=_VERIFIED_SOURCE_SINGLE
    return bool(b and b['joint']==joint and b['side']==side and list(limits)==b['limits'])
'''
    result=raw+suffix;compile(result,'directed_contract.source_joint_v2.py','exec');return result

def patch_static_worker(raw):
    needle="   dc=draft(side=it['side'],joint=joint,limits=limits,target=target);"
    if raw.count(needle)!=1:raise ValueError('D4_STATIC_WORKER_TEMPLATE_CHANGED')
    insert="   from directed_contract import bind_source_model\n   model_rel=f'extras/episode_{ep:06d}/model.xml.gz';source_joint_binding=bind_source_model(root/model_rel,pin['files'][model_rel],joint,it['side']);result['source_joint_binding']=source_joint_binding\n   if source_joint_binding and model.body_id2name(int(model.jnt_bodyid[jid]))!=source_joint_binding['body']:raise ValueError('D4_NATIVE_DOOR_BODY_BINDING')\n"
    result=raw.replace(needle,insert+needle,1);compile(result,'washing_static.source_joint_v2.py','exec');return result
