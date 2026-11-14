# Use the archived Linux EGL base image identified in the reproduction guide.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY . /opt/rpcl
RUN /opt/conda/bin/python -m venv --system-site-packages /opt/rpcl-venv \
 && /opt/rpcl-venv/bin/python -m pip install --no-build-isolation --no-deps /opt/rpcl
ENV PATH="/opt/rpcl-venv/bin:${PATH}" MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["/bin/bash", "/opt/rpcl/integration/direct_run.sh"]
