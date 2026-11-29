# Pre-.52 test snapshots

Source HEAD: 3459af87169c1634fe7c4d70287f418116349b0b (v127.30.10.51). Exact original Git blobs retained. The parity test now requires context.trace_id instead of request_id and explicitly requires separation; no route comparison removed. Worker test uses explicit typed constructor arguments; all cases/assertions preserved.

- tests/test_turn_orchestrator_parity.py: 0418d7866d03bd78be8e961ca650eb3f54959218
- tests/test_stage05_f01_retirement_and_file_fencing.py: fd4f93d56aed8a33d9af373ffeb72e355c902498
