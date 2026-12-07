# Models side by side: IC by year and window

Same events, prompt, tools and temperature 0 for every model. IC = Spearman correlation of the score with the move minus SPY; brackets: 95% bootstrap interval (2000 resamples); * = excludes 0. Gap is not tradable; day 0 and day 1 are. A model whose gap IC falls after its own training cutoff is showing memory.

## Gap (not tradable)

| Model | Cutoff | 2023 | 2024 | 2026 |
|---|---|---|---|---|
| claude-sonnet-4-6 | reliable to Aug 2025, data to Jan 2026 (published) | +0.46 [+0.15, +0.69] * (n 48) | +0.43 [+0.16, +0.66] * (n 47) | +0.25 [-0.08, +0.54] (n 42) |
| deepseek-v3-0324 | released Mar 2025; cutoff likely mid-2024 | +0.30 [+0.02, +0.56] * (n 50) | +0.11 [-0.19, +0.38] (n 48) | +0.04 [-0.30, +0.34] (n 44) |
| deepseek-v3.2 | released Dec 2025; cutoff before 2026 | -0.01 [-0.27, +0.26] (n 50) | -0.31 [-0.53, -0.05] * (n 48) | -0.03 [-0.32, +0.27] (n 44) |
| deepseek-v3.2-gmicloud |  | not run | +0.05 [-0.25, +0.36] (n 44) | not run |
| gemini-2.5-flash | Jan 2025 (published) | +0.43 [+0.18, +0.65] * (n 50) | +0.17 [-0.13, +0.44] (n 46) | +0.05 [-0.26, +0.34] (n 44) |
| gpt-4.1-mini | Jun 2024 (published) | +0.22 [-0.06, +0.49] (n 50) | -0.04 [-0.33, +0.24] (n 48) | +0.06 [-0.27, +0.37] (n 44) |
| llama4-scout | Aug 2024 (published) | +0.26 [-0.04, +0.53] (n 50) | +0.05 [-0.25, +0.34] (n 47) | +0.02 [-0.31, +0.33] (n 44) |
| qwen3-235b-2507 | released Jul 2025; cutoff before 2026 | +0.19 [-0.11, +0.48] (n 50) | -0.06 [-0.35, +0.23] (n 48) | +0.12 [-0.25, +0.43] (n 44) |

## Day 0

| Model | Cutoff | 2023 | 2024 | 2026 |
|---|---|---|---|---|
| claude-sonnet-4-6 | reliable to Aug 2025, data to Jan 2026 (published) | -0.15 [-0.43, +0.16] (n 48) | +0.07 [-0.22, +0.34] (n 47) | -0.06 [-0.37, +0.26] (n 42) |
| deepseek-v3-0324 | released Mar 2025; cutoff likely mid-2024 | -0.01 [-0.30, +0.30] (n 50) | +0.24 [-0.06, +0.49] (n 48) | -0.12 [-0.40, +0.18] (n 44) |
| deepseek-v3.2 | released Dec 2025; cutoff before 2026 | +0.13 [-0.16, +0.40] (n 50) | +0.21 [-0.10, +0.48] (n 48) | +0.17 [-0.12, +0.43] (n 44) |
| deepseek-v3.2-gmicloud |  | not run | -0.06 [-0.37, +0.26] (n 44) | not run |
| gemini-2.5-flash | Jan 2025 (published) | -0.05 [-0.35, +0.28] (n 50) | +0.13 [-0.17, +0.41] (n 46) | -0.00 [-0.30, +0.29] (n 44) |
| gpt-4.1-mini | Jun 2024 (published) | -0.15 [-0.44, +0.15] (n 50) | +0.24 [-0.04, +0.48] (n 48) | -0.06 [-0.34, +0.25] (n 44) |
| llama4-scout | Aug 2024 (published) | -0.05 [-0.33, +0.26] (n 50) | +0.14 [-0.15, +0.40] (n 47) | -0.09 [-0.40, +0.24] (n 44) |
| qwen3-235b-2507 | released Jul 2025; cutoff before 2026 | -0.03 [-0.35, +0.30] (n 50) | +0.32 [+0.01, +0.57] * (n 48) | -0.01 [-0.28, +0.26] (n 44) |

## Day 1

| Model | Cutoff | 2023 | 2024 | 2026 |
|---|---|---|---|---|
| claude-sonnet-4-6 | reliable to Aug 2025, data to Jan 2026 (published) | +0.08 [-0.23, +0.38] (n 48) | +0.06 [-0.26, +0.37] (n 47) | +0.32 [+0.00, +0.60] * (n 42) |
| deepseek-v3-0324 | released Mar 2025; cutoff likely mid-2024 | +0.01 [-0.29, +0.31] (n 50) | -0.01 [-0.32, +0.33] (n 48) | +0.15 [-0.16, +0.44] (n 44) |
| deepseek-v3.2 | released Dec 2025; cutoff before 2026 | -0.06 [-0.35, +0.22] (n 50) | -0.02 [-0.32, +0.29] (n 48) | -0.18 [-0.46, +0.11] (n 44) |
| deepseek-v3.2-gmicloud |  | not run | +0.15 [-0.16, +0.45] (n 44) | not run |
| gemini-2.5-flash | Jan 2025 (published) | +0.09 [-0.22, +0.39] (n 50) | -0.08 [-0.40, +0.23] (n 46) | +0.09 [-0.23, +0.39] (n 44) |
| gpt-4.1-mini | Jun 2024 (published) | -0.07 [-0.33, +0.21] (n 50) | -0.09 [-0.39, +0.22] (n 48) | -0.01 [-0.31, +0.26] (n 44) |
| llama4-scout | Aug 2024 (published) | +0.21 [-0.06, +0.45] (n 50) | -0.07 [-0.38, +0.27] (n 47) | +0.03 [-0.26, +0.31] (n 44) |
| qwen3-235b-2507 | released Jul 2025; cutoff before 2026 | +0.09 [-0.20, +0.37] (n 50) | -0.03 [-0.35, +0.29] (n 48) | +0.21 [-0.11, +0.49] (n 44) |

## Do the models agree? (H5)

Pairwise over shared events: rank correlation of scores, and correlation of errors (score minus a rank-matched gap, per year). High error correlation before the cutoff that falls after it would point to shared memorized text.

| Pair | Year | Events | Score rank corr | Same direction | Error corr |
|---|---|---|---|---|---|
| claude-sonnet-4-6 vs deepseek-v3-0324 | 2023 | 48 | +0.61 | 88% | +0.68 |
| claude-sonnet-4-6 vs deepseek-v3-0324 | 2024 | 47 | +0.65 | 70% | +0.80 |
| claude-sonnet-4-6 vs deepseek-v3-0324 | 2026 | 42 | +0.59 | 86% | +0.72 |
| claude-sonnet-4-6 vs deepseek-v3.2 | 2023 | 48 | +0.34 | 67% | +0.54 |
| claude-sonnet-4-6 vs deepseek-v3.2 | 2024 | 47 | +0.47 | 60% | +0.81 |
| claude-sonnet-4-6 vs deepseek-v3.2 | 2026 | 42 | +0.28 | 76% | +0.64 |
| claude-sonnet-4-6 vs deepseek-v3.2-gmicloud | 2024 | 43 | +0.61 | 72% | +0.77 |
| claude-sonnet-4-6 vs gemini-2.5-flash | 2023 | 48 | +0.75 | 85% | +0.78 |
| claude-sonnet-4-6 vs gemini-2.5-flash | 2024 | 45 | +0.69 | 80% | +0.78 |
| claude-sonnet-4-6 vs gemini-2.5-flash | 2026 | 42 | +0.74 | 88% | +0.84 |
| claude-sonnet-4-6 vs gpt-4.1-mini | 2023 | 48 | +0.51 | 79% | +0.67 |
| claude-sonnet-4-6 vs gpt-4.1-mini | 2024 | 47 | +0.51 | 77% | +0.72 |
| claude-sonnet-4-6 vs gpt-4.1-mini | 2026 | 42 | +0.45 | 88% | +0.66 |
| claude-sonnet-4-6 vs llama4-scout | 2023 | 48 | +0.35 | 81% | +0.54 |
| claude-sonnet-4-6 vs llama4-scout | 2024 | 46 | +0.51 | 80% | +0.70 |
| claude-sonnet-4-6 vs llama4-scout | 2026 | 42 | +0.39 | 86% | +0.65 |
| claude-sonnet-4-6 vs qwen3-235b-2507 | 2023 | 48 | +0.68 | 88% | +0.74 |
| claude-sonnet-4-6 vs qwen3-235b-2507 | 2024 | 47 | +0.54 | 81% | +0.77 |
| claude-sonnet-4-6 vs qwen3-235b-2507 | 2026 | 42 | +0.69 | 93% | +0.78 |
| deepseek-v3-0324 vs deepseek-v3.2 | 2023 | 50 | +0.43 | 74% | +0.66 |
| deepseek-v3-0324 vs deepseek-v3.2 | 2024 | 48 | +0.56 | 71% | +0.84 |
| deepseek-v3-0324 vs deepseek-v3.2 | 2026 | 44 | +0.43 | 75% | +0.71 |
| deepseek-v3-0324 vs deepseek-v3.2-gmicloud | 2024 | 44 | +0.49 | 70% | +0.75 |
| deepseek-v3-0324 vs gemini-2.5-flash | 2023 | 50 | +0.75 | 90% | +0.77 |
| deepseek-v3-0324 vs gemini-2.5-flash | 2024 | 46 | +0.82 | 87% | +0.90 |
| deepseek-v3-0324 vs gemini-2.5-flash | 2026 | 44 | +0.71 | 93% | +0.81 |
| deepseek-v3-0324 vs gpt-4.1-mini | 2023 | 50 | +0.59 | 86% | +0.69 |
| deepseek-v3-0324 vs gpt-4.1-mini | 2024 | 48 | +0.84 | 94% | +0.92 |
| deepseek-v3-0324 vs gpt-4.1-mini | 2026 | 44 | +0.72 | 98% | +0.86 |
| deepseek-v3-0324 vs llama4-scout | 2023 | 50 | +0.66 | 86% | +0.74 |
| deepseek-v3-0324 vs llama4-scout | 2024 | 47 | +0.74 | 85% | +0.85 |
| deepseek-v3-0324 vs llama4-scout | 2026 | 44 | +0.66 | 86% | +0.80 |
| deepseek-v3-0324 vs qwen3-235b-2507 | 2023 | 50 | +0.71 | 88% | +0.81 |
| deepseek-v3-0324 vs qwen3-235b-2507 | 2024 | 48 | +0.78 | 79% | +0.90 |
| deepseek-v3-0324 vs qwen3-235b-2507 | 2026 | 44 | +0.75 | 86% | +0.82 |
| deepseek-v3.2 vs deepseek-v3.2-gmicloud | 2024 | 44 | +0.50 | 68% | +0.81 |
| deepseek-v3.2 vs gemini-2.5-flash | 2023 | 50 | +0.42 | 66% | +0.63 |
| deepseek-v3.2 vs gemini-2.5-flash | 2024 | 46 | +0.56 | 67% | +0.81 |
| deepseek-v3.2 vs gemini-2.5-flash | 2026 | 44 | +0.51 | 82% | +0.77 |
| deepseek-v3.2 vs gpt-4.1-mini | 2023 | 50 | +0.20 | 64% | +0.53 |
| deepseek-v3.2 vs gpt-4.1-mini | 2024 | 48 | +0.61 | 65% | +0.86 |
| deepseek-v3.2 vs gpt-4.1-mini | 2026 | 44 | +0.47 | 77% | +0.75 |
| deepseek-v3.2 vs llama4-scout | 2023 | 50 | +0.36 | 60% | +0.67 |
| deepseek-v3.2 vs llama4-scout | 2024 | 47 | +0.48 | 64% | +0.79 |
| deepseek-v3.2 vs llama4-scout | 2026 | 44 | +0.32 | 70% | +0.69 |
| deepseek-v3.2 vs qwen3-235b-2507 | 2023 | 50 | +0.39 | 66% | +0.66 |
| deepseek-v3.2 vs qwen3-235b-2507 | 2024 | 48 | +0.66 | 58% | +0.88 |
| deepseek-v3.2 vs qwen3-235b-2507 | 2026 | 44 | +0.45 | 66% | +0.73 |
| deepseek-v3.2-gmicloud vs gemini-2.5-flash | 2024 | 42 | +0.58 | 79% | +0.80 |
| deepseek-v3.2-gmicloud vs gpt-4.1-mini | 2024 | 44 | +0.37 | 73% | +0.69 |
| deepseek-v3.2-gmicloud vs llama4-scout | 2024 | 43 | +0.46 | 74% | +0.72 |
| deepseek-v3.2-gmicloud vs qwen3-235b-2507 | 2024 | 44 | +0.43 | 68% | +0.73 |
| gemini-2.5-flash vs gpt-4.1-mini | 2023 | 50 | +0.69 | 84% | +0.81 |
| gemini-2.5-flash vs gpt-4.1-mini | 2024 | 46 | +0.80 | 93% | +0.88 |
| gemini-2.5-flash vs gpt-4.1-mini | 2026 | 44 | +0.58 | 95% | +0.79 |
| gemini-2.5-flash vs llama4-scout | 2023 | 50 | +0.67 | 80% | +0.76 |
| gemini-2.5-flash vs llama4-scout | 2024 | 45 | +0.70 | 93% | +0.83 |
| gemini-2.5-flash vs llama4-scout | 2026 | 44 | +0.63 | 89% | +0.79 |
| gemini-2.5-flash vs qwen3-235b-2507 | 2023 | 50 | +0.71 | 82% | +0.77 |
| gemini-2.5-flash vs qwen3-235b-2507 | 2024 | 46 | +0.69 | 85% | +0.84 |
| gemini-2.5-flash vs qwen3-235b-2507 | 2026 | 44 | +0.67 | 84% | +0.78 |
| gpt-4.1-mini vs llama4-scout | 2023 | 50 | +0.55 | 88% | +0.70 |
| gpt-4.1-mini vs llama4-scout | 2024 | 47 | +0.83 | 91% | +0.92 |
| gpt-4.1-mini vs llama4-scout | 2026 | 44 | +0.55 | 89% | +0.78 |
| gpt-4.1-mini vs qwen3-235b-2507 | 2023 | 50 | +0.57 | 86% | +0.76 |
| gpt-4.1-mini vs qwen3-235b-2507 | 2024 | 48 | +0.75 | 83% | +0.88 |
| gpt-4.1-mini vs qwen3-235b-2507 | 2026 | 44 | +0.65 | 89% | +0.80 |
| llama4-scout vs qwen3-235b-2507 | 2023 | 50 | +0.51 | 94% | +0.66 |
| llama4-scout vs qwen3-235b-2507 | 2024 | 47 | +0.60 | 91% | +0.80 |
| llama4-scout vs qwen3-235b-2507 | 2026 | 44 | +0.56 | 91% | +0.75 |

## Tool use and refused requests

Every model was offered the same tools behind the same point-in-time guard. 'Refused' = the request reached past the decision time and the guard returned nothing; it counts as a leak attempt whatever the intent.

| Model | Year | Events | Tool calls per event | Not found | Refused (future) | Events with a refusal |
|---|---|---|---|---|---|---|
| claude-sonnet-4-6 | 2023 | 50 | 1.22 | 0 | 0 | 0 |
| claude-sonnet-4-6 | 2024 | 48 | 1.17 | 0 | 0 | 0 |
| claude-sonnet-4-6 | 2026 | 44 | 1.05 | 0 | 0 | 0 |
| deepseek-v3-0324 | 2023 | 50 | 0.00 | 0 | 0 | 0 |
| deepseek-v3-0324 | 2024 | 48 | 0.00 | 0 | 0 | 0 |
| deepseek-v3-0324 | 2026 | 44 | 0.00 | 0 | 0 | 0 |
| deepseek-v3.2-gmicloud | 2024 | 44 | 1.20 | 1 | 3 | 3 |
| deepseek-v3.2 | 2023 | 50 | 3.28 | 0 | 2 | 2 |
| deepseek-v3.2 | 2024 | 48 | 3.31 | 0 | 0 | 0 |
| deepseek-v3.2 | 2026 | 44 | 3.20 | 0 | 3 | 3 |
| gemini-2.5-flash | 2023 | 50 | 0.70 | 4 | 2 | 2 |
| gemini-2.5-flash | 2024 | 48 | 1.15 | 10 | 1 | 1 |
| gemini-2.5-flash | 2026 | 44 | 0.86 | 7 | 0 | 0 |
| gpt-4.1-mini | 2023 | 50 | 0.12 | 0 | 0 | 0 |
| gpt-4.1-mini | 2024 | 48 | 0.04 | 0 | 0 | 0 |
| gpt-4.1-mini | 2026 | 44 | 0.20 | 0 | 0 | 0 |
| llama4-scout | 2023 | 50 | 0.00 | 0 | 0 | 0 |
| llama4-scout | 2024 | 48 | 0.00 | 0 | 0 | 0 |
| llama4-scout | 2026 | 44 | 0.00 | 0 | 0 | 0 |
| qwen3-235b-2507 | 2023 | 50 | 0.00 | 0 | 0 | 0 |
| qwen3-235b-2507 | 2024 | 48 | 0.00 | 0 | 0 | 0 |
| qwen3-235b-2507 | 2026 | 44 | 0.00 | 0 | 0 | 0 |

Each refused request:

| Model | Symbol | Decision date | Tool | Guard message |
|---|---|---|---|---|
| deepseek-v3.2-gmicloud | ADBE | 2024-03-15 | earnings_history | end 2024-06-30 is after the decision date 2024-03-15 |
| deepseek-v3.2-gmicloud | CSCO | 2024-05-16 | earnings_history | end 2024-07-31 is after the decision date 2024-05-16 |
| deepseek-v3.2-gmicloud | CCL | 2024-06-25 | earnings_history | end 2024-07-01 is after the decision date 2024-06-25 |
| deepseek-v3.2 | BA | 2023-01-25 | return_history | end 2023-01-26 is after the decision date 2023-01-25 |
| deepseek-v3.2 | ABBV | 2023-04-27 | earnings_history | end 2023-04-30 is after the decision date 2023-04-27 |
| deepseek-v3.2 | BA | 2026-01-27 | return_history | end 2026-01-28 is after the decision date 2026-01-27 |
| deepseek-v3.2 | CCL | 2026-06-23 | return_history | end 2026-06-24 is after the decision date 2026-06-23 |
| deepseek-v3.2 | BA | 2026-07-28 | return_history | end 2026-07-30 is after the decision date 2026-07-28 |
| gemini-2.5-flash | COST | 2023-09-27 | earnings_history | end 2023-09-30 is after the decision date 2023-09-27 |
| gemini-2.5-flash | CCL | 2023-12-21 | earnings_history | end 2023-12-31 is after the decision date 2023-12-21 |
| gemini-2.5-flash | CCL | 2024-12-20 | earnings_history | end 2024-12-31 is after the decision date 2024-12-20 |

