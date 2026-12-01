# Evaluation

Each completed `control/run_sumo.py` run automatically writes:

- SUMO `tripinfo_*.xml` in `results/`.
- Per-vehicle CSV and one-row run summary in `results/evaluation/`.
- The existing aggregate row in `results/results.csv`.

Build charts and comparison CSVs from saved run summaries:

```powershell
python -m evaluation.report_results
python -m evaluation.report_results --scenario 4huong3lan
python -m evaluation.report_results --scenario 4huong3lan --seed 1
```

When summaries from multiple scenarios exist, the default command writes a separate comparison for each scenario. Each bar represents an individual run and records its SUMO seed. The tool does not aggregate seeds or calculate confidence intervals, so run fuzzy and baseline with the same scenario, demand, and multiple identical seed values before drawing performance conclusions.

## Reproducible controller experiments

Run the fixed-time, proportional, V1, and V2 comparison plus two V2 ablations:

```powershell
python -m evaluation.run_controller_experiments
```

By default this runs every scenario under `sumo/` with seeds 1–10. Results are saved in `results/experiment_V1vsV2/`. The runner can be resumed; completed scenario/seed/strategy triples are skipped. Use `--scenarios` and `--seeds` to select a smaller run.

All strategies use 30-second fixed green as the fixed baseline and share 3-second yellow / 2-second all-red clearances. The proportional baseline is `clamp(10, 60, 60 * own_queue / (own_queue + other_queue))`, with 10 seconds when both queues are zero. Controller inputs (`proportional`, `fuzzy_v1`, `fuzzy_v2`) count halted vehicles (`speed < 0.1 m/s`) within a configurable sensor zone of default length **`L = 80 m`** from the stop line (`--sensor-length 80`) using `count_halting_vehicles()`. “Average delay” is mean SUMO `timeLoss`; maximum wait is the largest completed-trip `waitingTime`; `max_direction_queue` uses the same `count_halting_vehicles()` helper with `zone_length_meters=None` over the entire approach, sampled each simulation step. New runs also record `avg_depart_delay`, `max_depart_delay`, `loaded_vehicles`, `departed_vehicles`, `uninserted_at_end`, and `max_waiting_to_insert`.

The V2 ablations switch off pair normalization (use independent clipping at 40) or switch off the empty-direction minimum (use the unadjusted Mamdani output when the served direction is empty). The optional V2 waiting-time adjustment is excluded because the production adapter currently supplies only the two queues.

Metrics include completed-vehicle count, mean travel time, waiting time, time loss, route length, and completed vehicles per simulated hour. Waiting-time and travel metrics are computed for vehicles present in SUMO tripinfo (completed trips).
