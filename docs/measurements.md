# Measuring delivery and recovery

A five-second gap in a chart can have two causes. To distinguish them, check what the collector actually captured.

| Test with 100 scheduled speed samples | Stored after recovery | Explanation |
| --- | --- | --- |
| Suppress speed frames for slots 21 through 70 | 50 | Those 50 samples never reached the decoder. |
| Pause delivery for the same slots | 100 | The collector committed all rows locally and the sender forwarded the backlog. |

Run `python -m pytest -q -k interrupted_input` for these controlled cases. Run `python scripts/smoke.py` for the process test. It checks all queued IDs following a forced restart. The number of offline rows varies with timing.

## Fixed-load HTTP test

Run `python benchmarks/delivery.py --sources 4`. The harness starts a fresh API on loopback and a temporary SQLite database for each run. Four synthetic streams each produce one speed reading every 100 ms for ten seconds. Each trial schedules 400 readings. Uploads pause for slots 21–70, holding back 200. The two trials differ in maximum batch size. The sender polls every 5 ms when idle to isolate the effect of the limit. It uses the same HTTP upload function and database code as the running agent.

The producer timestamps each sample immediately before local enqueue. The benchmark times through the first successful HTTP acknowledgement and counts unique persisted IDs. The p95 value is the nearest-rank 95th percentile, including the intentional outage. Drain time runs from the resume command until the last acknowledgement of an offline slot. Throughput includes the pause and any final drain. An input-limited test cannot establish maximum capacity.

One local run on Linux x86-64 with nine visible logical CPUs, Python 3.12.16 and SQLite over loopback HTTP produced the following results. The source fingerprint was `source-7607599918ed`. In a Git checkout, the benchmark prints the current commit instead of a source fingerprint.

| Upload limit | HTTP requests | Unique readings | Elapsed | Rows/s | p95 capture to ack | Drain time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 400 | 400 | 10.017 s | 39.93 | 4,586.5 ms | 693.1 ms |
| 50 | 54 | 400 | 10.006 s | 39.98 | 4,509.8 ms | 23.4 ms |

Both runs kept up with the offered rate over the whole trial. Batching reduced the number of HTTP round trips needed to drain the backlog. The planned five-second outage accounts for most of the p95 delay. Disk speed, OS scheduling, HTTP dependencies and other workloads affect these numbers.

## Storage-only test

Run `python benchmarks/ingest.py --rows 1000 --runs 3`. It alternates the order of single-row and 50-row writes and reports median throughput using temporary SQLite files. It measures connection creation, inserts, index changes and commits. It excludes CAN decoding, API validation, network transit and the outbox. It also checks that a retry adds no duplicate rows.
