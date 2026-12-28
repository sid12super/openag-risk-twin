# Walk-forward interval lift test

Random-walk point forecast held fixed. Expanding window, step 21, 30-day embargo, OOS 2020–2026. Soybeans and historical curve slope are not in this test. Pinball q50 is the quantile model's median; the served point remains the random walk, so RMSE of the point is identical across variants.

| Variant | Features | Pinball mean | Pinball q10 | Pinball q50 | Pinball q90 | Winkler | Width | Coverage | Worst regime | RMSE RW | RMSE q50 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | 8 | 0.02527 | 0.01928 | 0.03908 | 0.01744 | 0.36723 | 0.2491 | 0.774 | burst_spr23 0.345 | 0.0962 | 0.0997 |
| vol | 14 | 0.02665 | 0.02073 | 0.04096 | 0.01827 | 0.39003 | 0.2577 | 0.768 | burst_spr23 0.291 | 0.0962 | 0.1019 |
| cross | 12 | 0.02526 | 0.01879 | 0.03930 | 0.01770 | 0.36486 | 0.2524 | 0.769 | burst_spr23 0.327 | 0.0962 | 0.1005 |
| cot | 12 | 0.02711 | 0.02000 | 0.04414 | 0.01721 | 0.37208 | 0.2594 | 0.762 | burst_spr21 0.431 | 0.0962 | 0.1107 |
| eia | 12 | 0.02582 | 0.01861 | 0.04130 | 0.01757 | 0.36172 | 0.2450 | 0.780 | burst_spr23 0.418 | 0.0962 | 0.1072 |
| combo | 16 | 0.02579 | 0.01866 | 0.04136 | 0.01736 | 0.36015 | 0.2499 | 0.787 | burst_spr23 0.364 | 0.0962 | 0.1061 |

Improving blocks (pinball or Winkler vs baseline): ['cross', 'eia'].
Promoted challenger: none — live 8-feature model stays in production.

Promotion gate: pinball mean improves, Winkler does not worsen, marginal coverage in [0.78, 0.84], worst-regime coverage drop ≤ 0.03. Point RMSE is reported and is not a gate.

| Variant | Pinball | Winkler | Coverage | Worst regime | Passed |
|---|---|---|---|---|---|
| vol | no | worse | outside 78–84% | worse | no |
| cross | yes | ok | outside 78–84% | ok | no |
| cot | no | worse | outside 78–84% | ok | no |
| eia | no | ok | outside 78–84% | ok | no |
| combo | no | ok | ok | ok | no |

No challenger cleared every condition. Cross improved pinball and Winkler by a small amount but marginal coverage stayed at 76.9%. EIA and the cross+EIA combination improved Winkler and worst-regime coverage, and the combination landed inside the coverage band (78.7%), but both worsened pinball. The live interval stays the 8-feature vanilla model.
