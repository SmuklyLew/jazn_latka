# Historical test snapshots

`tests/archive/` is an append-only evidence store for test contracts that were active in earlier releases. It is not part of the default pytest collection and must not be used as current release evidence.

Rules:

- preserve a test byte-for-byte before changing an existing active test;
- suffix the snapshot filename with the source release version;
- never edit, format, rename, move, or overwrite an existing snapshot;
- create a new snapshot when another historical state must be retained;
- run a snapshot only by passing its exact path to pytest;
- keep active tests in `tests/`, outside this directory.

The repository-level `tests/conftest.py` still applies when a snapshot is run explicitly, so runtime workspace state remains isolated.

Initial provenance:

| Active source at merge-base | Immutable snapshot | Git blob |
| --- | --- | --- |
| `tests/test_memory_rebuild_source_union.py` | `test_memory_rebuild_source_union_v16_3_25_3_1.py` | `5d2adf9af04fadec4c68ea7628068e920156b243` |
| `tests/test_memory_rebuild_test00_source_fidelity.py` | `test_memory_rebuild_test00_source_fidelity_v16_3_25_3_1.py` | `927916642ca2cb1afd39cd4d2eaa6fbabb8c4844` |
| `tests/test_memory_rebuild_v24_unified.py` | `test_memory_rebuild_v24_unified_v16_3_25_3_1.py` | `3f40d2e39fc803976beb3c3f1b8dd5b0d0a19085` |

All three initial snapshots come from merge-base `3884bed3d8445924c6783a1cc87d15e91b8fcbe2`.

Additional append-only provenance:

| Active source before change | Immutable snapshot | Git blob |
| --- | --- | --- |
| `tests/test_release_metadata_semantics_v163253.py` from master release `16.3.25.3.4` | `test_release_metadata_semantics_v163253_v16_3_25_3_4.py` | `280fe1dbfc838fe4afe36666f4b81c0a3831a46b` |
| `tests/test_version_consistency_audit_v163254.py` from target release `16.3.25.4` before current-master integration follow-up | `test_version_consistency_audit_v163254_v16_3_25_4.py` | `dab2b6cd1a429064752a04808d1c5fcb935ec010` |
| `tests/test_run_studio_dependency_preflight.py` from Run Studio release `16.3.25.5.116.0.34.94.6.9` | `test_run_studio_dependency_preflight_v16_3_25_5_116_0_34_94_6_9.py` | `e914e9b3726a3d073343342400ca944a831ddef1` |
| `tests/test_run_studio_qt_recovery.py` from Run Studio release `16.3.25.5.116.0.34.94.6.9` | `test_run_studio_qt_recovery_v16_3_25_5_116_0_34_94_6_9.py` | `421f5b4dcbc55f697b77f8df355b3aa567736661` |

| `tests/test_jazn_tpa_staging_authority.py` from `16.3.25.5.116.0.34.94.6.26` before the BLOCKED exit-code contract update | `test_jazn_tpa_staging_authority_v16_3_25_5_116_0_34_94_6_26.py` | `f331d4233f30391d4c62b23546f09c4b0749a05a` |

| `tests/test_heart_unified_operator_dock_qt.py` from `16.3.25.5.116.0.34.94.6.30` prior to sixth terminal tab | `test_heart_unified_operator_dock_qt_v16_3_25_5_116_0_34_94_6_30.py` | `2b005c6c824a09d0de0691faa9dfa05fb1d19103` |

| `tests/test_jazn_service_visual_state.py` before ROOT/version truth-gate hardening in `16.3.25.5.116.0.34.94.6.33` | `test_jazn_service_visual_state_v16_3_25_5_116_0_34_94_6_33.py` | `cbc658ddf359089c8af94d44a4a00846c1d83390` |

| `tests/test_jazn_run_studio_part2_operator_qt.py` from `2dc2727ecc191b214e8d3ce3755c986bc09f5a84` before binding color-dialog tests to their extracted owner module | `test_jazn_run_studio_part2_operator_qt_v16_3_25_5_116_0_34_94_6_57.py` | `4b7aa5c2c6d810910d63f4b8708979cdb85fb294` |

| `tests/test_jazn_tpa_staging_authority.py` from `00bcf8b618e0574103fcdf15fe81c4a35c654652` before waiting for asynchronous evidence persistence (assertions retained) | `test_jazn_tpa_staging_authority_v16_3_25_5_116_0_34_94_6_61.py` | `3411c38aa9204be83e7de36d8025114010fa82ae` |

| `tests/test_jazn_tpa_execution_qt.py` from `00bcf8b618e0574103fcdf15fe81c4a35c654652` before yielding the GIL while pumping Qt (same timeout/assertions) | `test_jazn_tpa_execution_qt_v16_3_25_5_116_0_34_94_6_61.py` | `c37f173c598c78a543661639884de89b32ccdc57` |

| `tests/test_jazn_run_studio_local_acceptance.py` from `3002abdb178a50d14f992e0a353a06f79302db93` before releasing the GIL during the same 100 waits of 10 ms | `test_jazn_run_studio_local_acceptance_v16_3_25_5_116_0_34_94_6_62.py` | `816c8f1368d70698cff5c065f8d5e7432c0e32b5` |

| `tests/test_jss_tpa_async_persistence_qt.py` from `3002abdb178a50d14f992e0a353a06f79302db93` before adding the complete failed-preflight snapshot contract | `test_jss_tpa_async_persistence_qt_v16_3_25_5_116_0_34_94_6_62.py` | `2587b4711458cd96b61d5263e5e6124ab10b955c` |

| `tests/test_jss_tpa_async_persistence_qt.py` from `450273b796d0dfae802ce25fe347b8b000447b07` before persisting an invalid-interpreter refusal in its first snapshot (valid-interpreter durability barriers retained) | `test_jss_tpa_async_persistence_qt_v16_3_25_5_116_0_34_94_6_63.py` | `5cffc9e8682cfee997b357b64e84a08a8c59632d` |

| `tests/test_stage05_f01_public_turn_ownership.py` from `c9fc6ef75373761c15daa8065055ead84e287838` before requiring canonical admission evidence (original assertions retained, real synthetic admission added) | `test_stage05_f01_public_turn_ownership_v16_3_25_5_116_0_34_94_6_127_30_10_23.py` | `0363d400e059638b4e2dbc88831068e27c6e1e81` |

| `tests/test_stage05_f01_offline_admission_authority.py` from `b11a160c70c74a56cad7544a68c5c1f31b40d366` before aligning mock result keyword with recovery protocol (assertions retained) | `test_stage05_f01_offline_admission_authority_v16_3_25_5_116_0_34_94_6_127_30_10_24.py` | `b1f18526c68bad6d6f1af0cfbd657ebfa3b86939` |

| `tests/conftest.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `conftest_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `5817df0755e0aa158131731566a0764dffc44d35` |

| `tests/test_stage05_f01_public_turn_ownership.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_stage05_f01_public_turn_ownership_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `50ab7cfc2af3d2865d837092fcde197f2808fb9a` |

| `tests/test_stage05_f01_offline_admission_authority.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_stage05_f01_offline_admission_authority_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `ec253f8206c21570d67c40fd5b554a87d36667be` |

| `tests/test_stage05_f01_session_and_task_isolation.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_stage05_f01_session_and_task_isolation_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `160cd471c155a38950bc563927644f8908a09b6e` |

| `tests/test_mcp_task_protocol_authorization.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_mcp_task_protocol_authorization_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `7f00414ccd4a1c7b1dc4e9ed71bc33300637e364` |

| `tests/test_mcp_http_resources.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_mcp_http_resources_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `b8669e5004b61ebf57c97efc5b02452a29377af1` |

| `tests/test_stage05_f01_owner_loopback_transport.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_stage05_f01_owner_loopback_transport_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `5838a583576790e1039f2b7ea662934c9ad3db96` |

| `tests/test_mcp_task_input_delivery_acceptance.py` from `2396846d97c7496b8952f229771c9f4f67a4f983` before explicit synthetic private-context/admission fixtures (original assertions retained) | `test_mcp_task_input_delivery_acceptance_v16_3_25_5_116_0_34_94_6_127_30_10_25.py` | `c9bb25f369ef61e4aeb4a8d8a31c651a363d5d20` |

| `tests/test_dependency_studio.py` from `1c34472cd743c5249c7434e407ed792e513c416d` before fixing minimal preflight fixture and expanding entrypoint/scope matrix (original assertions retained) | `test_dependency_studio_v16_3_25_5_116_0_34_94_6_127_30_10_27.py` | `fabea7a012c29116bf2446e1533a9c516360c412` |

| `tests/test_dependency_studio.py` from `3724a8386e339d1ce2f45dfcaeffd254f9a4a5d3` before forced non-UTF-8 child stdio and strict diagnostic decoding (original exit/error/no-traceback assertions retained) | `test_dependency_studio_v16_3_25_5_116_0_34_94_6_127_30_10_30.py` | `18173b70f0ec842c3ba2149b96c199cc2cb49187` |

| `tests/test_stage05_durable_ack_recovery.py` from `67e6baef18d4f493fa7adc97a06bf8340a7135d2` before binding ACK retry to a real ledger and verified capture (original retry/counter assertions retained) | `test_stage05_durable_ack_recovery_v16_3_25_5_116_0_34_94_6_127_30_10_55.py` | `edbc5ceae7f09f5ec4f50a393228965f64a6dbd7` |

| `tests/test_stage05_durable_ack_recovery.py` from `a3d0dd6bae1796371274a138d5c5769a9da02701` before expanded recovery-read-only and actual consumed-capture tests (all original assertions retained) | `test_stage05_durable_ack_recovery_v16_3_25_5_116_0_34_94_6_127_30_10_56.py` | `c85ffb632ce50db5d4d9fe19aa6a966c259975cc` |

| `tests/test_stage05_f01_execution_settlement_fence.py` from `94902dd201ab51fbb9cdb2ee982e68b210593370` before targeted revocation fault matrix (all original tests retained) | `test_stage05_f01_execution_settlement_fence_v16_3_25_5_116_0_34_94_6_127_30_10_57.py` | `68870d1e516c868da1e2f9cff8e2e6e86359a094` |

| `tests/test_stage05_f01_execution_settlement_fence.py` from `4374be2089631a6f44995ed41cc1c55618b0e307` before terminal revocation repair and spawned IPC/disk matrix (all original tests retained) | `test_stage05_f01_execution_settlement_fence_v16_3_25_5_116_0_34_94_6_127_30_10_58.py` | `8b5974c47a32f5d72c7c0d34cb3a33274177a0e7` |

| `tests/test_stage05_daemon_owned_finalization.py` from `8a98a471669398fba6fcadb08689eb4a547fea57` before real daemon fixture and cross-process owner transfer (all original scenario assertions retained) | `test_stage05_daemon_owned_finalization_v16_3_25_5_116_0_34_94_6_127_30_10_60.py` | `21ab8b49e90a898a428ad0ccc623266df3b6757f` |
| `tests/test_stage05_f01_windows_coverage.py` from `8a98a471669398fba6fcadb08689eb4a547fea57` before legacy Stage 05 coverage classification (original test unchanged) | `test_stage05_f01_windows_coverage_v16_3_25_5_116_0_34_94_6_127_30_10_60.py` | `c5d1f06d703849ed3d32631fff0b67245d222a2e` |
| `tests/test_stage05_daemon_owned_finalization.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_daemon_owned_finalization_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `3d2fbc0a80a8848ab059cdbf7beac31cd66b343b` |
| `tests/test_stage05_f01_phase2_settlement_fence.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_f01_phase2_settlement_fence_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `792c549c3534616be6e41a4446e51ea87000bb1f` |
| `tests/test_stage05_public_daemon_ack_authority.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_public_daemon_ack_authority_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `f11e94738bc49b0d6fd60e16d6ac076b30173f71` |
| `tests/test_stage05_owning_daemon_projection_recovery.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_owning_daemon_projection_recovery_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `297c9f141f376ed991c9525fd980fb98372a537a` |
| `tests/test_stage05_durable_ack_recovery.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_durable_ack_recovery_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `8d2e0ae49a7672636d65aeb7be01f7fe0f52b526` |
| `tests/test_stage05_f01_startup_recovery_authority.py` from `fa959e3cce3cf6d13e07c2ca8a81fadcde4b02d7` before phase-1 version and independent repair owner fencing (.62; preserve previous scenario coverage) | `test_stage05_f01_startup_recovery_authority_v16_3_25_5_116_0_34_94_6_127_30_10_61.py` | `c693ea0f037dd96243fdd2b2a5b8189c2db036fc` |
| `tests/test_host_finalization_lifecycle.py` from `6b3b4090151f9c69976542b3b4bce5ddc0c02ef3` before owner-authorized per-job expiry (original assertions preserved) | `test_host_finalization_lifecycle_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint1.py` | `292138769bc0f7ebfc8d797d758d9a1c767cf8c8` |
| `tests/test_stage05_f01_execution_settlement_fence.py` from `2297c88ad60b381cb48c60d9f0910099befe8412` before explicit active-daemon bootstrap (all assertions preserved) | `test_stage05_f01_execution_settlement_fence_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint3.py` | `9463439e178de26d97fd515e0595243e4ac542a4` |
| `tests/test_stage05_f01_background_commit_authority.py` from `2297c88ad60b381cb48c60d9f0910099befe8412` before explicit active-daemon bootstrap (all assertions preserved) | `test_stage05_f01_background_commit_authority_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint3.py` | `e1660170eed84e9491d730a9b72357907769e573` |
| `tests/test_runtime_stability_rest_cycle.py` from `2297c88ad60b381cb48c60d9f0910099befe8412` before explicit active-daemon bootstrap (all assertions preserved) | `test_runtime_stability_rest_cycle_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint3.py` | `fb7c82e90f493f76a006b2d0945d255595019a27` |
| `tests/test_daemon_shutdown_ack_before_teardown.py` from `7faf4c5f2c85131acbf8ae6d4880851611a0a40e` before CP5 contract/Rest L2 coverage (prior assertions preserved) | `test_daemon_shutdown_ack_before_teardown_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint4.py` | `369269c27fc707fe0bc5588501e8cec2d68a5fa1` |
| `tests/test_rest_reflection_consolidation.py` from `7faf4c5f2c85131acbf8ae6d4880851611a0a40e` before CP5 contract/Rest L2 coverage (prior assertions preserved) | `test_rest_reflection_consolidation_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint4.py` | `d54fb5b81271db810fb958f6eb69e0f748d0b4bc` |
| `tests/test_stage05_f01_remote_lease_generation.py` from `9b02efb4a29e0a6f5fff30a4ed0a2ffc896af6cb` before CP7 TypedDict keyword typing correction (all assertions preserved) | `test_stage05_f01_remote_lease_generation_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint7.py` | `5cfc3c33f871b0137a81e1248c7e4771ecd3b2f1` |
| `tests/test_runtime_stability_daemon_status.py` from `8d6494b31019075add078ca7807086a291d21857` before CP9 failure-only timeout diagnostics and repeated CI sampling (original assertions and deadlines retained) | `test_runtime_stability_daemon_status_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint8.py` | `f966a3f0605a91d59be1980711b1e283aa69cd08` |
| `tests/test_memory_snapshot_runtime.py` from `f9702d6b825760c3ec04599a751e527f09f121c9` before CP9 staging-only activation gate (old direct-promotion success contract intentionally superseded; existing-destination rejection and exact staged data preserved) | `test_memory_snapshot_runtime_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint9_diagnostics.py` | `818789a4b02e1cf130843d798ff35c1236375f90` |
| `tests/test_memory_snapshot_runtime.py` from `f039d4b02a2a5bd09447720959109f300bae39b1` before CP9 Windows connection-close and watchdog diagnostics follow-up (all prior assertions retained) | `test_memory_snapshot_runtime_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint9_snapshot.py` | `a0f2d98f0a2675c14d3ab26aaa0b3640b486d500` |
| `tests/test_runtime_stability_daemon_status.py` from `f039d4b02a2a5bd09447720959109f300bae39b1` before CP9 Windows connection-close and watchdog diagnostics follow-up (all prior assertions retained) | `test_runtime_stability_daemon_status_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint9_diagnostics.py` | `fbe5880e91ac2adbeb26700804c918b99559f99a` |
| `tests/test_stage05_f01_memory_generation_baseline.py` from `004399f1018a2a9cce628564e10299166b6113e1` before CP9 cross-platform file observation repair (all original tests retained unchanged) | `test_stage05_f01_memory_generation_baseline_v16_3_25_5_116_0_34_94_6_127_30_10_63_checkpoint9_baseline.py` | `263709a29c2d990ccff34c4dbb46d002cd72104f` |
| `tests/test_stage05_f01_memory_restore_intent.py` from `ba70b765533fe143ed68ef829359a58e2f455f58` before CP9 local quiescence and fence integration (original tests retained) | `test_stage05_f01_memory_restore_intent_v127_30_10_63_pre_authority_ba70b76.py` | `4111a85a80436f52d0f1f190ea31ab84196f25d7` |
| `tests/test_stage05_f01_memory_restore_proof_latch.py` from `ffb3c185792a84da01e364f35fcba0b7cf492e47` before CP9 canonical workspace/active Rest fixture correction (prior assertions retained) | `test_stage05_f01_memory_restore_proof_latch_v127_30_10_63_cp9_pre_ci_repair_ffb3c18.py` | `6d0ffece06bb3ad4211ca2d5a3929be6862844ce` |
| `tests/test_stage05_f01_memory_restore_rest_evidence.py` from `ffb3c185792a84da01e364f35fcba0b7cf492e47` before CP9 canonical workspace/active Rest fixture correction (prior assertions retained) | `test_stage05_f01_memory_restore_rest_evidence_v127_30_10_63_cp9_pre_ci_repair_ffb3c18.py` | `1c74d6ef9ad8be8c09c3054c158f17b2fe8cc75f` |
| `tests/test_stage05_f01_memory_restore_semantic_evidence.py` from `75369945894773e792d4a867329efc62544e5964` before separating semantic absence from FK corruption | `test_stage05_f01_memory_restore_semantic_evidence_v127_30_10_63_pre_integrity_7536994.py` | `e30b987042267bfe7c874372c36cdef5975685bf` |
| `tests/test_stage05_f01_memory_restore_primary_evidence.py` from `75369945894773e792d4a867329efc62544e5964` before preserving contentless FTS5 and FK integrity during node removal | `test_stage05_f01_memory_restore_primary_evidence_v127_30_10_63_pre_integrity_7536994.py` | `7660f1e5522768fc059a526fa0d5f22c5724e765` |
