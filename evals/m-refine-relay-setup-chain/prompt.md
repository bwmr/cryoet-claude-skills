---
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
tags: [m-refine]
---

Set up M multi-particle refinement through Relay, starting from my RELION Refine 3D job and its Post-processing job in the same Relay space. The particles were extracted from two Import Warp metadata jobs whose XMLs I copied from another Relay project. Plan the chain up to the iteration-0 baseline and the first refinement round (with per-tilt weights), and say what you check before and after each step. Don't queue anything.
