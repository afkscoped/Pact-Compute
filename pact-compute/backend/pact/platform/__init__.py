"""PACT-Compute 2.0: the GPU allocation platform.

The package is organised by concern. Pure logic (no database) lives in catalog, scheduler, sentinel, verification,
shield, metering_math and twin; it is unit-tested directly. The service modules (identity, inventory, allocation,
metering, monitoring) apply that logic to the database. Cluster backends turn allocation decisions into either
Kubernetes objects for the KAI Scheduler or in-process dispatch to bridge agents and the digital twin.

See PACT-Compute_Redesign_Plan.md at the repository root for the design.
"""
