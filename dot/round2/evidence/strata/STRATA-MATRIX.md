# Strata Qwen4 tiers

| Tier | Strata passes | Strata acc | llama.cpp passes | llama.cpp acc | Strata median/p95 s | llama.cpp median/p95 s | Strata reasoning chars / tokens | llama.cpp reasoning chars / tokens | Strata transport | llama.cpp transport |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| strata_q5kxl | 39/112 | 0.3482 | 38/112 | 0.3393 | 11.0/28.7 | 19.7/61.0 | 3442/1240 | 3461/1304 | 0 | 0 |
| strata_q6kxl | 39/112 | 0.3482 | 48/112 | 0.4286 | 12.3/34.5 | 22.9/63.8 | 3577/1363 | 3763/1353 | 0 | 0 |
| strata_q4kxl | 47/112 | 0.4196 | 42/112 | 0.375 | 11.1/33.8 | 15.3/56.3 | 4135/1358 | 3613/1325 | 0 | 0 |
| strata_iq3xxs | 42/112 | 0.375 | 46/112 | 0.4107 | 7.9/23.1 | 24.3/73.6 | 3293/1286 | 3535/1362 | 0 | 0 |
| strata_iq4xs | 46/112 | 0.4107 | 41/112 | 0.3661 | 7.1/19.5 | 12.3/29.0 | 3036/1162 | 3618/1304 | 0 | 0 |

## Per-product passes

| Tier | raw_only | raw_metadata | raw_semantic | star_semantic |
|---|---:|---:|---:|---:|
| strata_q5kxl | 10/28 | 9/28 | 13/28 | 7/28 |
| strata_q6kxl | 12/28 | 7/28 | 11/28 | 9/28 |
| strata_q4kxl | 11/28 | 14/28 | 11/28 | 11/28 |
| strata_iq3xxs | 12/28 | 12/28 | 10/28 | 8/28 |
| strata_iq4xs | 11/28 | 13/28 | 15/28 | 7/28 |
