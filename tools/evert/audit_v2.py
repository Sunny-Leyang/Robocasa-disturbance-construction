"""Independent read-only audit for EVERT's observed hybrid-v1 dataset schema."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

import av
import h5py
import numpy as np
import pyarrow.parquet as pq


ROOT = Path("/data/rpcl/evert_disturbance_20261203/v2")
SCHEMA = "evert_disturbance_hybrid_v1"
VERSION = "2026-12-05.4"
VIEWS = {"agent": "robot0_agentview_right", "wrist": "robot0_eye_in_hand"}
STAGES = {"pick", "place", "articulate", "open", "close"}
SPLITS = ("train", "val")
FIELDS = ("severity", "split", "family", "task", "episode_id", "parent", "path", "code", "evidence")


def sha(data):
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=8192)
def digest(path):
    with Path(path).open("rb") as stream:
        hasher = hashlib.sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            hasher.update(block)
        return hasher.hexdigest()


def read(path):
    raw = Path(path).read_bytes()
    return json.loads(raw), sha(raw)


def fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def require(condition, code, evidence):
    if not condition:
        raise ValueError(code, evidence)


def run_map(values):
    starts = np.flatnonzero(np.r_[True, values[1:] != values[:-1]])
    return list(zip(starts, np.r_[starts[1:], len(values)]))


def array(h, key, shape, kind=None):
    a = h[key][()]
    require(a.ndim == len(shape) and all(expected is None or expected == actual for expected, actual in zip(shape, a.shape)),
            "ARRAY_SHAPE", f"{key}: {a.shape}, expected {shape}")
    require(kind is None or a.dtype.kind in kind, "ARRAY_DTYPE", f"{key}: {a.dtype}")
    require(a.dtype.kind not in "fc" or np.isfinite(a).all(), "NONFINITE_NUMERIC", key)
    return a


@lru_cache(maxsize=64)
def stage_vocabulary(path, expected_sha):
    require(digest(path) == expected_sha, "SOURCE_TASK_VOCAB_SHA", str(path))
    return {int(row["task_index"]):row["task"] for line in Path(path).read_text().splitlines()
            if (row := json.loads(line))}


def episode_source(path, expected_sha, vocab_path, vocab_sha):
    p = pq.ParquetFile(path)
    columns = ("timestamp", "frame_index", "episode_index", "subtask_idx",
               "annotation.human.subtask_stage", "annotation.human.subtask_name", "action")
    table = p.read(columns=columns, use_threads=False)
    require(digest(path) == expected_sha, "SOURCE_PARQUET_SHA", str(path))
    values = [np.asarray(table[key].to_pylist()) for key in columns]
    vocab = stage_vocabulary(vocab_path,vocab_sha)
    for i in (4,5):
        values[i] = np.asarray([vocab.get(value,"") if type(value) is int else str(value or "").strip()
                                for value in table[columns[i]].to_pylist()])
    return values


source = lru_cache(maxsize=160)(episode_source)


@lru_cache(maxsize=8192)
def video(path, sha_expected):
    require(digest(path) == sha_expected, "SOURCE_VIDEO_SHA", str(path))
    try:
        with av.open(str(path),timeout=(15,15)) as container:
            stream, = container.streams.video
            require((stream.width,stream.height)==(256,256), "SOURCE_VIDEO_DIMENSIONS", str(path))
            timestamps = [packet.pts for packet in container.demux(stream) if packet.pts is not None]
            ticks = np.sort(np.asarray(timestamps,dtype=np.float64)) * float(stream.time_base)
            require(len(ticks)==stream.frames and np.all(np.diff(ticks)>0), "SOURCE_VIDEO_PTS_UNIQUE", str(path))
    except av.FFmpegError as exc:
        raise ValueError("SOURCE_VIDEO_READ", f"{path}: {exc}") from exc
    return ticks


def label_stats(labels, valid, legal, starts, stride_starts, onset):
    known = {"positive": int((valid & (labels == 1)).sum()),
             "negative": int((valid & (labels == 0)).sum()), "unknown": int((~valid).sum())}
    end = starts + 7
    stride = stride_starts + 7
    pos = valid & (labels == 1)
    neg = valid & (labels == 0)
    positive_runs = [int(b - a) for a, b in run_map(pos) if pos[a]]
    return dict(known=known, positive_run_lengths=positive_runs,
        positive_outside_legal_transition=int((pos & ~legal).sum()),
        windows_all={"positive": int(pos[end].sum()), "negative": int(neg[end].sum()), "unknown": int((~valid[end]).sum())},
        windows_stride16={"positive": int(pos[stride].sum()), "negative": int(neg[stride].sum()), "unknown": int((~valid[stride]).sum())},
        first_onset_has_k8_endpoint=onset is not None and bool((end == onset).any()), onset=onset)


def inspect_labels(h, md, event, clocks, temporal, stage, starts, sparse, provenance):
    groups = {}
    onset = md["onset"]
    n = len(clocks) - 1
    for view, suffix in (("fused", ""), ("agent", "_agent"), ("wrist", "_wrist")):
        fitted = onset["visible_fused"] if not suffix else onset["visible_by_camera"][view]
        t = None if fitted is None else fitted["transition"]
        if t is not None:
            require(event <= t < n and fitted["frame"] == t + 1 and
                    fitted["observation_time_s"] == clocks[t + 1],
                    "ONSET_FRAME_OR_TIME", f"{view}: {fitted}")
        labels = array(h, "disturbance_labels" + suffix, (n,), "f")
        valid = array(h, "disturbance_supervision_valid" + suffix, (n,), "b")
        expected = np.zeros(n, dtype=np.float32)
        expected_valid = (np.arange(n) < event) & np.isin(stage[:-1], tuple(STAGES)) & provenance
        if t is not None:
            end = min(n, t + onset["positive_transitions"])
            expected[t:end] = 1
            expected_valid[t:end] = True
        require(np.array_equal(labels, expected) and np.array_equal(valid, expected_valid),
                "WRITER_LABEL_MISMATCH", f"{view}: onset={t}")
        groups[view] = label_stats(labels, valid, temporal, starts, sparse, t)
    known_camera_ts = [groups[k]["onset"] for k in VIEWS if groups[k]["onset"] is not None]
    require(groups["fused"]["onset"] == min(known_camera_ts, default=None),
            "FUSED_ONSET_MISMATCH", str(known_camera_ts))
    verify = array(h, "verification_labels", (n,), "f")
    verify_valid = array(h, "verification_supervision_valid", (n,), "b")
    require(not verify.any() and not verify_valid.any(), "VERIFICATION_MASK_CHANGED", "expected all UNKNOWN")
    return groups


def starts_for(clocks, indices, stages, names, origin, provenance):
    t = len(clocks)
    quantized = np.abs(np.spacing(clocks.astype(np.float32))).astype(np.float64)
    cadence = np.abs(np.diff(clocks) - 0.05) <= np.maximum(1e-8, (quantized[1:] + quantized[:-1]) * 2)
    legal = ((indices[:-1] == indices[1:]) & (indices[:-1] >= 0) & (stages[:-1] == stages[1:]) & (names[:-1]==names[1:]) &
             np.isin(stages[:-1], tuple(STAGES)) & (origin[:-1] == origin[1:]) & provenance & cadence)
    cuts = np.r_[0, np.flatnonzero(~legal) + 1, t]
    full = np.concatenate([np.arange(a, b - 8, dtype=int) for a,b in zip(cuts,cuts[1:])])
    strided = np.concatenate([np.arange(a, b - 8, 16, dtype=int) for a,b in zip(cuts,cuts[1:])])
    return legal, full, strided, cadence


def candidate(row, split, owners, full_hash, spot_hash, verify_media, evidence):
    path = Path(row["hdf5_path"])
    expected_identity = (row["env_id"], row["family"], split.upper())
    require(owners.get(row["env_id"]) == expected_identity[1:] and row["split"] == split.upper(),
            "TASK_SPLIT_OWNER", repr(expected_identity))
    receipt, proof_sha = read(row["physical_readback_path"])
    require(proof_sha == row["physical_readback_sha256"] and receipt["status"] == "PHYSICAL_READBACK_PASS" and
            Path(receipt["path"]).resolve() == path.resolve() and receipt["artifact_sha256"] == row["artifact_sha256"],
            "READBACK_IDENTITY", row["physical_readback_path"])
    checked_binary = full_hash or spot_hash
    if checked_binary:
        require(digest(path) == row["artifact_sha256"], "HDF5_SHA", str(path))
    with h5py.File(path, "r") as h:
        md = json.loads(h["metadata_json"].asstr()[()])
        require(md["schema"] == h.attrs["schema"] == row["generated_disturbance_schema"] == SCHEMA and
                h.attrs["complete"] and not h.attrs["smoke_only"] and md["full_official_horizon"],
                "RELEASE_SCHEMA_OR_NOT_FULL", str(path))
        require((md["env_id"], md["family"], md["task_split"]) == expected_identity and
                md["parent_source_id"] == row["parent_source_id"] and
                md["source_episode_index"] == row["official_source_episode_index"],
                "HDF5_MANIFEST_IDENTITY", str(path))
        job = md["job"]
        pin = job["source_pin"]
        parquet = str((Path(pin["root"]) / pin["parquet"]).resolve())
        require((pin["domain"], pin["kind"], pin["task"], pin["episode_index"]) ==
                ("pretrain", "composite", row["env_id"], row["official_source_episode_index"]) and
                parquet == str(Path(md["source_parquet_path"]).resolve()), "SOURCE_IDENTITY", parquet)
        official, frame, ep, official_idx, stage, names, actions = source(parquet, pin["files"][pin["parquet"]],
             Path(pin["root"])/"meta/tasks.jsonl",pin["files"]["meta/tasks.jsonl"])
        T = md["source_frame_count"]
        evidence.update(source_parquet=parquet, intervention=fingerprint([parquet, job["event"], job["mutation"]]),
                        generation_revision=job.get("generation_revision"))
        clocks = array(h, "timestamps", (T,), "f")
        native = array(h, "runtime_sim_time", (T,), "f")
        state = array(h, "simulator_state", (T,None), "f")
        require(len(official)==T and np.array_equal(frame, np.arange(T)) and
                np.all(ep == row["official_source_episode_index"]) and np.array_equal(clocks, official) and
                np.all(np.diff(clocks) > 0) and np.all(np.diff(native) > 0) and np.array_equal(native, state[:,0]),
                "SOURCE_OR_NATIVE_CLOCK", parquet)
        array(h, "state", (T,16), "f")
        array(h, "embodied_state", (T-1,26), "f")
        require(np.array_equal(array(h, "action", (T-1,12), "f"), actions[:-1].astype(np.float32)),
                "SOURCE_ACTION_MISMATCH", parquet)
        require(np.array_equal(array(h, "source_frame_index", (T,), "iu"), frame),
                "SOURCE_FRAME_MAP", parquet)
        indices = array(h, "subtask_idx", (T,), "iu")
        require(np.array_equal(indices, official_idx), "SOURCE_SUBTASK_MAP", parquet)
        begin, event = md["first_simulated_frame"], job["event"]
        require(0 <= begin <= event < T-1 and md["seam_transition"] == (begin-1 if begin else None) and
                md["onset"]["injection"]["transition"] == md["onset"]["physical"]["transition"] == event and
                md["onset"]["injection"]["simulated_time_s"] == native[event],
                "INJECTION_TIME_OR_SEAM", f"begin={begin} event={event}")
        origin = array(h, "frame_origin", (T,), "iu")
        provenance = array(h, "provenance_transition_valid", (T-1,), "b")
        require(np.array_equal(origin, np.arange(T)>=begin) and np.array_equal(provenance, origin[:-1]==origin[1:]),
                "FRAME_PROVENANCE", str(path))
        temporal, starts, sparse, cadence = starts_for(clocks, indices, stage, names, origin, provenance)
        actual = [str(stage[event]), str(stage[event+1])]
        if (not temporal[event]) or not all(cadence):
            evidence["event_or_clock_review"] = dict(event=event, stages=actual, valid_event=bool(temporal[event]),
                     nonuniform_clock_transitions=int((~cadence).sum()))
        state_hash = np.asarray([hashlib.sha256(s.tobytes()).hexdigest().encode() for s in state[begin:]], dtype="S64")
        for view, camera_name in VIEWS.items():
            require(np.array_equal(array(h, f"camera_timestamps_{view}", (T,), "f"), clocks),
                    "CAMERA_CLOCK", view)
            group = h["camera_suffix"][view]
            rgb = group["rgb_native256"]
            require(rgb.shape == (T-begin,256,256,3) and rgb.dtype == np.uint8,
                    "CAMERA_SUFFIX_DIMENSIONS", f"{view}: {rgb.shape}, {rgb.dtype}")
            for f in sorted({0,T-begin-1,min(event+1-begin,T-begin-1)}):
                rgb[f]
            array(group, "intrinsics_native256", (3,3), "f")
            array(group, "world_from_gl", (T-begin,4,4), "f")
            require(np.array_equal(array(group, "state_sha256", (T-begin,), "S"), state_hash),
                    "CAMERA_STATE_FINGERPRINT", view)
            prefix = md["official_prefix_videos"][view]
            video_path = Path(prefix["path"])
            require(camera_name in video_path.parent.name and prefix["frames"] == T and video_path.is_file(),
                    "SOURCE_VIDEO_REFERENCE", str(video_path))
            if verify_media:
                pts = video(video_path,prefix["sha256"])
                # Permit representation error of the original float32 observations.
                tol = np.abs(np.spacing(clocks.astype(np.float32))) + 0.5e-6
                require(len(pts) == T and np.all(np.abs(pts-clocks)<=tol),
                        "SOURCE_VIDEO_PTS_MISMATCH", str(video_path))
        if "contact_metrics_suffix_valid" in h:
            cv = array(h,"contact_metrics_suffix_valid",(T-begin,),"b")
            ca = h["contact_metrics_suffix"][()]
            require(ca.shape==(T-begin,3) and np.isfinite(ca[cv]).all(), "CONTACT_METRICS_ARRAY", str(path))
        evidence.update(frames=T, event=event, seam=md["seam_transition"], verification_unknown=T-1,
            rgb_spot_frames_per_view=len({0,T-begin-1,min(event+1-begin,T-begin-1)}),
            hash_verified=checked_binary, prefix_pts_verified=verify_media,
            native_clock_offset_at_branch_s=float(native[begin]-clocks[begin]),
            label_stats=inspect_labels(h,md,event,clocks,temporal,stage,starts,sparse,provenance))


def record_finding(out, item, severity, code, text):
    out.append(dict(severity=severity, split=item["split"], family=item["family"], task=item["env_id"],
                    episode_id=item["episode_id"], parent=item["parent_source_id"], path=item["hdf5_path"],
                    code=code, evidence=text))


def rollup(rows):
    result = {}
    for name in ("fused","agent","wrist"):
        view = [x["label_stats"][name] for x in rows if "label_stats" in x]
        result[name] = {k:{c:sum(v[k][c] for v in view) for c in ("positive","negative","unknown")}
                        for k in ("known","windows_all","windows_stride16")}
        result[name].update(positive_run_distribution=dict(Counter(p for v in view for p in v["positive_run_lengths"])),
            onset_known=sum(v["onset"] is not None for v in view),
            first_onset_has_k8_endpoint=sum(v["first_onset_has_k8_endpoint"] for v in view),
            positive_outside_legal_transition=sum(v["positive_outside_legal_transition"] for v in view))
    return result


def assess_row(row, split, owner_map, hashes, spot, media):
    item = {k:row[k] for k in ("episode_id","family","env_id","parent_source_id","recipe_key","hdf5_path","split","artifact_sha256")}
    findings = []
    try:
        candidate(row,split,owner_map,hashes,row["hdf5_path"] in spot,media,item)
    except (PermissionError,TimeoutError) as exc:
        record_finding(findings,item,"REVIEW","ARTIFACT_ACCESS_NOT_VERIFIED",str(exc))
    except (ValueError,KeyError,TypeError,OSError) as exc:
        code, message = exc.args if type(exc) is ValueError and len(exc.args)==2 else ("ARTIFACT_READ_OR_SCHEMA",str(exc))
        record_finding(findings,item,"ERROR",code,message)
    if "event_or_clock_review" in item:
        record_finding(findings,item,"REVIEW","EVENT_OR_CADENCE",json.dumps(item["event_or_clock_review"]))
    for view in ("fused","agent","wrist"):
        metrics = item.get("label_stats", {}).get(view,{})
        if metrics.get("positive_outside_legal_transition",0):
            record_finding(findings,item,"REVIEW","VISIBLE_TAIL_OUTSIDE_LEGAL_WINDOW",
                           f"{view}: {metrics['positive_outside_legal_transition']} positive transition(s) filtered by strict window")
    return item,findings


def audit(root, hashes, media, audit_sha, readers):
    initial = {}
    for split in SPLITS:
        value, digest0 = read(root/f"{split}_manifest.json")
        require(value["schema"]==SCHEMA, "UNKNOWN_MANIFEST_SCHEMA", split)
        initial[split] = value,digest0
    owners, owner_sha = read(root/"TASK_SPLIT.json")
    owner_map = {x["task"]:(x["family"],x["split"]) for x in owners["owners"]}
    require(len(owner_map)==len(owners["owners"]), "DUPLICATE_DECLARED_TASK", "TASK_SPLIT.json")
    manifest_stats, rows, findings, groups = {}, [], [], defaultdict(list)
    started = datetime.now(timezone.utc).isoformat()
    for split,(value,manifest_sha) in initial.items():
        records = value["sequences"]
        manifest_stats[split] = dict(sha256=manifest_sha, count=len(records),
            by_family=dict(Counter(x["family"] for x in records)), by_task=dict(Counter(x["env_id"] for x in records)),
            by_parent=dict(Counter(x["parent_source_id"] for x in records)))
        spot = {min((x for x in records if x["env_id"]==t),key=lambda x:x["recipe_key"])["hdf5_path"]
                for t in manifest_stats[split]["by_task"]}
        with ThreadPoolExecutor(max_workers=readers) as pool:
            for item, observed in pool.map(lambda row:assess_row(row,split,owner_map,hashes,spot,media),records):
                rows.append(item)
                findings.extend(observed)
                for key in ("episode_id","recipe_key","hdf5_path","artifact_sha256","parent_source_id","env_id",
                            "source_parquet","intervention"):
                    if key in item:
                        groups[key,item[key]].append(item)
                if len(rows)%100==0:
                    print(f"inspected {len(rows)} manifest records",file=sys.stderr,flush=True)
    for (key, val), items in groups.items():
        cross_split = len({x["split"] for x in items}) > 1
        if len(items)>1 and (key in ("episode_id","recipe_key","hdf5_path","artifact_sha256","intervention") or cross_split):
            for item in items:
                record_finding(findings,item,"ERROR","SPLIT_LEAKAGE" if cross_split else "DUPLICATE_IDENTITY",f"{key}={val}: {len(items)} rows")
    failed = {x["episode_id"] for x in findings if x["severity"]=="ERROR"}
    code_bindings = {}
    for f in ("CONFIG.json","TASK_SPLIT.json","PRODUCTION_RELEASE.json","ORIGINAL_CODE_COPY.json","VALIDATION_FIX_RELEASE.json","GPU_RECOVERY_REQUEUE_20261204.json"):
        if (root/f).exists():
            data,d = read(root/f)
            code_bindings[f] = dict(sha256=d,entrypoint=data.get("entrypoint"),at_utc=data.get("at_utc"))
    release = read(root/"PRODUCTION_RELEASE.json")[0]
    current = []
    for item in release["files"]:
        path = Path(item["path"])
        current.append(dict(item,current_sha256=digest(path) if path.is_file() else None))
    batch,d = read(root/"BATCH_STATUS.json")
    status = dict(batch_status=batch["status"], timestamp=batch["updated_utc"], sha256=d,
                  family_counts=batch["family_counts"], lanes={k:v.get("status") for k,v in batch["lanes"].items()})
    for split in SPLITS:
        manifest_stats[split]["sha256_after"] = sha((root/f"{split}_manifest.json").read_bytes())
    return dict(audit_version=VERSION,audit_sha256=audit_sha,dataset_root=str(root),schema=SCHEMA,
        started_utc=started,finished_utc=datetime.now(timezone.utc).isoformat(),manifests=manifest_stats,readers=readers,
        task_split_sha256=owner_sha,generation_status=status,generator_provenance=dict(release_entrypoint=release["entrypoint"],
        release_config_sha256=release["config_sha256"],snapshots=code_bindings,release_vs_current=current),
        metrics=dict(rows=len(rows), unique_tasks=len({x["env_id"] for x in rows}),unique_parents=len({x["parent_source_id"] for x in rows}),
            valid_numeric_rows=sum("label_stats" in x for x in rows), unique_source_videos=video.cache_info().currsize,
            hdf5_hashes_verified=sum(x.get("hash_verified",False) for x in rows), official_clock_rows=sum(x.get("prefix_pts_verified",False) for x in rows),
            excluded_error_samples=len(failed), reasons=dict(Counter(x["code"] for x in findings)), verification_unknown=sum(x.get("verification_unknown",0) for x in rows)),
        labels=rollup(rows),by_split={s:rollup([x for x in rows if x["split"]==s.upper()]) for s in SPLITS},
        findings=findings, sample_measurements=rows,
        eligible_view="EVERT visible-change labels on strict all-start K=8 endpoints. Dataset/model deployment readiness requires a matching supervision target and inputs.",
        verified_filter={split:dict(count=sum(row["episode_id"] not in failed for row in v["sequences"]),
            excluded=sorted({row["episode_id"] for row in v["sequences"] if row["episode_id"] in failed}))
                         for split,(v,_) in initial.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, help="New output directory, outside the dataset. Default: JSON stdout.")
    parser.add_argument("--all-hdf5-hashes", action="store_true", help="Read all full file bytes rather than one deterministic spot hash per Task.")
    parser.add_argument("--skip-source-video-pts", action="store_true", help="Faster preliminary scan; verify only prefix references.")
    parser.add_argument("--readers", type=int, choices=(1,2), default=1, help="At most two read-only audit workers.")
    parser.add_argument("--audit-sha", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.out and args.root.resolve() in (args.out.resolve(),*args.out.resolve().parents):
        parser.error("Choose a new report directory outside the source dataset.")
    result = audit(args.root,args.all_hdf5_hashes,not args.skip_source_video_pts,
                   args.audit_sha or digest(Path(__file__)),args.readers)
    if args.out:
        args.out.mkdir(parents=True,exist_ok=False)
        (args.out/"quality_summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
        with (args.out/"sample_findings.csv").open("w",newline="",encoding="utf-8") as stream:
            writer = csv.DictWriter(stream,fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(result["findings"])
    else:
        print(json.dumps(result,ensure_ascii=False))


if __name__ == "__main__":
    main()
