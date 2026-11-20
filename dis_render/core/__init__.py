"""Core logic without UI.

Modules (planned per docs/DESIGN.md §12; only the implemented ones exist):
    config     load defaults.toml + user overrides
    importer   STEP import via the STEP Importer extension
    catalog    read the product catalog (Excel)            – todo
    project    project folders and file names              – todo
    placement  normalisation and per-camera framing        – todo
    materials  rule-based material assignment              – todo
    render     GPU setup, render queue, background process – todo
    sidecar    per-product JSON (materials, overrides)     – todo
"""
