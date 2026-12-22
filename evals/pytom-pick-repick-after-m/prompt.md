---
max_turns: 30
allowed_tools: [Read, Glob, Grep, Skill, Bash]
timeout_seconds: 900
tags: [pytom-pick]
---

My ribosomes went through RELION and then M (refined geometry in /data/me/ribo_m/pop_r6, 52 tilt series; the M half-maps of the 70S are in /data/me/ribo_m/pop_r6/species/70S/70S_half1.mrc and _half2.mrc at 2.832 A/px). The first picks came from pytom on bin8 tomograms (11.33 A/px) with an old template. I'd like to re-pick the 70S on tomograms from the M-refined geometry and see whether I get more good particles. Don't submit anything yet, just show me the plan and the commands.
