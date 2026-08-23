# Morpheus Wire cloud-agent base image.
# System packages mirror the production Dockerfile (ffmpeg, cairo SVG raster,
# fonts) plus Node 22 for the studio frontend toolchain.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl git gnupg \
        python3 python3-pip python3-venv \
        ffmpeg \
        fonts-liberation fonts-dejavu-core fonts-noto-core \
        libcairo2 \
    && rm -rf /var/lib/apt/lists/*

# Node 22 — matches CI and apps/morpheus-studio engines.
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*
