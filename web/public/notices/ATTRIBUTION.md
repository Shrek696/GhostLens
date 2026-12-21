# Attribution: GPTTrace video detector v8 training data

The GPTTrace video detector v8 was trained on the video clips below. **No source clip is redistributed with the model.** The weights contain no video. Before training, every clip, real or AI, went through the same steps: it was decoded, cut to a short window, resized, given the same frame-rate drop and re-encoded with the same codec settings. Audio was removed. During training, short frame sequences were sampled from each clip.

All training clips come from 177 groups of the public dataset [nakas/gpttrace-video-v1](https://huggingface.co/datasets/nakas/gpttrace-video-v1). That dataset's card lists every group, its source, its licence, and whether v8 used it. Within the 177 groups, some rows were never trained on: a fixed 10% holdout (chosen by a hash of the row id), clips that duplicate our evaluation sets, 150 NASA clips that look computer-generated, and clips that are in the AIGVDBench test split.

This file lists, first, every source whose licence asks for attribution: CC BY-SA, CC BY and per-video Creative Commons licences. Shorter lists follow: sources with other notice terms, and sources credited as a courtesy. Licences are as stated on each source's dataset card or site. They were checked with the Hugging Face API on 2026-12-04 and 2026-12-05 and read again on 2026-12-08. Where a card adds conditions, they are quoted. Where we could not confirm something, it says "unverified".

---

## 1. Share-alike sources (CC BY-SA)

### jnzhang GeneratedVideos, HOT3D part (groups `jz-wan22-i2v-hot3d-ai`, `jz-cosmos25-i2v-hot3d-ai`)
- **Title:** GeneratedVideos: Wan2.2 & Cosmos-Predict2.5 baselines on PointMotionBench ("MotionBaselines Generated Videos + GenTraj Tracks")
- **Creators:** Hugging Face user jnzhang. The card names no paper or authors. The conditioning clips come from HOT3D by Meta (Project Aria).
- **Link:** https://huggingface.co/datasets/jnzhang/GeneratedVideos
- **Licence:** the dataset is CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Its videos start from HOT3D clips. Our 2026-12-04 check recorded HOT3D as CC BY-SA 4.0, so we treat these rows as **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/). The HOT3D code repository points to a separate "HOT3D license agreement" (https://www.projectaria.com/datasets/hot3d/license/). We did not re-read that agreement for this release: **unverified**.
- **Use:** AI examples. Videos made from HOT3D clips by Wan2.2-I2V-A14B (4,517) and Cosmos-Predict2.5-14B (7,425). The real conditioning frames at the start of each video were cut off (1 frame for Wan, 5 for Cosmos). Only the HOT3D part was used; the WorldTrack and DAVIS parts were not. The Cosmos clips are **Built on NVIDIA Cosmos**.

### YFCC100M Flickr videos (group `yfcc-human`)
- **Title:** YFCC100M (Yahoo Flickr Creative Commons 100 Million), video subset
- **Creators:** the individual Flickr users named in each row. Dataset by Yahoo and Flickr.
- **Link:** https://multimedia-commons.s3-us-west-2.amazonaws.com (AWS Open Data "multimedia-commons" bucket). Each row in nakas/gpttrace-video-v1 (`yfcc-human`) keeps the video's title, Flickr user, Flickr page and licence. `raw/yfcc-cc-index.jsonl.gz` in the same repo lists them all.
- **Licence:** per video, **CC BY 2.0** (https://creativecommons.org/licenses/by/2.0/) or **CC BY-SA 2.0** (https://creativecommons.org/licenses/by-sa/2.0/). Only videos under these two licences were taken. The terms of the YFCC100M metadata itself were not re-checked: **unverified**.
- **Use:** 38,043 real (human) clips.

---

## 2. Attribution sources (CC BY)

### FineVideo (groups `finevideo-human`, and the FineVideo rows inside `hardneg-real-human`, `vvae-twin-human`, the `vvae-*-ai` decoder twins, `talk-*-ai`, `gen-wan22a14b-i2v-ai` and `swap-vace-ai`)
- **Title:** FineVideo
- **Creators:** Miquel Farré, Andi Marafioti, Lewis Tunstall, Leandro Von Werra, Thomas Wolf (Hugging Face), 2024. Videos by the YouTube channels named in each row.
- **Link:** https://huggingface.co/datasets/HuggingFaceFV/finevideo
- **Licence:** CC BY, per video: YouTube's Creative Commons Attribution licence, which is CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/). The FineVideo card gives no version. Each row keeps the channel, title and YouTube id in its `meta`. Only videos uploaded before 2023 were used. The card adds Terms of Use, quoted in full:
  > 1. FineVideo is a collection of Creative Commons videos. Any use of all or part of the videos must abide by the terms of the original licenses, including attribution clauses when relevant. We facilitate this by providing provenance information for each data point.
  > 2. FineVideo is regularly updated to enact validated data removal requests. By clicking on "Access repository", you agree to update your own version of FineVideo to the most recent usable version specified by the maintainers in [the following thread](https://huggingface.co/datasets/HuggingFaceFV/finevideo/discussions/2). If you have questions about dataset versions and allowed uses, please also ask them in the dataset's [community discussions](https://huggingface.co/datasets/HuggingFaceFV/finevideo/discussions/3). We will also notify users via email when the latest usable version changes.
  > 3. To host, share, or otherwise provide access to FineVideo, you must include these Terms of Use.
- **Use:** 16,000 real clips, plus first frames and source windows for the GPTTrace-made clips listed in section 5.

### AIGVDBench (17 `aigvd-aigvdbench-*` open-model groups and `aigvd-real-human`)
- **Title:** AIGVDBench
- **Creators:** the AIGVDBench authors. The card is empty, so names are **unverified**.
- **Link:** https://huggingface.co/datasets/AIGVDBench/AIGVDBench
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/
- **Use:** AI examples from 6 image-to-video models (EasyAnimate, LTX, Pyramid-Flow, SEINE, SVD, VideoCrafter) and 11 text-to-video models (AccVideo, AnimateDiff, CogVideoX 1.5, EasyAnimate, IPOC, LTX, Open-Sora, Pyramid-Flow, RepVideo, VideoCrafter, Wan2.1), and the dataset's real clips. The closed-model groups were not used: they are the official test split, and the Luma group is excluded by its provider's terms.

### Physics-IQ Verified (group `physiq-real-human`; also the conditioning frames behind `kandinsky-wm-ai` and the Rapidata physics clips)
- **Title:** Physics-IQ Verified, built on "Do generative video models understand physical principles?"
- **Creators:** Tim Rädsch, Yuki M. Asano, Hilde Kuehne, Stefan Bauer, Priyank Jaini, Robert Geirhos, Carsten T. Lüth (Physics-IQ Verified, 2026); Saman Motamed, Laura Culp, Kevin Swersky, Priyank Jaini, Robert Geirhos (Physics-IQ, Google DeepMind / INSAIT)
- **Link:** https://huggingface.co/datasets/Anates-Labs-Research/Physics-IQ-Verified
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/
- **Use:** 396 real clips of physical experiments.

### DeepAction v1 (6 `deepaction-*-ai` groups)
- **Title:** DeepAction, from "Human Action CLIPS: Detecting AI-generated Human Motion" (2024)
- **Creators:** Matyas Bohacek, Hany Farid
- **Link:** https://huggingface.co/datasets/faridlab/deepaction_v1
- **Licence:** CC BY 4.0 for the AI-generated videos, as stated in the card's Licensing section. https://creativecommons.org/licenses/by/4.0/
- **Use:** AI examples from AnimateDiff-Lightning, CogVideoX-5B, Runway, Stable Diffusion video, Veo (pre-release) and VideoPoet. The real (Pexels) videos were not used.

### Datapoint AI text-to-video rankings (18 `dp-*-ai` groups)
- **Title:** T2V Ranking Human Preferences: 18 Models, 91K Rankings, 3 Dimensions (2026)
- **Creator:** Datapoint AI
- **Link:** https://huggingface.co/datasets/datapointai/text-2-video-ranking-human-preferences
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/
- **Use:** AI examples from 18 text-to-video models (CogVideoX 1.5, 2B and 5B, Kling 1.6, Latte, LTX-Video 0.9.5, MagicTime, Mochi 1 preview, Open-Sora-Plan 1.3, OpenSora 1.2, Pika 2.2, Ruyi, Sora, Step-Video-T2V, Vchitect 2.0, VideoCrafter2, Wan 2.1 1.3B and 14B).

### OmniFake-SET (groups `omnifake-full-ai`, `omnifake-tampered-ai`, `omnifake-real-human`)
- **Title:** OmniFake-SET, from "Omni-Fake: Benchmarking Unified Multimodal Social Media Deepfake Detection" (CVPR 2026)
- **Creators:** the Omni-Fake authors (project page https://tianxiao1201.github.io/omni-fake-project-page/); uploaded by Zlatan-Ye. Author names are not on the card: **unverified**.
- **Link:** https://huggingface.co/datasets/Zlatan-Ye/OmniFake-SET
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/
- **Use:** fully synthetic and locally tampered videos as AI examples; the dataset's real videos as real examples.

### Sci-VBench Videos (11 `scivb-*-ai` groups)
- **Title:** Sci-VBench Videos
- **Creators:** the Sci-VBench authors. Names are not on the card: **unverified**.
- **Link:** https://huggingface.co/datasets/Sci-VBench/Sci-VBench-Videos
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/. The card adds: "Outputs of proprietary systems remain subject to their originating provider's terms of service; consult those before redistributing or using them commercially."
- **Use:** AI examples from CogVideoX 1.5 5B, Cosmos3-Nano, Gemini Omni Flash, Kling 2.6, LongCat-Video, Seedance 2.0, Sora 2, Veo 3.1, Veo 3.1 Fast, Wan 2.6 and Wan2.2 5B. The HunyuanVideo 1.5, LTX-2, LTX-2.3 and MiniMax-H3 outputs were not used. The Cosmos3-Nano clips are **Built on NVIDIA Cosmos**.

### Rapidata image-to-video benchmarks (the `rapid-*-ai` groups whose rows come from assets.rapidata.ai, and `rapid-gt-human`)
- **Titles and creators:**
  - image-to-video-physics-human-feedback-benchmark: Elias Teikari, James Kennedy, Jorge Paravicini, Aniruddha Sundararajan, Manuel Tollis, Karl Vikat, Jason Corkill (Rapidata), 2026. DOI 10.57967/hf/10986
  - image-to-video-realism-human-feedback-benchmark: Lino Giger, Alex Caldarone, Deli Lin, Aniruddha Sundararajan, Elias Teikari, Karl Vikat, Marian Kannwischer (Rapidata), 2026
  - image-to-video-camera-movement-human-feedback-benchmark: Karl Vikat, Lino Giger, James Kennedy, Deli Lin, Mohamed Sadek Saadi, Aniruddha Sundararajan, Marian Kannwischer (Rapidata), 2026
  - image-to-video-relative-camera-movement-human-feedback-benchmark: Karl Vikat, Alex Caldarone, James Kennedy, Deli Lin, Jorge Paravicini, Manuel Tollis, Jason Corkill (Rapidata), 2026
  - image-to-video-robot-manipulation-human-feedback-benchmark: Karl Vikat, Lino Giger, Deli Lin, Fayçal M'Hamdi, Jorge Paravicini, Aniruddha Sundararajan, Mads Kuhlmann-Joergensen (Rapidata), 2026
- **Links:** https://huggingface.co/datasets/Rapidata/image-to-video-physics-human-feedback-benchmark, https://huggingface.co/datasets/Rapidata/image-to-video-realism-human-feedback-benchmark, https://huggingface.co/datasets/Rapidata/image-to-video-camera-movement-human-feedback-benchmark, https://huggingface.co/datasets/Rapidata/image-to-video-relative-camera-movement-human-feedback-benchmark, https://huggingface.co/datasets/Rapidata/image-to-video-robot-manipulation-human-feedback-benchmark
- **Licence:** CC BY 4.0 on each card (https://creativecommons.org/licenses/by/4.0/), for the human annotations and the creators' own prompts and reference clips. The cards add that "Generated videos are outputs of third-party models and are governed by the terms of use of each respective model provider." Further card notes: the physics scenarios and ground-truth recordings "come from Physics-IQ ... and remain under the terms of that benchmark"; the camera-movement input stills are Pexels and Pixabay photographs "used under their respective licenses"; the relative-camera-movement input stills are "Third-party photographs, included for research and evaluation purposes; rights remain with their respective owners"; the robot start frames come from NVIDIA DreamGen Bench / PhysicalAI-Robotics-GR00T-Eval (CC BY 4.0).
- **Use:** generated clips as AI examples. Our rows do not record which of the five sets each clip came from. Physics-IQ ground-truth recordings (`rapid-gt-human`) as real examples. Grok Imagine, Luma, MiniMax-H3, FLUX 3 and HappyHorse 1.1 clips were not used for training. The Cosmos clips (`rapid-cosmos-*`) are **Built on NVIDIA Cosmos**.

### SoraVideo (group `soraexport-sora-ai`)
- **Title:** SoraVideo, an archive of every generation from the author's Sora account
- **Creator:** ShiyumeMeguri
- **Link:** https://huggingface.co/datasets/ShiyumeMeguri/SoraVideo
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/
- **Use:** 814 Sora app exports as AI examples.

### NVIDIA PhysicalAI Human-1M, 100K-hour open slice (group `h1m-ego-human`)
- **Title:** Human-1M: Scaling Physical AI through Human Experience (PhysicalAI-Human-1M-100K)
- **Creator:** NVIDIA
- **Link:** https://huggingface.co/datasets/nvidia/PhysicalAI-Human-1M-100K
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/legalcode ("Ready for commercial and non-commercial use")
- **Use:** 6,814 real egocentric clips.

### MEVA (group `meva-cctv-human`)
- **Title:** MEVA dataset
- **Creators:** Kitware, Inc., for the IARPA DIVA program
- **Link:** https://mevadata.org (files from the public bucket https://mevadata-public-01.s3.amazonaws.com)
- **Licence:** CC BY 4.0. https://creativecommons.org/licenses/by/4.0/. Each row names the camera, site and date.
- **Use:** 2,000 real surveillance-camera clips.

### YouTube UGC dataset (group `ytugc-human`, and YouTube UGC rows inside the decoder twins)
- **Title:** YouTube UGC dataset
- **Creators:** Google (dataset). Videos by the YouTube channels named in each row.
- **Link:** https://storage.googleapis.com/ugc-dataset (attribution file: https://storage.googleapis.com/ugc-dataset/ATTRIBUTION)
- **Licence:** per clip, as listed in the dataset's ATTRIBUTION file: CC BY (https://creativecommons.org/licenses/by/4.0/) or CC0. Each row keeps the title, channel and licence.
- **Use:** 1,037 real 20-second excerpts.

### YouTube SFV+HDR dataset (group `ytsfv-human`)
- **Title:** YouTube SFV+HDR (short-form video) dataset
- **Creators:** Google (dataset). Videos by the YouTube channels named in each row.
- **Link:** https://storage.googleapis.com/shorts-hdr-dataset (attribution file: https://storage.googleapis.com/shorts-hdr-dataset/ATTRIBUTION)
- **Licence:** per clip, as listed in the dataset's ATTRIBUTION file: CC BY (https://creativecommons.org/licenses/by/4.0/) or CC0. Each row keeps the title, channel and licence.
- **Use:** 3,595 real short-form clips.

### Blender Studio open movies (group `hardreal-blender-human`)
- **Title:** Blender open movies (for example Sprite Fright, Spring and Singularity), via blender-open-movies-media
- **Creators:** Blender Studio (studio.blender.org); Hugging Face compilation by LittleNyima
- **Link:** https://huggingface.co/datasets/LittleNyima/blender-open-movies-media
- **Licence:** the compilation is "mixed-license". Only films under CC BY 4.0 were used (https://creativecommons.org/licenses/by/4.0/). Each row names its film.
- **Use:** 1,100 computer-animated clips as real (human-made, not AI) examples.

### Screen recordings (group `hardreal-screenrec-human`)
- **Titles and creators:** Screen Recording Datasets (humyn-labs); flight-booking-screen-recording (HumynLabs); Flight Booking, Food Delivery, Hotel Booking and Quick Commerce Grocery App Screen Recording Datasets (ijlewis); screen-recordings (nils-holmberg)
- **Links:** https://huggingface.co/datasets/humyn-labs/ScreenRecording-Datasets, https://huggingface.co/datasets/HumynLabs/flight-booking-screen-recording, https://huggingface.co/datasets/ijlewis/Flight_Booking_App_Screen_Recording_Dataset, https://huggingface.co/datasets/ijlewis/Food_Delivery_App_Screen_Recording_Dataset, https://huggingface.co/datasets/ijlewis/Hotel_Booking_Screen_Recording_Dataset, https://huggingface.co/datasets/ijlewis/Quick_Commerce_Grocery_App_Screen_Recording_Dataset, https://huggingface.co/datasets/nils-holmberg/screen-recordings
- **Licence:** CC BY 4.0 (all). https://creativecommons.org/licenses/by/4.0/
- **Use:** 537 real screen-recording clips.

### Prelinger Archives home movies (24 clips in group `hardreal-prelinger-human`)
- **Title:** Prelinger Archives films on the Internet Archive ("Home Movies: Can ..." series), via Prelinger Archives Open License Videos
- **Creators:** Prelinger Archives (Internet Archive); Hugging Face compilation by Daniel van Strien, 2025
- **Link:** https://huggingface.co/datasets/davanstrien/prelinger-archives-open. Each row gives the film's archive.org page.
- **Licence:** CC BY 3.0. https://creativecommons.org/licenses/by/3.0/
- **Use:** 24 real archival home-movie clips. The other 1,076 Prelinger clips are public domain (section 4).

---

## 3. Other sources with notice terms

### NASA Image and Video Library (group `nasa-human`)
- **Creator:** NASA (the centre is named in each row)
- **Link:** https://images.nasa.gov. Each row gives its `images.nasa.gov/details/<id>` page.
- **Terms:** NASA media are generally not copyrighted in the United States (NASA Media Usage Guidelines). Use implies no endorsement by NASA. Items whose description mentions copyright or courtesy credit were skipped, and 150 clips that look computer-generated were not trained on.
- **Use:** 4,964 real clips: briefings, launches, interviews, b-roll.

### "Built on NVIDIA Cosmos"
Clips made with NVIDIA Cosmos models (NVIDIA Open Model License) are in these training groups: `jz-cosmos25-i2v-hot3d-ai`, `rapid-cosmos-2-5-ai`, `rapid-cosmos-3-nano-ai`, `rapid-cosmos-3-super-ai`, `rapid-cosmos-predict-2-5-ai` and `scivb-cosmos3-nano-ai`. Built on NVIDIA Cosmos.

### Machine-generated content
Every clip with `label = ai` is machine-generated. Some come from LTX-Video models (`talk-ltx2b-ai`, `aigvd-aigvdbench-i2v-ltx-ai`, `aigvd-aigvdbench-t2v-ltx-ai`, `dp-ltx-video-0-9-5-ai`, `genbuster-ltxvideo-ai`). The LTXV Open Weights License asks that outputs be labelled as machine-generated, and we label all LTX output that way.

---

## 4. Other sources (CC0, public domain, MIT, Apache-2.0; attribution not required for the model)

**Real clips**
- GenBuster-200K-mini real clips (l8cv/GenBuster-200K-mini; MIT), group `genbuster-real-human`. Card is empty; creators **unverified**.
- Prelinger Archives films marked public domain (1,076 clips), via davanstrien/prelinger-archives-open (compilation licence "mixed-open"), group `hardreal-prelinger-human`. Each row gives its archive.org page.
- Sunain gameplay captures (Sunain-Labs/sunain-gameplay; Apache-2.0), group `hardreal-game-human`.
- UK Road DashCam (aap9002/UK-Road-DashCam; MIT) and Stereo Road Curvature Dashcam (aap9002/Stereo-Road-Curvature-Dashcam; CC0-1.0), group `hardreal-dashcam-human`.

**AI clips**
- GenBuster-200K-mini (l8cv; MIT): CogVideoX, EasyAnimate and LTX-Video clips, groups `genbuster-*-ai`.
- Rapidata text-to-video and image-to-video preference sets (Rapidata; Apache-2.0): the image-to-video-human-preference-seedance-1-pro, text-2-video-Rich-Human-Feedback, text-2-video-human-preferences-moonvalley-marey, text-2-video-human-preferences-veo3.1 sets (https://huggingface.co/datasets/Rapidata/<set>). Also GIF previews from the Sora 2, Sora 2 Pro, Kling 2.1 Master and Hailuo 02 / Marey sets (Apache-2.0). Rapidata's Ray2 (Luma) clips were not used for training.
- Alaya-EVOKE VBench videos (SII-YuanyangYin/Evoke_vbench; Apache-2.0), made with AlayaLab/Evoke (Apache-2.0; Yuanyang Yin et al., "Alaya-EVOKE: From Linear-Scaling Supervision to Endless World", 2026), groups `evoke-ai` and `evoke-i2v-ai`. The image-to-video clips start from the VBench image suite, whose licence is **unverified**.
- Kandinsky-WM 1.0 Physics-IQ Verified (Messimm/Kandinsky-WM-1.0-Physics-IQ-Verified; Apache-2.0), group `kandinsky-wm-ai`. Made with kandinskylab/Kandinsky-WM-1.0-I2V-5s-PH (MIT card) from Physics-IQ frames (CC BY 4.0).
- Kling AI videos (bitmind/klingai-videos; Apache-2.0), taken from nyuuzyou/klingai (CC0-1.0), group `klingai-kling-v1-ai`.
- Wan2.1-T2V-14B 2k (NZC415/wan2.1_t2v_14b_2k; Apache-2.0), group `nzc-wan21-14b-ai`.
- Ovi JavisBench 2 s (AhnADB/ovi-javisbench-2s; Apache-2.0), made with Ovi by Character.AI; prompts from JavisVerse/JavisBench (MIT), group `ovi-javis-ai`.
- VideoGen-RewardBench (KlingTeam/VideoGen-RewardBench; Apache-2.0; Jie Liu et al., "Improving Video Generation with Human Feedback", 2025). Its clips come from VideoGen-Eval (AILab-CVC); the VideoGen-Eval licence is **unverified**. Ten `rewardbench-*-ai` groups; Luma clips not used.
- Seedance 1.5 Pro generations (sonnymushroom/seedance1.5pro_gen; Apache-2.0 tag, empty card), group `seedance15-ai`. The generator is named only by the repo name: **unverified**. Its MiniMax-H3 part was not used.
- VisPhyWorld generated videos (TIGER-Lab/VisPhyWorld-Sub-Generated-Videos; MIT; Jiarong Liang, Max Ku, Ka-Hei Hui, Ping Nie, Wenhu Chen, "VisPhyWorld: Probing Physical Reasoning via Code-Driven Video Reconstruction", 2026), groups `visphy-*-ai`.
- Veo 3.1 robot-data augmentations (sou35/vla-data-aug-veo31-test; MIT), group `vla-veo31-ai`.

---

## 5. Made by GPTTrace

These clips were generated by GPTTrace with open-weight models. Each row in nakas/gpttrace-video-v1 records the model and, where the clip starts from a real video, the source clip id.

| Group | Generator | Generator licence | Input |
|---|---|---|---|
| `gen-wan21-ai` | Wan-AI/Wan2.1-T2V-1.3B-Diffusers | Apache-2.0 | text prompts |
| `gen-wan22a14b-ai` | Wan-AI/Wan2.2-T2V-A14B-Diffusers with the lightx2v Wan2.2-Lightning 4-step LoRA | Apache-2.0 | text prompts |
| `gen-helios-ai` | BestWishYsh/Helios-Distilled (based on Wan2.1-T2V-14B, Wan VAE) | Apache-2.0 | text prompts |
| `gen-wan22a14b-i2v-ai` | Wan-AI/Wan2.2-I2V-A14B-Diffusers with the Wan2.2-Lightning 4-step LoRA | Apache-2.0 | first frames of real clips from GenBuster-200K-mini (MIT) and FineVideo (CC BY) |
| `talk-ltx2b-ai` | Lightricks/LTX-Video-0.9.5 | LTX-Video 0.9.5 Open RAIL-M (2025-03-05) | first frames of FineVideo talking clips (CC BY) |
| `talk-wan22a14b-i2v-ai` | Wan-AI/Wan2.2-I2V-A14B-Diffusers with the Wan2.2-Lightning 4-step LoRA | Apache-2.0 | first frames of FineVideo talking clips (CC BY) |
| `swap-vace-ai` | Wan-AI/Wan2.1-VACE-14B-diffusers (the factory also loads the lightx2v/Wan2.1-Distill-Loras 4-step LoRA when it can), person reference images from black-forest-labs/FLUX.1-schnell | Apache-2.0 (all three) | FineVideo clips (CC BY); the person is masked and redrawn as a synthetic person |
| `vvae-wan21-ai`, `vvae-wan22-ai`, `vvae-cogx-ai`, `vvae-mochi-ai` | the video autoencoders of Wan2.1-T2V-1.3B, Wan2.2-TI2V-5B, CogVideoX-2b and Mochi 1 preview: each real clip is encoded and decoded | Apache-2.0 (all four) | real clips from GenBuster-200K-mini (MIT), FineVideo (CC BY), OmniFake-SET (CC BY 4.0), YouTube UGC (CC BY), the dashcam sets (MIT / CC0) and the screen-recording sets (CC BY 4.0) |

Text prompts came from the Rapidata preference sets above (Apache-2.0) and a GPTTrace prompt list. The unchanged source clips of the decoder twins are kept as real examples (`vvae-twin-human`). Real clips that an earlier GPTTrace model scored wrongly are re-used in `hardneg-real-human`. They are copies of rows from the FineVideo, GenBuster, AIGVDBench, OmniFake, Physics-IQ, Rapidata ground-truth, dashcam, screen-recording, game, Blender and Prelinger groups and the decoder twins. These two groups add no new source. CC BY source clips are credited by the channel, title and page stored with each row, or by the source id in the row's `src` field.

**Not used for v8.** The public dataset also holds groups that v8 did not train on: GPTTrace-made decoder twins from 13 more autoencoders (`vvae8-*`), image-to-video and talking-head clips made in the v8 work (`i2v8-*`, `talk8-twin-human`), Gemini clips made in Google AI Studio (`aistudio-omni-ai`), hard-example copies (`hardfake-v8-ai`, `hardreal-v8-human`), Kandinsky 6.0 Lite clips (`gen-k6lite-ai`, excluded because the model ships the HunyuanVideo VAE), and third-party clips excluded by their providers' terms (Grok Imagine, Luma, MiniMax-H3, FLUX 3) or kept for testing (AIGVDBench test split, HappyHorse 1.1). Real-person deepfakes from the v8 work are in a separate gated dataset and were not used either.

All clips listed above were normalised and re-encoded for training. None are redistributed with the model.
