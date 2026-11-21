"""Bounded-memory RGB persistence and deferred MP4; no simulator imports."""
from __future__ import annotations

from contextlib import contextmanager
import argparse
import json
import os
from pathlib import Path
import time

import h5py
import imageio.v2 as imageio
import numpy as np


def publish_without_overwrite(staged: Path, final: Path) -> None:
    """Atomically publish a complete file on the same host-backed filesystem."""
    os.link(staged, final)  # Atomic and fails if final already exists.
    staged.unlink()


class StreamingRGB:
    def __init__(self, path: Path, frames: int, height: int, width: int,
                 native_height: int | None = None, native_width: int | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.staged = self.path.with_suffix(self.path.suffix + ".partial")
        if self.path.exists() or self.staged.exists():
            raise FileExistsError(f"Refusing to overwrite RGB output: {self.path}")
        self.h5 = h5py.File(self.staged, "x", rdcc_nbytes=1024 * 1024)
        self.shape = (int(frames), int(height), int(width), 3)
        self.dataset = self.h5.create_dataset("rgb", shape=self.shape, dtype="uint8",
            chunks=(1, height, width, 3), compression="gzip")
        self.native_dataset = None
        self.qa_dataset = None
        self.native_count = 0
        self.qa_count = 0
        if native_height is not None or native_width is not None:
            if (native_height,native_width,height,width)!=(256,256,368,640):
                self.h5.close()
                raise ValueError('NATIVE256_CANONICAL_SHAPE_REQUIRED')
            self.native_dataset = self.h5.create_dataset('rgb_native256',
                shape=(int(frames),256,256,3),dtype='uint8',chunks=(1,256,256,3),compression='gzip')
            self.qa_dataset = self.h5.create_dataset('rgb_qa_wide',
                shape=(int(frames),368,640,3),dtype='uint8',chunks=(1,368,640,3),compression='gzip')
        self.count = 0
        self.write_seconds = 0.0
        self.published = False

    def append(self, frame: np.ndarray) -> None:
        if self.count >= self.shape[0]:
            raise ValueError("Too many RGB frames")
        value = np.asarray(frame)
        if value.dtype != np.uint8 or value.shape != self.shape[1:]:
            raise ValueError(f"Unexpected RGB dtype/shape: {value.dtype}/{value.shape}")
        start = time.perf_counter()
        self.dataset[self.count] = value
        self.count += 1
        self.write_seconds += time.perf_counter() - start

    def append_media(self, native: np.ndarray, canonical: np.ndarray) -> None:
        from rpcl_native256_media_v1 import canonical_from_native
        if self.native_dataset is None or self.native_count != self.count or self.qa_count != self.count+1:
            raise ValueError('NATIVE_CANONICAL_STREAM_ALIGNMENT')
        if not np.array_equal(canonical,canonical_from_native(native)):
            raise ValueError('CANONICAL_MUST_DERIVE_FROM_NATIVE256')
        if self.count >= self.shape[0]:
            raise ValueError('Too many native RGB frames')
        start=time.perf_counter()
        self.native_dataset[self.count]=native
        self.native_count+=1
        self.write_seconds+=time.perf_counter()-start
        self.append(canonical)

    def append_qa(self, frame: np.ndarray) -> None:
        if self.qa_dataset is None or self.qa_count != self.count or self.count >= self.shape[0]:
            raise ValueError('QA_NATIVE_STREAM_ALIGNMENT')
        if frame.dtype != np.uint8 or frame.shape != (368,640,3):
            raise ValueError('QA_WIDE_RGB_SHAPE')
        start=time.perf_counter();self.qa_dataset[self.count]=frame;self.qa_count+=1
        self.write_seconds+=time.perf_counter()-start

    def close(self) -> None:
        if self.h5.id.valid:
            self.h5.close()


@contextmanager
def staged_hdf5(path: Path, rgb):
    """Reuse a streamed RGB dataset; write all original fields before commit."""
    path = Path(path)
    if isinstance(rgb, StreamingRGB):
        if rgb.path != path or rgb.count != rgb.shape[0]:
            raise ValueError(f"Incomplete streamed RGB: {rgb.count}/{rgb.shape[0]}")
        if rgb.native_dataset is not None and (rgb.native_count != rgb.count or rgb.qa_count != rgb.count):
            raise ValueError('Incomplete native RGB stream')
        h5, staged = rgb.h5, rgb.staged
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_suffix(path.suffix + ".partial")
        if path.exists():
            raise FileExistsError(path)
        h5 = h5py.File(staged, "x")
    try:
        yield h5
        h5.flush()
        handle = h5.id.get_vfd_handle()
        if isinstance(handle, int):
            os.fsync(handle)
        h5.close()
        publish_without_overwrite(staged, path)
        if isinstance(rgb, StreamingRGB):
            rgb.published = True
    finally:
        if h5.id.valid:
            h5.close()


def encode_video_from_hdf5(hdf5_path: Path, video_path: Path, fps: float,
                           skip: int = 1, writer_factory=None) -> dict:
    """Encode existing RGB once, after simulation is closed. Safe to retry alone."""
    video_path = Path(video_path)
    if video_path.exists():
        raise FileExistsError(video_path)
    video_path.parent.mkdir(parents=True, exist_ok=True)
    # Keep interrupted MP4 identifiable; only final paths mean completion.
    staged = video_path.with_name("." + video_path.stem + ".partial.mp4")
    if staged.exists():
        raise FileExistsError(f"Preserve interrupted video before retry: {staged}")
    writer_factory = writer_factory or imageio.get_writer
    start = time.perf_counter()
    count = 0
    try:
        with h5py.File(hdf5_path, "r", rdcc_nbytes=1024 * 1024) as h5:
            rgb = h5["rgb"]
            n = len(rgb)
            with writer_factory(staged, fps=float(fps)) as writer:
                for i in range(n):
                    if i % max(1, int(skip)) == 0 or i == n - 1:
                        writer.append_data(rgb[i])
                        count += 1
        publish_without_overwrite(staged, video_path)
    except Exception:
        # The complete HDF5 is deliberately preserved on video failure.
        raise
    return {"frames_encoded": count, "elapsed_s": time.perf_counter()-start,
            "video_path": str(video_path), "source_hdf5": str(hdf5_path)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Resume missing QA video from completed HDF5; no simulation")
    p.add_argument("--hdf5", type=Path, required=True)
    p.add_argument("--video", type=Path, required=True)
    p.add_argument("--fps", type=float, default=20)
    p.add_argument("--skip", type=int, default=1)
    args = p.parse_args()
    print(json.dumps(encode_video_from_hdf5(args.hdf5, args.video, args.fps, args.skip)))
