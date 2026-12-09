from comfy_api.latest import ComfyExtension, io
from comfy_extras.nodes_lt import LTXVAddGuide, get_noise_mask


class LTXVOptionalLatentGuide(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="LTXVOptionalLatentGuide",
            display_name="LTXV Optional Latent Guide",
            category="conditioning/video_models",
            inputs=[
                io.Conditioning.Input("positive"),
                io.Conditioning.Input("negative"),
                io.Vae.Input("vae"),
                io.Latent.Input("latent"),
                io.Image.Input("first_frame"),
                io.Int.Input("tail_length", default=4, min=1, max=1024),
                io.Latent.Input("guiding_latent", optional=True),
            ],
            outputs=[io.Conditioning.Output(), io.Conditioning.Output(), io.Latent.Output()],
        )

    @classmethod
    def execute(cls, positive, negative, vae, latent, first_frame, tail_length, guiding_latent=None):
        if guiding_latent is None:
            return LTXVAddGuide.execute(positive, negative, vae, latent, first_frame, 0, 0.7)
        tail = guiding_latent["samples"][:, :, -tail_length:]
        samples, noise_mask = LTXVAddGuide.replace_latent_frames(latent["samples"], get_noise_mask(latent), tail, 0, 1.0)
        result = latent.copy()
        result["samples"] = samples
        result["noise_mask"] = noise_mask
        return io.NodeOutput(positive, negative, result)


class LTXVLatentEndGuide(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="LTXVLatentEndGuide",
            display_name="LTXV Latent End Guide",
            category="conditioning/video_models",
            inputs=[
                io.Latent.Input("latent"),
                io.Latent.Input("guiding_latent"),
                io.Int.Input("guide_start", default=1, min=0, max=1024),
                io.Int.Input("guide_length", default=3, min=1, max=1024),
            ],
            outputs=[io.Latent.Output()],
        )

    @classmethod
    def execute(cls, latent, guiding_latent, guide_start, guide_length):
        target = latent["samples"]
        guide = guiding_latent["samples"][:, :, guide_start:guide_start + guide_length]
        if guide.shape[2] != guide_length:
            raise ValueError("The guiding latent does not contain the requested elements.")
        if guide_length >= target.shape[2]:
            raise ValueError("The target latent must have at least one unpinned element.")
        samples, noise_mask = LTXVAddGuide.replace_latent_frames(target, get_noise_mask(latent), guide, target.shape[2] - guide_length, 1.0)
        result = latent.copy()
        result["samples"] = samples
        result["noise_mask"] = noise_mask
        return io.NodeOutput(result)


class LatentContinuationExtension(ComfyExtension):
    async def get_node_list(self):
        return [LTXVOptionalLatentGuide, LTXVLatentEndGuide]


async def comfy_entrypoint():
    return LatentContinuationExtension()
