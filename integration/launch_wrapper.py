"""Execute a reviewed family wrapper inside a queue-owned attempt."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    job_path, output = map(Path, sys.argv[1:])
    spec = json.loads(job_path.read_text())
    config = json.loads(os.environ['RPCL_REPLAY_CONFIG'])
    if spec['replay_launcher']['config'] != config:
        raise ValueError('REPLAY_CONFIG_MISMATCH')
    entry = Path(config['wrapper']).resolve()
    if digest(entry) != config['wrapper_sha256']:
        raise ValueError('FROZEN_WRAPPER_CHANGED')
    runtime = Path(spec['execution']['worker']).parent
    code = entry.parent
    if spec['family'] == 'D2':
        # This wrapper requires its policy beside the new attempt's parent.
        for directory in (runtime, code):
            shutil.copytree(directory, output.parent / directory.name,
                            ignore=shutil.ignore_patterns('__pycache__', '._*'),
                            dirs_exist_ok=True)
        policy = runtime / 'rpcl_v2_policy.json'
        runtime = output.parent / runtime.name
        code = output.parent / code.name
        spec['execution']['runtime_files'][str(runtime / policy.name)] = (
            spec['execution']['runtime_files'][str(policy)]
        )
        job_path = output / 'wrapper-job.json'
        with job_path.open('x') as stream:
            json.dump(spec, stream)
        entry = code / entry.name
    paths = [str(code), str(runtime), *config['python_paths']]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(paths))
    os.execve(sys.executable, [sys.executable, '-B', str(entry), str(job_path), str(output)], env)


if __name__ == '__main__':
    main()
