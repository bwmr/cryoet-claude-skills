---
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill]
tags: [m-refine]
---

I'm running M rounds through Relay with magnification refinement on (data from microscope KriosA, nominal 1.06 A/px). Every round the MagnificationCorrection diagonal grows by about 0.15% and has not stopped after 10 rounds; my own FSC barely moves, but the cross-FSC against an EMDB map keeps rising. Should I keep going?
