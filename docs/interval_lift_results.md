# Walk-forward interval lift test

Random-walk point forecast held fixed. Expanding window, step 21, 30-day embargo, OOS 2020–2026. Soybeans and historical curve slope are not in this test.

The served interval is the CQR 10/90 band recentered on a zero return. `pinball_tail_mean` is the average of pinball at q10 and q90. `pinball_q50` and `RMSE_q50` describe the unserved median and are not gates.

Promotion gate: `pinball_tail_mean` strictly improves, Winkler does not worsen, marginal coverage is in [0.78, 0.84], and worst-regime coverage drops by at most 0.03.

## Tuning pass

Pre-specified variants on the cross-market + EIA set, plus the 8-feature baseline. Tail regularization changes only the q10 and q90 trees. Vol-scaled CQR divides conformity scores by `max(vol_21, 0.05)`. Recency CQR uses a 63-day half-life inside the calibration window. `mm_z_252` is a causal 252-day z-score of the Friday-lagged managed-money net.

| Variant | Features | Tail pinball | q10 | q90 | q50 | Winkler | Width | Coverage | Worst regime | RMSE RW | RMSE q50 | Gate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 8 | 0.01836 | 0.01928 | 0.01744 | 0.03908 | 0.36723 | 0.2491 | 0.774 | burst_spr23 0.345 | 0.0962 | 0.0997 | baseline |
| combo | 16 | 0.01801 | 0.01866 | 0.01736 | 0.04136 | 0.36015 | 0.2499 | 0.787 | burst_spr23 0.364 | 0.0962 | 0.1061 | pass |
| combo_reg_shallow | 16 | 0.01806 | 0.01868 | 0.01744 | 0.04140 | 0.36119 | 0.2482 | 0.776 | burst_spr23 0.364 | 0.0962 | 0.1062 | no |
| combo_reg_strong | 16 | 0.01818 | 0.01862 | 0.01775 | 0.04139 | 0.36369 | 0.2486 | 0.779 | burst_spr23 0.364 | 0.0962 | 0.1062 | no |
| combo_linear | 16 | 0.01942 | 0.01908 | 0.01976 | 0.05871 | 0.38844 | 0.2682 | 0.746 | burst_spr21 0.415 | 0.0962 | 0.3004 | no |
| combo_vol_cqr | 16 | 0.01841 | 0.01869 | 0.01813 | 0.04136 | 0.36821 | 0.2611 | 0.798 | burst_spr23 0.527 | 0.0962 | 0.1061 | no |
| combo_recency_cqr | 16 | 0.01819 | 0.01906 | 0.01733 | 0.04136 | 0.36387 | 0.2475 | 0.771 | burst_spr23 0.345 | 0.0962 | 0.1061 | no |
| combo_vol_recency_cqr | 16 | 0.01846 | 0.01864 | 0.01827 | 0.04136 | 0.36917 | 0.2637 | 0.785 | burst_spr23 0.527 | 0.0962 | 0.1061 | no |
| combo_mm_z | 17 | 0.01809 | 0.01924 | 0.01693 | 0.04197 | 0.36170 | 0.2470 | 0.790 | burst_spr23 0.382 | 0.0962 | 0.1079 | pass |
| combo_vol_ratio | 17 | 0.01793 | 0.01893 | 0.01694 | 0.04154 | 0.35861 | 0.2496 | 0.782 | burst_spr23 0.400 | 0.0962 | 0.1070 | pass |
| combo_mm_z_vol_ratio | 18 | 0.01809 | 0.01927 | 0.01692 | 0.04231 | 0.36186 | 0.2474 | 0.792 | burst_spr23 0.418 | 0.0962 | 0.1082 | pass |

| Variant | Tail pinball | Winkler | Coverage | Worst regime | Passed |
|---|---|---|---|---|---|
| combo | yes | ok | ok | ok | yes |
| combo_reg_shallow | yes | ok | outside 78–84% | ok | no |
| combo_reg_strong | yes | ok | outside 78–84% | ok | no |
| combo_linear | no | worse | outside 78–84% | ok | no |
| combo_vol_cqr | no | worse | ok | ok | no |
| combo_recency_cqr | yes | ok | outside 78–84% | ok | no |
| combo_vol_recency_cqr | no | worse | ok | ok | no |
| combo_mm_z | yes | ok | ok | ok | yes |
| combo_vol_ratio | yes | ok | ok | ok | yes |
| combo_mm_z_vol_ratio | yes | ok | ok | ok | yes |

Promoted challenger: combo_vol_ratio.

`combo_vol_ratio` is the cross-market + EIA set plus `vol_ratio_5_63`. Among the variants that cleared the served-interval gate, it has the lowest Winkler (0.35861) and the lowest tail pinball (0.01793). Average width stays 0.2496, next to the baseline width of 0.2491. Tighter tail trees, the linear quantile benchmark, and both CQR rescalings missed the gate. Adding the managed-money z-score as well did not beat `vol_ratio_5_63` alone.

## First screen (feature blocks, same walk-forward)

These rows are the earlier block screen. Tail pinball is computed from the stored q10 and q90 pinball. The old gate averaged in q50 and did not promote.

| Variant | Tail pinball | q10 | q90 | q50 | Winkler | Width | Coverage | Worst regime |
|---|---|---|---|---|---|---|---|---|
| baseline | 0.01836 | 0.01928 | 0.01744 | 0.03908 | 0.36723 | 0.2491 | 0.774 | burst_spr23 0.345 |
| vol | 0.01950 | 0.02073 | 0.01827 | 0.04096 | 0.39003 | 0.2577 | 0.768 | burst_spr23 0.291 |
| cross | 0.01824 | 0.01879 | 0.01770 | 0.03930 | 0.36486 | 0.2524 | 0.769 | burst_spr23 0.327 |
| cot | 0.01860 | 0.02000 | 0.01721 | 0.04414 | 0.37208 | 0.2594 | 0.762 | burst_spr21 0.431 |
| eia | 0.01809 | 0.01861 | 0.01757 | 0.04130 | 0.36172 | 0.2450 | 0.780 | burst_spr23 0.418 |
| combo | 0.01801 | 0.01866 | 0.01736 | 0.04136 | 0.36015 | 0.2499 | 0.787 | burst_spr23 0.364 |

