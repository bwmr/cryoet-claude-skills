# Eval baseline

`claude plugin eval . --runs 1 --ablation none --scaffold --trust-plugin --no-publish -j 4 --judge-model sonnet`
Mode: read-only tools (no Bash), generic fixture config (evals/_fixtures), no cluster data. Tests routing and the
quality of the advice/plan; execution is covered by tools/lint.py and the end-to-end test.

| date | commit | skill fired | behaviours passed | cost |
|---|---|---|---|---|
| 2026-11-21 | 652f1b2 | 33/33 | 129/150 (86%) | $10.45 |
| 2026-12-07 | 8070aac | 40/40 | 149/178 (84%); the 34 older cases 132/154 (86%) | $16.83 |

Per skill: relion-refine 23/23, warptools-preprocess 24/27, cryoet-workflow 12/14, tomodrgn-run 17/19,
m-refine 17/21, teamtomo-preprocess 21/26, chimerax-figures 15/20. Single run per case: expect +-5% noise.
After this run: teamtomo stop rule narrowed (hand-off/status don't need TeamTomo installed).

Edit rubrics in `graders/criteria.md.src`, then `python3 tools/split_rubrics.py`. Fixture config:
`evals/_fixtures/config-generic.sh`, then `tools/make_eval_scaffolds.sh`.

2026-12-07 (0.2.0, Relay backend + PIXEL_CALIBRATION): per skill cryoet-workflow 18/21, warptools-preprocess 24/30,
relion-refine 27/32, m-refine 27/30, tomodrgn-run 17/19, teamtomo-preprocess 24/26, chimerax-figures 12/20 (15/20 before;
skill unchanged, single-run noise). The 6 new cases (4 *-relay-*, 2 *calibrat*) scored 17/24; after fixing their fixture
(neutral scope names, two scopes calibrated at the same nominal pixel) and one prompt, a re-run at 0bb0416 gave 15/24
($2.50) with items flipping between runs. Several new criteria bundle 2-3 behaviours: split them into single items and use
--runs 3 before reading a single number.
