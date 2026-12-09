# Demo experiment

The video contains seven LTX-2.5 clips. The initial reference was provided for the experiment; the other images were prepared with Qwen Image 2.1, including the corrected frame with an empty spoon. The selected videos, images and latents are included in the project.

- Resolution: 1024×1024 at 24 fps. Each source clip is five seconds long.
- Diffusion model: `ltx-2.5-22b-distilled-transformer-nvfp4-comfy-v2.safetensors`.
- Text encoder: `gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors`.
- VAE: `ltx-2.5-video-vae-bf16.safetensors` and `ltx-2.5-audio-vae-bf16.safetensors`.
- Sampler: Euler ancestral, eta 0, CFG 1, sigmas: `1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0`.
- Variant 2 was generated with one left latent element; variant 3 used three elements on each side. The tea transition uses three right latent elements from the next clip. The project records the history and settings for each result.
- For each of the two internal joins with a three-element right guide, the assembler accounts for a 25-frame overlap and applies a four-frame fade. Other joins use their recorded relationships and overlap settings.

## Rebuild the video

Open `demo/project` in PavReel and click **Assemble video**, or run `python3 demo/rebuild_demo.py` from the repository root. The result appears in `demo/project/exports`. Assembly requires the included clips and a system installation of ffmpeg; models are only required for new generations.

Prompts, seeds, dimensions and relationships between selected results are stored in `project/project.json`. Some results were created from older versions of neighboring clips; the saved references preserve that history. New generations may differ depending on software versions and hardware.

## Clip seeds

1. `4486131309950760047` — Variant 1
2. `1545087513369266638` — Variant 2
3. `7458585564109886512` — Variant 3
4. `7036851710635026198` — Tea transition
5. `7522043875656925267` — Variant 6
6. `2874329361659208666` — Variant 7
7. `605750909829156846` — Variant 8
