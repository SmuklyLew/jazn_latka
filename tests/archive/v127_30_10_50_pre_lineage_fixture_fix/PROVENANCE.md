# Pre-.51 fixture snapshots

Source HEAD: 33c18ff36cc3287d5ce430b5a8cd398ed0c5898e (v127.30.10.50). Original Git blob objects reused byte-for-byte; tests remain active with unchanged assertions. The synthetic runtime session now uses the supplied context's turn/trace IDs, instead of minting independent IDs. Strict production publication checks are unchanged.

- tests/test_host_finalization_gate.py: 067225d8d20e639d0716187ad3c0e5274a88cda7
- tests/test_host_finalization_lifecycle.py: 9b82ae3b4c031802badc1ffaea942e3bb8ff537a
- tests/test_persistent_runtime_e2e_hardening.py: 732b9413cf094cee0734845e4b69a5e854472ca7
