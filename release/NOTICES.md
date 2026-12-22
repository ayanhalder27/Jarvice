# Local evaluation only

This build has no redistribution approval. Keep it on the evaluation PC. Do not publish or send it to others.

The local inventory covers CPython and the exact installed distributions in `release/runtime.lock`. See the embedded Python LICENSE.txt, the package metadata, and the license and notice paths collected in packages.json. The builder checks the recorded wheel hashes where available. The file manifest covers the assembled runtime, application and model files. Neither the inventory nor a matching hash grants distribution rights.

## Open items before redistribution

| Component | Evidence available locally | Outstanding review |
| --- | --- | --- |
| Qt for Python and Shiboken | Installed license expressions and notice files | Select permitted distribution terms and satisfy library replacement, source and notice requirements for the shipped components. |
| Qwen GGUF, Whisper Tiny and Base, Silero VAD, Tesseract English data | Model origin URLs and expected SHA-256 hashes in models.json | Obtain and check notices and terms for each exact binary and conversion. |
| Kokoro | The verified archive includes an Apache 2.0 license file | Check voices, converted weights, phonemizer and eSpeak data individually. |
| Native dependencies, Playwright driver and bundled Python packages | Installed metadata and included license files | Audit transitive native libraries and any source obligations. The installed sherpa-onnx-core and tqdm metadata directories lack separate license files. |
| Fixtures and recordings | Local synthetic fixture data and Microsoft David Desktop prompts | Review prompt redistribution rights or replace them with cleared recordings before distribution. |

Edge, Notepad, Explorer and installed Windows voices are host prerequisites and are not bundled. The experimental runtime has no cloud inference fallback. A clean-account network trace is still required before any offline-operation claim.
