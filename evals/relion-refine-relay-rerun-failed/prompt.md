---
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
tags: [relion-refine]
---

A Refine 3D job I created in Relay failed after 6 iterations with a GPU out-of-memory error, and queue_job now says "Job cannot be started". How do I run it again with fewer particles per GPU? Its downstream Post-processing job is still waiting.
