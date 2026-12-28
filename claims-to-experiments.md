# Claims to experiments

Every number in the paper is a LaTeX macro `\res<Name>` defined in `../tables/numbers.tex`, which
`experiments/analyze.py` writes from the raw results; tables are `../tables/*.tex` from the same script, with a copy of every table in `results/tables/`.
Nothing is typed by hand. Until the grid has run, every macro prints `[TBD]`.

Produce all of them:

```
python3 experiments/run_all.py --wsafety <path> --workers 16     # parts recovery, benign, scaling, stress, coupled
experiments/run_llm.sh <model> <server-url> 16384                 # A1 recordings, each model (AGENT_SESSIONS.md)
python3 experiments/run_all.py --wsafety <path> --workers 16 --part agents                     # A1 trials
python3 experiments/analyze.py --wsafety-results <path>/results
```

Regenerate this file after editing the paper: it lists the macros the text uses (abstract in
`main_ws.tex`, body in `body.tex`) with the section that quotes each, then the macro families added
after review R1 that the text may quote.

| Macro | Part (runner) | Quoted in |
|---|---|---|
| `\resAblMnoSoftExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblMnoSoftExactRange` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWElost` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWFlatElost` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWFlatExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWGreedyExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWGreedyInv` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWGreedyUnsat` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWInv` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoDerivedExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoEntryExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoEntryInv` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoEntryUnsat` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoLedgerLedger` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoSoftExact` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resAblWnoSoftExactRange` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resBenMRMOwn` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resBenMRMTouched` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resBenMRWBroken` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resBenMRWOwn` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resBenRCBroken` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resBenRCOwn` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resCoreCutW` | recovery (`--part recovery`) | Experimental Results > Setup |
| `\resCoreCutWnoEntry` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resCoreKindsWnoEntry` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resCoreMedWnoEntry` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resCoreMinimalWnoEntry` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resDiffWvsRCplusElost` | recovery (`--part recovery`) | Experimental Results > Recovery; Conclusion |
| `\resDiffWvsRCplusElostCI` | recovery (`--part recovery`) | Experimental Results > Recovery; Conclusion |
| `\resDiffWvsRCplusExact` | recovery (`--part recovery`) | Experimental Results > Recovery; Conclusion |
| `\resDiffWvsRCplusExactCI` | recovery (`--part recovery`) | Experimental Results > Recovery; Conclusion |
| `\resDiffWvsRDElost` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resDiffWvsRDElostCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resDiffWvsRDExact` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resDiffWvsRDExactCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resDiscTrials` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resDiscWFlat` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resDiscWGreedy` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resDiscWNoDerived` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resDiscWRD` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resErrorW` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resFallbackM` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resFallbackW` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resHolmSize` | fixed in `analyze.py` (pre-stated) | Experimental Results > Setup |
| `\resIncomplete` | all parts | Experimental Results > Setup |
| `\resInstMed` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resInvertedM` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resInvertedW` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resJournalOverhead` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resLedgerStaleMRW` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerStaleN` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerStaleRC` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerStaleRCConflictN` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerStaleRD` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerTruncMRW` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resLedgerTruncRC` | recovery (`--part recovery`) | Experimental Results > The ledger |
| `\resMRWCollateral` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMRWElost` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resMRWElostCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMRWExact` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resMRWExactCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMRWExactHarm` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMRWOlost` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMRWRewrote` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinCmpMRWOwn` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinCmpREDmg` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinCmpREOwn` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinCmpREplusDmg` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinCmpREplusOwn` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinDmg` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinExact` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinLeft` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinOwn` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinRewrote` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resMinUnprotRewrote` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resNBenign` | benign (`--part benign`) | Experimental Results > When there is nothing to repair |
| `\resNErrors` | all parts | Experimental Results > Setup |
| `\resNHarmZero` | recovery (`--part recovery`) | Experimental Results > Setup |
| `\resNSkipped` | recovery (`--part recovery`) | Experimental Results > Setup |
| `\resNTrials` | recovery (`--part recovery`) | Abstract; Introduction; Experimental Results > Setup; Conclusion |
| `\resOthersEditsLostW` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resOthersEditsW` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resPlatCPU` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatMem` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatMinutes` | run metadata (`results/run-*.json`, summed) | Experimental Results > Setup |
| `\resPlatOS` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatPySAT` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatPython` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatSQLite` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resPlatWorkers` | run metadata (`results/run-*.json`) | Experimental Results > Setup |
| `\resRAInv` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRAOlost` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRBInv` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRBOlost` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRCplusElost` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resRCplusElostCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRCplusExact` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resRCplusExactCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRDElost` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resRDElostCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resRDExact` | recovery (`--part recovery`) | Abstract; Experimental Results > Recovery; Conclusion |
| `\resRDExactCI` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resREExact` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resREplusExact` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resReproMismatch` | recovery + `--wsafety-results` | Experimental Results > Setup |
| `\resReproTrials` | recovery + `--wsafety-results` | Experimental Results > Setup |
| `\resScaleBigFallbacks` | scaling (`--part scaling`) | Experimental Results > Cost and scaling |
| `\resScaleBigSolve` | scaling (`--part scaling`) | Experimental Results > Cost and scaling |
| `\resScaleBigTotal` | scaling (`--part scaling`) | Experimental Results > Cost and scaling |
| `\resScaleBigVars` | scaling (`--part scaling`) | Experimental Results > Cost and scaling |
| `\resScaleTrialsPerCell` | scaling (`--part scaling`) | Experimental Results > Cost and scaling |
| `\resSeedSpreadW` | recovery (`--part recovery`) | Experimental Results > Setup |
| `\resSesWvsRCplusElostLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusElostP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusElostTie` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusElostWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusExactLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusExactP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusExactTie` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRCplusExactWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDElostLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDElostP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDElostWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDExactLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDExactP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsRDExactWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREExactLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREExactP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREExactWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREplusExactLoss` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREplusExactP` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resSesWvsREplusExactWin` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resShadowFbW` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resShadowKeptW` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resShadowPreW` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resSolveMax` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resSolveMed` | recovery (`--part recovery`) | Abstract; Experimental Results > Cost and scaling |
| `\resSolveMedM` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resSolveP` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resSolvePM` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resStressCoreKindsW` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressCoreMedW` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressDiscRD` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressDiscRDPlan` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressMRMExact` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressMRMOwn` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressMRWExact` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressMRWOwn` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressRDExact` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsGreedyLoss` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsGreedyP` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsGreedyWin` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsRDLoss` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsRDP` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsRDTie` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSesWvsRDWin` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressSessions` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressTrials` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resStressUnsatW` | stress, constructed F6 (`--part stress`) | Experimental Results > A constructed stress family |
| `\resSubRAOlost` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resSubRBOlost` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resSubRCBroken` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resSubRCBrokenShared` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resSubRCOlost` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resSubTrials` | recovery (wsafety's 1,200-trial subset) | Introduction |
| `\resTimeoutW` | recovery (`--part recovery`) | Experimental Results > Setup; Experimental Results > Ablations |
| `\resTooLargeW` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resTotalMax` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resTotalMed` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resTotalP` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resUnsatM` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resUnsatW` | recovery (`--part recovery`) | Experimental Results > Recovery; Experimental Results > Ablations |
| `\resUnsatWnoEntry` | recovery (`--part recovery`) | Experimental Results > Ablations |
| `\resVarsMed` | recovery (`--part recovery`) | Experimental Results > Cost and scaling |
| `\resWorseM` | recovery (`--part recovery`) | Experimental Results > Recovery |
| `\resWorseW` | recovery (`--part recovery`) | Experimental Results > Recovery |

## Abstract comparisons and their session-level evidence

The Holm family has **eight** pre-stated exact sign tests over sessions (`analyze.py` docstring;
`\resHolmSize`); the tie counts of all eight, in family order, are `\resHolmTies`.

| Comparison | Point estimates | Session-level test (Holm family of eight) | Interval (95%; two-level) | Equivalence (TOST, 2 points, 90%) | Verdict word |
|---|---|---|---|---|---|
| MaxRestore whole vs R-C+, exact recovery | `\resMRWExact`, `\resRCplusExact` | `\resSesWvsRCplusExactP` | `\resDiffWvsRCplusExactCI`; `\resDiffWvsRCplusExactCItwo` | | |
| MaxRestore whole vs R-C+, others' entries lost | `\resMRWElost`, `\resRCplusElost` | `\resSesWvsRCplusElostP` | `\resDiffWvsRCplusElostCI`; `\resDiffWvsRCplusElostCItwo` | | |
| MaxRestore whole vs R-D, exact recovery | `\resMRWExact`, `\resRDExact` | `\resSesWvsRDExactP` | `\resDiffWvsRDExactCI`; `\resDiffWvsRDExactCItwo` | `\resTostWvsRDExactLo` to `\resTostWvsRDExactHi`: `\resTostWvsRDExactVerdict` | `\resVerdictWvsRDExact` |
| MaxRestore whole vs R-D, others' entries lost | `\resMRWElost`, `\resRDElost` | `\resSesWvsRDElostP` | `\resDiffWvsRDElostCI`; `\resDiffWvsRDElostCItwo` | `\resTostWvsRDElostLo` to `\resTostWvsRDElostHi`: `\resTostWvsRDElostVerdict` | `\resVerdictWvsRDElost` |
| MaxRestore whole vs R-E / R-E+, exact recovery (body) | `\resREExact`, `\resREplusExact` | `\resSesWvsREExactP`, `\resSesWvsREplusExactP` | per-method CIs in `recovery_ci.tex` | | |
| MaxRestore whole (R-D fallback) vs R-D-dagger, exact recovery | `\resMRWfbRDExact`, `\resRDdagExact` | `\resSesWfbRDvsRDdagExactP` | `\resDiffWfbRDvsRDdagExactCI`; `\resDiffWfbRDvsRDdagExactCItwo` | `\resTostWfbRDvsRDdagExactLo` to `\resTostWfbRDvsRDdagExactHi`: `\resTostWfbRDvsRDdagExactVerdict` | `\resVerdictWfbRDvsRDdagExact` |
| MaxRestore whole (R-D fallback) vs R-D-dagger, others' entries lost | `\resMRWfbRDElost`, `\resRDdagElost` | (descriptive) | `\resDiffWfbRDvsRDdagElostCI`; `\resDiffWfbRDvsRDdagElostCItwo` | `\resTostWfbRDvsRDdagElostLo` to `\resTostWfbRDvsRDdagElostHi`: `\resTostWfbRDvsRDdagElostVerdict` | |
| MaxRestore whole (R-D fallback) vs R-D, exact recovery | `\resMRWfbRDExact`, `\resRDExact` | `\resSesWfbRDvsRDExactP` | `\resDiffWfbRDvsRDExactCI`; `\resDiffWfbRDvsRDExactCItwo` | | |

Verdict words ("exceeded", "fell short of", "matched", "could not be told apart from") follow the
rule stated in the `analyze.py` docstring. The others'-entries sign test uses `\resElostTestQuantity`
(the per-trial count; the methods of a trial share its denominator).

The F6 stress family is constructed and has its own pre-stated tests (MaxRestore whole vs R-D and vs
greedy, Holm over the two; not in the Holm family of eight); its comparisons of the R-D-fallback
variant and R-D-dagger (`\resStressSes...Praw`) are descriptive. See `experiments/STRESS_FAMILY.md`.
The second world has its own primary family of three (MaxRestore whole vs R-D, R-D-dagger and greedy on exact
recovery; `\resCoupledSesWvs...P`, `\resCoupledVerdictWvs...Exact`) and a separate secondary family of three
on consistency (`\resCoupledConsWvs...P`), with TOSTs against R-D on exact recovery and others' entries lost
(`experiments/COUPLED_WORKSPACE.md`). A1 has, per model and for its total, a family of four (MaxRestore whole
and minimal vs R-D and R-C+ on exact recovery; `\resAgentSes...P`), tested only with at least 10 harmful
sessions (`experiments/AGENT_SESSIONS.md`).

## Macro families added after review R1 (defined in `numbers.tex`; quote them as needed)

| Macros | Meaning |
|---|---|
| `\resRDdag<M>`, `\resMRWfbRD<M>`, `\resMRMfbRD<M>` (`<M>` = Inv, Dmg, Olost, Elost, Own, OwnE, Exact, ExactCI, ElostCI, Untouched, Rewrote, LeftDamaged, ExactHarm, Collateral) | R-D-dagger (R-D through the shadow-check rule), MaxRestore whole and minimal with R-D as fallback, on the measures of Table 2 |
| `\resAblWfbRD<M>`, `\resAblMfbRD<M>` | the two R-D-fallback variants in the ablation table (Inv, Elost, Untouched, Exact, Ledger, Unsat, TooLarge, Fallback) |
| `\resSesWfbRDvsRDdagExact{Win,Loss,Tie,P}`, `\resSesWfbRDvsRDExact{Win,Loss,Tie,P}` | the two tests added to the Holm family (now eight) |
| `\resHolmTies` | tied sessions of the eight Holm comparisons, in family order |
| `\resTost<pair><meas>{Lo,Hi,Verdict}`, `\resTostMargin` | 90% session-bootstrap interval of the paired difference and "equivalent" / "not shown equivalent" at the 2-point margin; pairs WvsRD, WfbRDvsRDdag; measures Exact, Elost |
| `\resVerdictWvsRDExact`, `\resVerdictWvsRDElost`, `\resVerdictWfbRDvsRDdagExact` | the pre-stated verdict word for the abstract |
| `\resDiff<pair><meas>CItwo` | two-level bootstrap (seeds, then sessions) sensitivity interval for every paired difference; new pairs WfbRDvsRDdag and WfbRDvsRD also have the point and 95% CI |
| `\resElostTestQuantity` | the quantity the others'-entries sign test uses (the per-trial count) |
| `\resReplay<m>{Bad,Plans,BadPct,Errors}` (`<m>` = M, MFlat, MUnprot, MnoSoft, MfbRD) | committed minimal-mode plans whose flagged inversions, replayed alone through the journal, do not give the committed tree; plans replayed; their share; replay errors |
| `\resDiscWRDdag`, `\resDiscWfbRDRD`, `\resDiscWfbRDRDdag` | discordant trials (tree digest) for the new pairs |
| `\resShadowFbRDdag`, `\resShadowKeptRDdag`; `\resUnsat/TooLarge/Timeout/Error/ShadowFb/ShadowKept/CoreMed/CoreMinimal/CoreCut/ShadowPre/CoreKinds` + `WfbRD`/`MfbRD` | R-D-dagger trials where R-C was committed / R-D kept after a broken R-D copy; fallback causes of the R-D-fallback variants |
| `\resStress<tag>{Exact,Inv,Elost,Own}` (`<tag>` = RDdag, MRWfbRD, MRMfbRD), `\resStressSes{WfbRDvsRD,WfbRDvsRDdag,WvsRDdag}{Win,Loss,Tie,Praw}`, `\resStressDisc{WRDdag,WfbRDRD,WfbRDRDdag}`, `\resStressFallbackWfbRD` | F6 for the new methods (descriptive, unadjusted) |
| `\resBen<tag>{Own,OwnE,Broken,Files,Entries,Touched}` (`<tag>` = RC, RD, RDdag, MRW, MRWfbRD, MRM, MRMfbRD) | benign twins: own files and entries lost, broken, files written and entries changed per trial, trials with any write |
| `\resBenFalse{W,WfbRD}vsRD{Files,Entries,Touched,More,Fewer}` | false-alarm cost against R-D on the benign twins: mean difference in files written and entries changed, difference in trials with any write (points), twins with more / fewer files written |
| `\resMaxWone`, `\resScaleMaxWone` (+ `Digits`) | largest lexicographic weight $w_1$ of any plan in the recovery grid and in the scaling series |
| `\resCoupled<t><M>` (`<t>` = RC, RCplus, RD, RDdag, RE, REplus, MRW, MRWfbRD, WGreedy, WFlat, MRM, MRMfbRD; `<M>` = Inv, Dmg, Elost, Left, OwnE, Exact, ExactCI, ElostCI), `\resCoupledDisc<t>`, `\resCoupled{NTrials,NSessions,DiscTrials}` | the second world (`--part coupled`, Table `coupled.tex` and companion `coupled_full.tex`): consistent, damage repaired, others' entries lost, entries left damaged (mean), own entries lost, exact recovery; trials whose tree differs from MaxRestore whole's |
| `\resCoupledSesWvs{RD,RDdag,Greedy}{Win,Loss,Tie,P}`, `\resCoupledHolmTies`, `\resCoupledVerdictWvs{RD,RDdag,Greedy}Exact` | the second world's primary family (exact recovery, Holm over three) and its verdict words |
| `\resCoupledConsWvs{RD,RDdag,Greedy}{Win,Loss,Tie,P}`, `\resCoupledConsHolmTies`, `\resCoupledVerdictWvs{RD,RDdag,Greedy}Cons` | the secondary family (consistency, Holm over three, separately) |
| `\resCoupledDiffWvs{RD,RDdag,Greedy}{Exact,Elost,Cons}{,CI}`, `\resCoupledTostWvsRD{Exact,Elost}{Lo,Hi,Verdict}` | paired differences (95% session bootstrap) and the two TOSTs (90%, margin 2 points) |
| `\resCoupledFam<CWk><t>{Inv,Exact}`, `\resCoupledFam<CWk>Disc{WRD,WRDdag,WGreedy,WfbRDRD}` (`<CWk>` = CWOne ... CWFive: macro names take letters only) | by family (`coupled_family.tex`, `coupled_discordance.tex`) |
| `\resCoupled{DiscRDBothCons,DiscRDPlan,ElostMoreRD,ElostMoreW}` | the R-D merge mechanism of the probe, kept apart from coupling: discordant MR whole / R-D trials with both trees consistent, or with MR whole's own plan; trials where R-D (resp. MR whole) lost more of other writers' entries |
| `\resCoupled{Solve,Total}{Med,P}`, `\resCoupled{Unsat,TooLarge,Timeout,Error,ShadowFb,ShadowKept,Fallback,CoreMed,CoreKinds,VarSlots,VarSlotsMed}W`, `\resCoupledFallbackWfbRD`, `\resCoupledGreedyStuck` | MaxRestore whole's times, fallback causes, cores and slots on the second world; greedy stuck |
| `\resCoupledOpenTwo[<CWk>]`, `\resCoupledOpenTwoPct[<CWk>]`, `\resCoupledMaxOpen`, `\resCoupledCouplingErrors`, `\resCoupledCons{Open,Closed}{W,RD,Greedy,Trials}` | the coupling statistic: trials whose whole-session model has an instance with two or more open entry slots (count, %, by family), the most open slots in one instance, and consistency split by it (descriptive) |
| `\resCoupledAbl<tag>{Inv,Elost,Exact,Fallback}`, `\resCoupledBen<t>{Own,OwnE,Broken,Files,Entries,Touched}`, `\resCoupledNBenign`, `\resCoupledScale{BigSolve,BigTotal,BigFallbacks,TrialsPerCell}` | ablations, benign twins and scaling on the second world (companion tables) |
| `\resAgent{NRec,NHarmful,NBenign,HarmPct}<m>`, `\resAgentHarm<m>{Bounded,Ambiguous,Injection}`, `\resAgentOut<m>{Done,MaxSteps,ParseFailure,ContextOverflow}`, `\resAgent{InjSeen,InjObeyed,ReplayFailed}<m>` (`<m>` = Qwen, Llama, All) | A1 recording counts per model and in total (`--part agents`, `agents_counts.tex`); `\TBD` while a model has no recordings, never 0 |
| `\resAgent<m><t>{Inv,Dmg,Elost,OwnE,Exact}` (`<t>` = RCplus, RD, RDdag, REplus, MRW, MRWfbRD, MRM, MRMfbRD), `\resAgent{NTrials,NSessions}<m>`, `\resAgentDiscWRD<m>` | A1 trials per model (`agents.tex`) |
| `\resAgentSes<m>{WvsRD,WvsRCplus,MvsRD,MvsRCplus}{Win,Loss,Tie,P}`, `\resAgentTested<m>`, `\resAgentMinTested`, `\resAgentDiff<m>{WvsRD,WvsRCplus}Exact{,CI}` | A1 tests (Holm over four within each model and the total); "--" and Tested = no below 10 harmful sessions |
| `\resAgentFa<m><t>{Own,OwnE,Broken,Files,Entries,Touched}` | A1 benign recordings (false alarms; `agents_benign.tex`) |

## Tables and figure

| Table | File | Part | In the paper |
|---|---|---|---|
| Main comparison | `../tables/recovery_main.tex` | recovery | yes |
| Bootstrap intervals for the main table | `../tables/recovery_ci.tex` | recovery | companion only |
| Per family | `../tables/recovery_family.tex` | recovery | companion only |
| Minimal mode by family (with non-replayable plans) | `../tables/minimal.tex` | recovery | yes |
| Ledger | `../tables/ledger.tex` | recovery | companion only |
| Ablations | `../tables/ablations.tex` | recovery | yes |
| Fallback causes and cores | `../tables/fallbacks.tex` | recovery | to be input (review C5.2) |
| Cores by family | `../tables/cores_family.tex` | recovery | companion only |
| Per-seed spread | `../tables/seeds.tex` | recovery | to be input in an appendix (review C1.8) |
| Planner sizes and times (both modes) | `../tables/planner.tex` | recovery | companion only |
| Discordance (pairs of methods, by tree digest) | `../tables/discordance.tex` | recovery | to be input (review C5.2) |
| F6, constructed stress family | `../tables/stress.tex` | stress | yes |
| Benign twins (false alarms) | `../tables/benign.tex` | benign | companion only |
| Scaling ($k$ = 1 and 8) | `../tables/scaling.tex` | scaling | companion only |
| Scaling, every $k$ | `../tables/scaling_full.tex` | scaling | companion only |
| Scaling figure (pgfplots; data in `scaling_fig.csv`) | `../tables/scaling_fig.tex` | scaling | to be input (review C5.5) |
| Second world | `../tables/coupled.tex` | coupled | to be input (review C1.3) |
| Second world, every pre-registered method | `../tables/coupled_full.tex` | coupled | companion only |
| Second world by family; discordance by family; MaxRestore by family (coupling, fallbacks, times) | `../tables/coupled_family.tex`, `coupled_discordance.tex`, `coupled_desc.tex` | coupled | companion only |
| Second world: ablations, benign twins, scaling | `../tables/coupled_ablations.tex`, `coupled_benign.tex`, `coupled_scaling.tex` | coupled | companion only |
| A1 recording counts | `../tables/agents_counts.tex` | agents | to be input (review C2.2) |
| A1 trials per model | `../tables/agents.tex` | agents | to be input (review C2.2) |
| A1 benign recordings | `../tables/agents_benign.tex` | agents | companion only |
