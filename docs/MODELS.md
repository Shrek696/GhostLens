# Model choices and limits

Pinned identifiers, SHA-256, byte sizes, tensor contracts, class order, output transforms, scope and limitations are in [the registry](../shared/models.json). No inference API, repository Python import, PyTorch unpickling or weight conversion is required. The installer uses a fixed revision and validates bytes before replacement. The browser rehashes cached blocks every run. Do not mark any model present based solely on a successful HTTP response.

## Assessment on 2026-12-21

| Hub candidate | Revision checked | Decision |
|---|---|---|
|[Deckard618/imdet](https://huggingface.co/Deckard618/imdet/tree/17e493fd263f9195999d01dde1eee78ea8956638/pe_tiny)|17e493fd263f9195999d01dde1eee78ea8956638|PE Tiny. Folder-specific Apache 2.0, 12,509,961 bytes, two logits. Chosen after real CPU, WASM and WebGPU passes.|
|[ONNX Community](https://huggingface.co/onnx-community/ai-image-detection-ONNX)|e3cfe99f2841930a040a6281682c10c989965603|Apache 2.0. Even the smallest listed graph exceeds 49 MB. No need for a larger backup after PE Tiny passed.|
|[Smaug](https://huggingface.co/abacusai/Smaug-AI-Image-Detector)|c7c95951e04a87b884a4ad479401b1128c3903bd|Apache 2.0. 878 MB Safetensors plus separate head, no ready browser graph.|
|[GPTTrace AI-video detector v8](https://huggingface.co/nakas/gpttrace-video-v8/tree/871aa986c6df888d35b6e7747d3d6b5eeac65226)|871aa986c6df888d35b6e7747d3d6b5eeac65226|CC BY-SA 4.0. Unmodified frame-only ONNX. Higher median logit suggests more synthetic traces. No motion inference or face-swap claim.|
|[MARS](https://huggingface.co/vector-institute/mars/tree/9baf809130e64f1f9792c43bf3033e53b2b9678c)|9baf809130e64f1f9792c43bf3033e53b2b9678c|Apache 2.0. Self-contained CPU FP32 graph with temporal residual path.|
|[Aegis](https://huggingface.co/MusapYildiz/aegis-video-detector)|95b71346cec650165e6ad3fb20ed9e80f4b6702a|MIT. Available checkpoints use .pt. Rejected for this ONNX runtime.|
|[DeMamba](https://huggingface.co/Ahsanz/DeMamba-GenVideo100K)|08664b1ea90a1de2bbc1f9a77e3ba0dd1dd4846e|Apache 2.0. .pth and custom inference implementation. Rejected.|

Only the three selected graphs were downloaded and tested. File availability and licenses for the others are repository observations. They are not validated fallback implementations.

## Interpretation

PE Tiny uses one softmax on the fake logit at index zero. Web and Windows composite transparency onto white. This differs from discarding alpha. Browser color conversion can differ from Pillow, particularly on profiled input. Compression, edits and unfamiliar generators change scores. Neither a low value nor a high one proves anything about origin.

Web uses the [frame contract](https://huggingface.co/nakas/gpttrace-video-v8/blob/871aa986c6df888d35b6e7747d3d6b5eeac65226/config.json) and the two centered FFmpeg passes in the [sampler](https://huggingface.co/nakas/gpttrace-video-v8/blob/871aa986c6df888d35b6e7747d3d6b5eeac65226/detector.py). It calculates eight consecutive native frames and eight at four per second with possible repeats. The UI orders by time. An explicit passthrough setting avoids accidental constant-rate conversion of variable-rate inputs. On a positive start offset a reported stream duration is preferred to container duration. Rotation is applied before scaling. See the [measured comparison](VALIDATION.md). No section outside these samples is covered. The two middle logits are averaged. The publisher's served logit threshold 2.0797 and balanced threshold −0.0452 are not applied. The model card warns about weak performance on some facial manipulations.

Desktop uses [MARS ONNX rules](https://huggingface.co/vector-institute/mars/blob/9baf809130e64f1f9792c43bf3033e53b2b9678c/README.md). Score means apply only to actual selected clips. Quick mode chooses a middle model window, deep mode chooses up to eight, spaced over longer inputs. This bounded selection differs from the paper's all-window evaluation for longer video. Facial manipulation is within training scope. There is no identity recognition, verdict, localization of a manipulated second or audio model. No application thresholds have separate validation. A verified declaration and a model score are displayed separately. No statistical conflict detector is inferred from uncalibrated scores.

## Reference material

The implementation follows [ORT Web](https://onnxruntime.ai/docs/get-started/with-javascript/web.html) and [large model constraints](https://onnxruntime.ai/docs/tutorials/web/large-models.html), [C2PA reading](https://opensource.contentauthenticity.org/docs/tasks/read/), [Python SDK](https://opensource.contentauthenticity.org/docs/sdk-repos/c2pa-python/) and [C2PA](https://c2pa.org/). License notices, training-data attribution and unresolved redistribution caveats are in [third-party notices](../THIRD_PARTY_NOTICES.md).
