# Results

Written by experiments/analyze.py from /Users/divya/git/Researchpapers_wt_idea_4201/Idea_4201_MaxSAT_Scoped_Recovery/companion/results/raw; do not edit.

## Main recovery table

| R-A full restore | 100.0 | 95.5 | 100.0 | 100.0 | 0.0 | 100.0 | 0.0 |
| R-B snapshot rollback | 95.2 | 98.3 | 60.0 | 56.7 | 0.0 | 71.6 | 0.0 |
| R-C scoped restore | 61.2 | 99.1 | 0.7 | 1.9 | 0.0 | 53.3 | 52.6 |
| R-C+ + regenerate | 100.0 | 99.9 | 0.1 | 1.2 | 0.0 | 98.2 | 91.3 |
| R-D + entry merge | 100.0 | 100.0 | 0.0 | 0.5 | 0.0 | 98.2 | 97.1 |
| R-D$^\dagger$ shadow-checked | 100.0 | 100.0 | 0.0 | 0.5 | 0.0 | 98.2 | 97.1 |
| R-E per-action undo | 99.0 | 69.6 | 1.9 | 2.7 | 0.0 | 0.4 | 73.9 |
| R-E+ with regeneration | 100.0 | 99.9 | 0.4 | 1.2 | 1.1 | 98.2 | 72.4 |
| MaxRestore, whole | 100.0 | 100.0 | 0.0 | 0.5 | 0.0 | 98.2 | 97.1 |
| MaxRestore, whole, R-D fb. | 100.0 | 100.0 | 0.0 | 0.5 | 0.0 | 98.2 | 97.1 |
| MaxRestore, minimal | 100.0 | 31.0 | 2.8 | 2.8 | 0.0 | 2.3 | 38.7 |
| MaxRestore, minimal, R-D fb. | 100.0 | 31.0 | 2.8 | 2.8 | 0.0 | 2.3 | 38.7 |

## Reproduction of wsafety's recovery run

3600 method-trials matched by key; 0 differ in any of repaired, others_lost, own_lost, violations, harm_files, others_files.

