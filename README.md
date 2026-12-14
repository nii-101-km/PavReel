# PavReel

Version: **0.1.0**

*Open-source non-linear latent video editor.*

A local application for generating and assembling video clips with ComfyUI.

## Demo

https://github.com/user-attachments/assets/f094d961-39b7-4f7f-853e-785f771eb9ad

[Download the original video](demo/misha_pavlusha.mp4) · 31 seconds

The experiment uses seven LTX-2.5 clips at 1024×1024 and 24 fps. Two joins with right latent guides are assembled with overlap removal and smoothing.

[Experiment details and reproduction](demo/experiment.md) · [Saved project](demo/project/)

## Getting started

PavReel requires Python 3.10+, `ffmpeg`, and a running local ComfyUI installation with LTX-2.5 models. Install the ComfyUI KJNodes package and the node in [ComfyUI LTX Latent Continuation](https://github.com/nii-101-km/comfyui-ltx-latent-continuation) by copying its folder into `ComfyUI/custom_nodes`, then restart ComfyUI.

```bash
python3 app.py
```

Open `http://127.0.0.1:8765`. In project settings, enter the ComfyUI address and folder. Create a project in a separate folder and import a folder of images. If present, `01.txt` supplies the prompt for the transition from `01.png` to the next image. Configure variants and select them for generation.

PavReel saves projects automatically. Generations, images, videos and latents are stored in the project folder. Variants are shared across columns, so selecting a generation affects every occurrence of that variant.

Latent continuation is used when the boundary images match and the previous selected result has a latent. During assembly, overlap is handled for selected results with a compatible left latent and for internal joins with a three-element right guide. A purple line indicates a matching latent; red indicates a different source latent. Video with sound requires a working system `ffmpeg`.

In each variant, enable the left and/or right latent and choose the number of latent elements for each selected side (default: 1). Optionally skip the image guide on a side when its latent is used. A right latent requires a completed next variant with a matching boundary image and compatible video settings. Anchoring does not guarantee seamless decoded frames; inspect the montage.

## Working with clips

1. Import a folder containing at least two PNG, JPEG, WebP or BMP images. Images are sorted by filename and each adjacent pair becomes a variant on the timeline.
2. Open a variant to set its images, prompt, duration and latent guides. Select variants and click **Generate selected**. Generation follows the timeline order.
3. Choose a saved generation in the variant settings. Regeneration creates another result, and selecting it updates every column using that variant.
4. Click a clip to preview it. Set the project filter in Settings, then click **Assemble video** to export the selected results.

## Creating a loop

Select completed first and last clips with matching boundary images and video settings. In the last variant, enable **Use right latent**, select one to three latent elements, and regenerate it using the selected first clip as its guide. Enable **Use left latent** when the last clip should continue from its preceding clip.

Click **Decode loop with last latent** on the toolbar. PavReel decodes the loop boundary with the last clip as context, searches for matching frames, blends the insertion boundaries and saves a separate assembled video with audio. The result appears at the bottom of the window. Run the operation again after changing the selected first or last generation, and review the resulting picture and sound at the loop boundary.

## About

Developed beneath the cupboard, under the auspices of the Order of the Three Bottle Caps.
