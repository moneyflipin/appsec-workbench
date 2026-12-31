ARG SAST_PLATFORM=linux/amd64
FROM --platform=${SAST_PLATFORM} ubuntu:26.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 cppcheck clang-tools clang build-essential ca-certificates \
    autoconf automake libtool pkg-config proot busybox-static \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /project
CMD ["sleep", "infinity"]
