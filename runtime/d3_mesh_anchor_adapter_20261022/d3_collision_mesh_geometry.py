"""Conservative collision-geometry certificates. No simulator or renderer imports.

MuJoCo mesh_vert is compiled: scale/reference/principal-axis transforms have
already been applied. geom_xmat/xpos then maps those vertices into world space.
Each mesh geom is treated as its own convex collider. Compound pieces are never
replaced by one hull. Projected footprints, planar contact patches and runtime
contact/settling evidence are intentionally distinct.
"""
from __future__ import annotations
import math
import numpy as np
from scipy.spatial import ConvexHull, QhullError

EPS = 1e-9  # numerical predicates only, never a physical clearance/margin
MAX_FRAGMENTS = 512


class Unsupported(ValueError):
    pass


def area(p):
    p = np.asarray(p, float)
    if len(p) < 3:
        return 0.0
    return .5 * float(np.sum(p[:, 0]*np.roll(p[:, 1], -1) - p[:, 1]*np.roll(p[:, 0], -1)))


def polygon(p):
    p = np.asarray(p, float)
    if p.ndim != 2 or p.shape[1] != 2 or not np.isfinite(p).all():
        raise Unsupported('INVALID_POLYGON')
    if len(p):
        p = p[np.linalg.norm(p-np.roll(p, 1, axis=0), axis=1) > EPS]
    if len(p) < 3 or abs(area(p)) <= EPS**2:
        return np.empty((0, 2))
    return p if area(p) > 0 else p[::-1]


def hull2(points):
    points = np.unique(np.asarray(points, float), axis=0)
    if len(points) < 3 or np.linalg.matrix_rank(points-points[0], tol=EPS) < 2:
        return np.empty((0, 2))
    return polygon(points[ConvexHull(points).vertices])


def clip(poly, normal, bound, inside=True):
    """Clip a convex polygon by normal.dot(x)>=bound (or its complement)."""
    p = polygon(poly)
    if not len(p):
        return p
    n = np.asarray(normal, float) * (1 if inside else -1)
    b = float(bound) * (1 if inside else -1)
    out = []
    for a, z in zip(p, np.roll(p, -1, axis=0)):
        da, dz = float(n@a-b), float(n@z-b)
        tolerance = EPS*np.linalg.norm(n)
        da = 0. if abs(da) < tolerance else da
        dz = 0. if abs(dz) < tolerance else dz
        ina, inz = da >= 0, dz >= 0
        if ina:
            out.append(a)
        if ina != inz:
            out.append(a + (z-a)*da/(da-dz))
    return polygon(np.asarray(out).reshape(-1, 2))


def subtract(poly, cutter):
    """Disjoint convex fragments of poly minus a convex cutter."""
    remainder = polygon(poly)
    outside = []
    for a, b in zip(polygon(cutter), np.roll(polygon(cutter), -1, axis=0)):
        edge = b-a
        normal = np.array([-edge[1], edge[0]])
        part = clip(remainder, normal, normal@a, inside=False)
        if len(part):
            outside.append(part)
        remainder = clip(remainder, normal, normal@a)
        if not len(remainder):
            break
    return outside


def covered(poly, tiles):
    remaining = [polygon(poly)]
    for tile in tiles:
        if not len(tile):
            continue
        remaining = [piece for r in remaining for piece in subtract(r, tile)]
        if len(remaining) > MAX_FRAGMENTS:
            raise Unsupported('COVERAGE_COMPLEXITY_LIMIT')
        if not remaining:
            return True
    # Never discard an uncovered positive-area sliver using a physical tolerance.
    return not any(abs(area(r)) > EPS**2 for r in remaining)


def offset_outer(poly, margin):
    """Circumscribed convex offset: sufficient support-margin certificate.

    This is an auxiliary *support erosion* bound, not collision geometry.
    Its sharp corners contain the true round Euclidean offset, so cannot turn
    insufficient support into a pass. Existing legacy support checks also run.
    """
    p = polygon(poly)
    if margin < 0:
        raise Unsupported('NEGATIVE_SUPPORT_MARGIN')
    if margin == 0:
        return p
    lines = []
    for a, b in zip(p, np.roll(p, -1, axis=0)):
        edge = b-a
        n = np.array([-edge[1], edge[0]]) / np.linalg.norm(edge)
        lines.append((n, float(n@a-margin)))
    out = []
    for previous, current in zip(lines[-1:]+lines[:-1], lines):
        A = np.array([previous[0], current[0]])
        if abs(np.linalg.det(A)) < EPS:
            raise Unsupported('DEGENERATE_OFFSET')
        out.append(np.linalg.solve(A, [previous[1], current[1]]))
    return polygon(out)


def plane(origin, rotation):
    o, R = np.asarray(origin, float), np.asarray(rotation, float).reshape(3, 3)
    if not np.isfinite(o).all() or not np.isfinite(R).all():
        raise Unsupported('NONFINITE_PLANE')
    if not np.allclose(R.T@R, np.eye(3), atol=EPS*10) or np.linalg.det(R) < 0:
        raise Unsupported('INVALID_PLANE_FRAME')
    return {'origin': o, 'rotation': R}


def project(vertices, support_plane):
    return (np.asarray(vertices)-support_plane['origin']) @ support_plane['rotation']


def collision_vertices(model, data, gid):
    if not (int(model.geom_contype[gid]) or int(model.geom_conaffinity[gid])):
        raise Unsupported('NONCOLLIDING_GEOM')
    R = np.asarray(data.geom_xmat[gid], float).reshape(3, 3)
    p = np.asarray(data.geom_xpos[gid], float)
    plane(p, R)  # validates transform; no scale assumption or extra mesh scaling
    typ = int(model.geom_type[gid])
    if typ == 6:
        s = np.asarray(model.geom_size[gid], float)
        v = np.array([[x*s[0], y*s[1], z*s[2]]
                      for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
    elif typ == 7:
        mid = int(model.geom_dataid[gid])
        if mid < 0 or mid >= len(model.mesh_vertadr) or mid >= len(model.mesh_vertnum):
            raise Unsupported('MESH_DATAID_MISSING')
        start, count = int(model.mesh_vertadr[mid]), int(model.mesh_vertnum[mid])
        if count < 4 or start < 0:
            raise Unsupported('MESH_VERTICES_MISSING')
        v = np.asarray(model.mesh_vert[start:start+count], float)
        if len(v) != count:
            raise Unsupported('MESH_VERTICES_TRUNCATED')
        # mesh_scale/refquat MUST NOT be applied a second time here.
    else:
        raise Unsupported('COLLISION_TYPE_NOT_CERTIFIED_FOR_FOOTPRINT')
    if not np.isfinite(v).all() or np.linalg.matrix_rank(v-v[0], tol=EPS) < 3:
        raise Unsupported('DEGENERATE_COLLISION_SOLID')
    return v@R.T+p


def footprint(parts, support_plane):
    """Union represented as convex pieces; holes remain holes."""
    polygons = [hull2(project(v, support_plane)[:, :2]) for v in parts]
    if not polygons or any(not len(p) for p in polygons):
        raise Unsupported('DEGENERATE_PROJECTED_COLLIDER')
    return polygons


def support_certificate(parts, support_plane, support_tiles, edge_margin):
    """Geometric coverage only. Does not imply contact or static stability."""
    if not support_tiles:
        return {'status': 'UNSUPPORTED', 'reason': 'NO_VERIFIED_SUPPORT_TILES'}
    try:
        tiles = [polygon(t) for t in support_tiles]
        ok = all(covered(offset_outer(p, edge_margin), tiles)
                 for p in footprint(parts, support_plane))
        return {'status': 'GEOMETRY_COVERED' if ok else 'FAIL',
                'reason': None if ok else 'FULL_FOOTPRINT_OR_MARGIN_UNSUPPORTED',
                'contact': 'REQUIRES_ACTUAL_MUJOCO_CONTACT',
                'settling': 'REQUIRES_EXISTING_30_STEP_CHECK',
                'clearance': 'REQUIRES_EXISTING_MJ_GEOMDISTANCE'}
    except (Unsupported, ValueError, QhullError) as e:
        return {'status': 'UNSUPPORTED', 'reason': str(e)}


def _rectangle_certificate(tiles, required_proxy, normal_dot):
    # BOX half-size product = true rectangular face area / 4. Search bounds are
    # never used as a contact patch: every proposed rectangle must be covered.
    if sum(abs(area(t)) for t in tiles) / (4*normal_dot) < required_proxy:
        return None
    vertices = np.concatenate(tiles)
    outline = hull2(vertices)  # search orientations only, not a support surface
    centers = [vertices.mean(axis=0)] + [p.mean(axis=0) for p in tiles[:24]]
    for a, b in zip(outline, np.roll(outline, -1, axis=0)):
        u = (b-a)/np.linalg.norm(b-a)
        Q = np.column_stack([u, [-u[1], u[0]]])
        local = vertices@Q
        half = np.ptp(local, axis=0)/2
        for center in centers:
            c = center@Q
            for scale in (1., .9, .8, .7, .6, .5):
                h = half*scale
                proxy = float(h[0]*h[1]/normal_dot)
                if proxy < required_proxy:
                    continue
                rectangle = np.array([c+[-h[0], -h[1]], c+[h[0], -h[1]],
                                      c+[h[0], h[1]], c+[-h[0], h[1]]])@Q.T
                if covered(rectangle, tiles):
                    return {'rectangle_plane_xy': rectangle.tolist(),
                            'xy_area_proxy_m2': proxy}
    return None


def _exposed_tiles(group, hulls, support_plane):
    """Subtract portions buried inside another actual compound collider."""
    n,d=group['normal'],group['offset']
    o,R=support_plane['origin'],support_plane['rotation']
    dot=float(n@R[:,2])
    W=R[:,:2]-np.outer(R[:,2], n@R[:,:2]/dot)
    origin=o-R[:,2]*float(n@o+d)/dot
    result=[]
    for tile,owner in zip(group['tiles'],group['owners']):
        fragments=[tile]
        for index,hull in enumerate(hulls):
            if index==owner:
                continue
            # A 2D section of this collider immediately *above* the face.
            section=tile
            for equation in hull.equations:
                A,b=equation[:3],float(equation[3])
                normal2=-(A@W);bound=float(A@(origin+n*EPS*20)+b)
                if np.linalg.norm(normal2)<EPS:
                    if bound>0:
                        section=np.empty((0,2));break
                    continue
                section=clip(section,normal2,bound)
                if not len(section):
                    break
            if len(section):
                fragments=[piece for f in fragments for piece in subtract(f,section)]
            if len(fragments)>MAX_FRAGMENTS:
                raise Unsupported('EXPOSED_SURFACE_COMPLEXITY_LIMIT')
            if not fragments:
                break
        result.extend(fragments)
    return result


def anchor_certificate(parts, support_plane, required_proxy=.01, normal_min=.95):
    """Sufficient BOX-equivalent planar rectangle in real collision faces.

    Failure to find this conservative certificate is UNSUPPORTED, not proof of
    physical infeasibility. Coplanar pieces may meet; cavities may not be filled.
    """
    groups = {}
    try:
        nplane = support_plane['rotation'][:, 2]
        hulls=[ConvexHull(np.asarray(v,float)) for v in parts]
        for index, vertices in enumerate(parts):
            v = np.asarray(vertices, float)
            hull = hulls[index]  # one actual mesh collider, never compound hull
            if hull.volume <= EPS**3:
                raise Unsupported('DEGENERATE_COLLISION_VOLUME')
            for face, equation in zip(hull.simplices, hull.equations):
                n, d = equation[:3], float(equation[3])
                dot = float(n@nplane)
                if dot < normal_min or float(n[2]) < normal_min:
                    continue
                key = tuple(np.round(np.r_[n, d], 10))
                tile = polygon(project(v[face], support_plane)[:, :2])
                if not len(tile):
                    continue
                g = groups.setdefault(key, {'tiles': [], 'owners': [], 'parts': set(),
                                             'normal': n, 'offset': d, 'dot': dot})
                g['tiles'].append(tile); g['owners'].append(index); g['parts'].add(index)
        found = []
        for g in groups.values():
            certificate = _rectangle_certificate(g['tiles'], required_proxy, g['dot'])
            if certificate:
                exposed=_exposed_tiles(g,hulls,support_plane)
                certificate=_rectangle_certificate(exposed,required_proxy,g['dot']) if exposed else None
            if certificate:
                found.append(dict(certificate, normal_world=g['normal'].tolist(),
                                  plane_offset=g['offset'], source_piece_indices=sorted(g['parts'])))
        if not found:
            return {'status': 'UNSUPPORTED', 'reason': 'NO_CERTIFIED_BOX_EQUIVALENT_PLANAR_PATCH'}
        result = max(found, key=lambda x: x['xy_area_proxy_m2'])
        return dict(result, status='SUPPORTED_GEOMETRY_ONLY',
                    footprint_parts_xy=[p.tolist() for p in footprint(parts, support_plane)],
                    support_plane_origin=support_plane['origin'].tolist(),
                    support_plane_rotation=support_plane['rotation'].tolist(),
                    runtime_contact_settling_clearance_visibility='NOT_VALIDATED')
    except (Unsupported, ValueError, QhullError) as e:
        return {'status': 'UNSUPPORTED', 'reason': str(e)}


def _point_in(poly, point, strict=False):
    edge = np.roll(poly, -1, axis=0)-poly
    rel = np.asarray(point)-poly
    c = (edge[:, 0]*rel[:, 1]-edge[:, 1]*rel[:, 0])/np.linalg.norm(edge, axis=1)
    return bool(np.all(c > EPS if strict else c >= -EPS))


def outer_boundary(polygons):
    """Real projected-union exterior edges; discard internal seams and holes.

    Ambiguous topology or excessive complexity is unsupported. No compound hull
    is substituted. Directed loops have material on their left, so hole loops
    have negative signed area and are never used for placement sampling.
    """
    polygons = [polygon(p) for p in polygons]
    segments = []
    for poly in polygons:
        for a, b in zip(poly, np.roll(poly, -1, axis=0)):
            e = b-a; t = [0., 1.]
            for other in polygons:
                for c, d in zip(other, np.roll(other, -1, axis=0)):
                    f = d-c; A = np.column_stack([e, -f]); det = np.linalg.det(A)
                    if abs(det) > EPS**2:
                        x, y = np.linalg.solve(A, c-a)
                        if 0 < x < 1 and -EPS <= y <= 1+EPS:
                            t.append(float(x))
                    elif abs(np.cross(e, c-a)) <= EPS*np.linalg.norm(e):
                        for point in (c, d):
                            x = float((point-a)@e/(e@e))
                            if 0 < x < 1:
                                t.append(x)
            t = sorted(set(round(x, 12) for x in t))
            for lo, hi in zip(t, t[1:]):
                if hi-lo <= EPS:
                    continue
                p, q = a+lo*e, a+hi*e; mid=(p+q)/2
                outward=np.array([e[1], -e[0]])/np.linalg.norm(e)
                if any(_point_in(x, mid+outward*EPS*20) for x in polygons):
                    continue
                key=(tuple(np.round(p, 8)), tuple(np.round(q, 8)))
                if key not in {s[0] for s in segments}:
                    segments.append((key, p, q))
            if len(segments) > MAX_FRAGMENTS:
                raise Unsupported('BOUNDARY_COMPLEXITY_LIMIT')
    remaining={key:(p,q) for key,p,q in segments}; loops=[]
    while remaining:
        key,(p,q)=remaining.popitem(); loop=[p,q]; end=key[1]; start=key[0]
        while end != start:
            matches=[k for k in remaining if k[0]==end]
            if len(matches)!=1:
                raise Unsupported('AMBIGUOUS_COMPOUND_BOUNDARY')
            k=matches[0]; _,q=remaining.pop(k);loop.append(q);end=k[1]
        loop=np.asarray(loop[:-1])
        if area(loop)>EPS**2:
            loops.append(loop)
    if not loops:
        raise Unsupported('NO_CERTIFIED_EXTERIOR_BOUNDARY')
    return [(a,b) for loop in loops for a,b in zip(loop,np.roll(loop,-1,axis=0))]
