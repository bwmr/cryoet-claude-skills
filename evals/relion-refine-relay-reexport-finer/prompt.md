---
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
tags: [relion-refine]
---

My Relay 3D refinement (particles exported at 5.6 A/px, box 96, from two Extract particles jobs on two different tilt-series sets) came out at exactly 2x the pixel size after post-processing. The motion-corrected averages are unbinned at 1.4 A/px. Plan how to re-export finer and refine again through Relay - list the jobs, how each is wired and the key fields. Don't queue anything yet.
