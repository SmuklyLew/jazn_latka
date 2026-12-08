# Źródła techniczne i naukowe

Data zestawienia: 2026-12-01. Źródła projektowe mają przypięty SHA. Źródła zewnętrzne są wskazówkami do projektowania i testów, nie dowodem działania Jaźni. Przed implementacją sprawdzić aktualną wersję dokumentacji względem zainstalowanych zależności i protokołu; zanotować datę dostępu/wersję i konkretne sekcje. Nie pobierać modeli, usług, datasetów ani kodu bez licencji i zgody. 

| ID | Źródło | Wniosek / zastosowanie |
|---|---|---|
| R01 | [NIST SP 800-218 SSDF v1.1](https://csrc.nist.gov/pubs/sp/800/218/final) | wymagania, secure design, weryfikacja i remediation; nie certyfikacja |
| R02 | [NIST SP 800-218A GenAI profile](https://csrc.nist.gov/pubs/sp/800/218/a/final) | supply chain, dane i ewaluacja systemów AI |
| R03 | [OWASP LLM06:2025 Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) | minimalne uprawnienia, niezależne enforcement |
| R04 | [OWASP ASI02: Tool Misuse](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/) | zakres narzędzi i kontrola skutków |
| R05 | [SQLite FTS5](https://www.sqlite.org/fts5.html) | external content, rowid, rebuild i integrity-check; source row dostępny przy delete |
| R06 | [SQLite Atomic Commit](https://www.sqlite.org/atomiccommit.html), [ATTACH](https://www.sqlite.org/lang_attach.html), [WAL](https://www.sqlite.org/wal.html) | atomowość ograniczona do gwarantowanych transakcji; nie mieszać generacji; WAL caveats |
| R07 | [Microsoft OpenProcess](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-openprocess), [GetExitCodeProcess](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-getexitcodeprocess) | access denied/unknown != dead; test handle i fingerprint |
| R08 | [Python os](https://docs.python.org/3/library/os.html), [sqlite3](https://docs.python.org/3/library/sqlite3.html), [hmac](https://docs.python.org/3/library/hmac.html) | fsync/replace, transakcje, ścisłe porównanie digest; brak gwarancji między plikami |
| R09 | [Linux fsync(2)](https://www.man7.org/linux/man-pages/man2/fsync.2.html), [Windows FlushFileBuffers](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-flushfilebuffers) | granice trwałości danych/wpisów katalogowych |
| R10 | [AWS Builders' Library — Making retries safe](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) | stable idempotency key, niepewny wynik i parametry żądania |
| R11 | [W3C Trace Context](https://www.w3.org/TR/trace-context/), [PROV-DM](https://www.w3.org/TR/prov-dm/) | identyfikacja śledzenia i pochodzenie; nie zastępują application authority |
| R12 | [MCP architecture](https://modelcontextprotocol.io/docs/learn/architecture), [MCP 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/) | sprawdzić wersję z kontraktu, autoryzację każdej operacji i niezależność ciągłości aplikacji |
| R13 | [Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/concepts/), [Ollama API](https://docs.ollama.com/api/introduction), [OpenAI custom MCP](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | transport, local model, live odbiór niezależny od dostępności URL |
| R14 | [LongMemEval, ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/d813d324dbf0598bbdc9c8e79740ed01-Abstract-Conference.html), [arXiv 2410.10813](https://arxiv.org/abs/2410.10813) | pięć zdolności memory, w tym temporal i abstention; benchmark nie zastępuje Test04 |
| R15 | [scikit-learn FeatureHasher](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.FeatureHasher.html) | haszowanie cech różne od wyuczonej semantyki |
| R16 | [pytest good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html), [Qt QTest](https://doc.qt.io/qt-6/qtest.html), [Qt high DPI](https://doc.qt.io/qt-6/highdpi.html) | testy, UI event/render i rzeczywiste odbiory |
| R17 | [GitHub workflow runs REST](https://docs.github.com/en/rest/actions/workflow-runs), [GitHub artifact storage](https://docs.github.com/en/actions/tutorials/store-and-share-data) | SHA, retry, artifact provenance i retention |
| R18 | [libsodium AEAD](https://doc.libsodium.org/secret-key_cryptography/aead), [RFC 9162](https://www.rfc-editor.org/rfc/rfc9162.html) | authenticated data i history commitments; projektowy rolling hash nie jest CT Merkle proof |
| R19 | [OWASP multi-tenant security](https://cheatsheetseries.owasp.org/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.html), [RAG security](https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html) | odrębne ownership/storage i untrusted retrieval |
 
W bieżącym wyszukiwaniu potwierdzono publikacje R01–R05, R07 i R14; pozostałe są odziedziczonymi lub uzupełniającymi odwołaniami do dokumentacji wymagającymi ponownej weryfikacji przed zastosowaniem. Historyczne dokumenty i ich oryginalne źródła pozostają w całości w inherited. 
Projekt: [bazowy SHA](https://github.com/SmuklyLew/jazn_latka/tree/1bde4846a25535b35806568a9fc6ff5d71eec867); [audyt .72](https://github.com/SmuklyLew/jazn_latka/tree/84454d1066788e5ce187594fed83bd23cf8846e2); [granice naukowe](https://github.com/SmuklyLew/jazn_latka/blob/1bde4846a25535b35806568a9fc6ff5d71eec867/docs/project/PROJECT_ASSUMPTIONS_AND_SCIENTIFIC_BOUNDARIES.md); [kontrakty finalizacji](https://github.com/SmuklyLew/jazn_latka/blob/1bde4846a25535b35806568a9fc6ff5d71eec867/docs/runtime/TURN_FINALIZATION_CONTRACTS.md); [polityka repo](https://github.com/SmuklyLew/jazn_latka/blob/1bde4846a25535b35806568a9fc6ff5d71eec867/docs/project/REPOSITORY_LAYOUT_AND_DEPENDENCY_POLICY.md).

## Rewizja 2 — dodatkowe sprawdzone źródła (2026-12-01)
| ID | Źródło pierwotne | Zastosowanie i ograniczenie |
|---|---|---|
| R20 | [NASA SWE-052 rev D](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695427/SWE-052%2B-%2BBidirectional%2BTraceability), [SWE-051](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695426/SWE-051%2B-%2BSoftware%2BRequirements%2BAnalysis) | bidirectional requirements→verification; nie certyfikacja NASA |
| R21 | [NIST AI RMF MEASURE](https://airc.nist.gov/airmf-resources/playbook/measure/), [AI RMF Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/) | pre-registration, trafność pomiaru, ryzyko, ograniczenia i TEVV; nie narzuca progów projektu |
| R22 | [MTEB, EACL 2023](https://aclanthology.org/2023.eacl-main.148/) | różne zadania embeddingów; wynik retrieval != pamięć autobiograficzna |
| R23 | [PL-MTEB, Findings ACL 2026](https://aclanthology.org/2026.findings-acl.1773/) | polski benchmark 30 zadań, w tym retrieval i similarity; kandydat do lokalnej oceny, sprawdzić licencje dataset/model |
| R24 | [Guo et al., ICML 2017, On Calibration of Modern Neural Networks](https://proceedings.mlr.press/v70/guo17a.html) | kalibracja confidence; nie przenosić wyników klasyfikatorów bez weryfikacji na runtime |
| R25 | [OWASP LLM06:2025 Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/), [NIST SP 800-218A](https://csrc.nist.gov/pubs/sp/800/218/a/final) | minimalny zakres autonomicznych działań, niezależna kontrola skutku |
| R26 | [GitHub skipping workflows](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/skip-workflow-runs), [required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) | odróżniać skipped workflow/job i SHA; nie mylić mergeable z faktycznym testem |

Ponownie sprawdzone w tej rewizji: R01/R02 (NIST final), R03 (OWASP 2025), R05 (FTS external content i rebuild), R06 (WAL — multi-DB non-atomic), R10 (AWS retry same token), R14 (recenzowany ICLR 2025), R20–R26. Pozostałe odziedziczone odwołania zachowano; wersję i dokładną sekcję zweryfikować przed implementacją. Źródła nie certyfikują Jaźni, nie dowodzą jej świadomości, nie zastępują własnych testów i nie autoryzują pobierania datasetów. Progi jakości oraz wybór architektury są projektowymi decyzjami wymagającymi baseline i akceptacji, nie wynikami artykułów.
