import os
import random
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

import comfy.utils
import folder_paths
from comfy import model_management
from nodes import MAX_RESOLUTION


class IhorResize:

    UPSCALE_METHODS = ["nearest-exact", "bilinear", "area", "bicubic", "lanczos"]
    RESIZE_MODES = ["resize", "longest side", "smallest side"]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),
                "upscale_method": (cls.UPSCALE_METHODS,),
                "resize_mode": (cls.RESIZE_MODES,),
                "target_side": ("INT", {"default": 1024, "min": 1, "max": MAX_RESOLUTION, "step": 1}),
                "width": ("INT", {"default": 1024, "min": 1, "max": MAX_RESOLUTION, "step": 1}),
                "height": ("INT", {"default": 1024, "min": 1, "max": MAX_RESOLUTION, "step": 1}),
                "show_preview": ("BOOLEAN", {"default": True}),
            },
            "optional": {
                "mask": ("MASK",),
                "upscale_model": ("UPSCALE_MODEL",),
            },
            "hidden": {
                "prompt": "PROMPT",
                "extra_pnginfo": "EXTRA_PNGINFO",
            },
        }

    RETURN_TYPES = ("IMAGE", "MASK", "INT", "INT")
    RETURN_NAMES = ("image", "mask", "height", "width")
    FUNCTION = "execute"
    OUTPUT_NODE = True
    CATEGORY = "image/transform"

    def execute(
        self,
        image,
        upscale_method,
        resize_mode,
        target_side,
        width,
        height,
        show_preview,
        mask=None,
        upscale_model=None,
        prompt=None,
        extra_pnginfo=None,
    ):
        # image tensor shape: (B, H, W, C)
        orig_h = image.shape[1]
        orig_w = image.shape[2]

        # Compute target dimensions
        if resize_mode == "longest side":
            out_w, out_h = self._calc_longest_side(orig_w, orig_h, target_side)
        elif resize_mode == "smallest side":
            out_w, out_h = self._calc_smallest_side(orig_w, orig_h, target_side)
        else:
            out_w, out_h = width, height

        # AI upscale when target is larger than source and model is provided
        if upscale_model is not None and (out_w > orig_w or out_h > orig_h):
            image = self._ai_upscale(image, upscale_model)

        # Interpolation resize to exact target dimensions
        samples = image.movedim(-1, 1)  # (B, H, W, C) -> (B, C, H, W)
        samples = comfy.utils.common_upscale(samples, out_w, out_h, upscale_method, "disabled")
        image = samples.movedim(1, -1)  # (B, C, H, W) -> (B, H, W, C)

        # Resize or create mask
        if mask is not None:
            mask = self._resize_mask(mask, out_w, out_h)
        else:
            mask = torch.zeros((1, out_h, out_w), dtype=torch.float32, device="cpu")

        result = (image, mask, out_h, out_w)

        if show_preview:
            previews = self._save_previews(image)
            return {"ui": {"images": previews}, "result": result}

        return result

    @staticmethod
    def _calc_longest_side(orig_w, orig_h, target):
        if orig_w >= orig_h:
            new_w = target
            new_h = max(1, round((orig_h / orig_w) * target))
        else:
            new_h = target
            new_w = max(1, round((orig_w / orig_h) * target))
        return new_w, new_h

    @staticmethod
    def _calc_smallest_side(orig_w, orig_h, target):
        if orig_w <= orig_h:
            new_w = target
            new_h = max(1, round((orig_h / orig_w) * target))
        else:
            new_h = target
            new_w = max(1, round((orig_w / orig_h) * target))
        return new_w, new_h

    @staticmethod
    def _save_previews(image):
        temp_dir = folder_paths.get_temp_directory()
        prefix = "_ihor_resize_" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(6))
        results = []
        for idx, frame in enumerate(image):
            arr = np.clip(255.0 * frame.cpu().numpy(), 0, 255).astype(np.uint8)
            img = Image.fromarray(arr)
            filename = f"{prefix}_{idx:04}.png"
            img.save(os.path.join(temp_dir, filename), compress_level=1)
            results.append({"filename": filename, "subfolder": "", "type": "temp"})
        return results

    @staticmethod
    def _ai_upscale(image, upscale_model):
        device = model_management.get_torch_device()

        memory_required = model_management.module_size(upscale_model.model)
        memory_required += (512 * 512 * 3) * image.element_size() * max(upscale_model.scale, 1.0) * 384.0
        memory_required += image.nelement() * image.element_size()
        model_management.free_memory(memory_required, device)

        upscale_model.to(device)
        in_img = image.movedim(-1, -3).to(device)  # (B, H, W, C) -> (B, C, H, W)

        tile = 512
        overlap = 32
        oom = True

        try:
            while oom:
                try:
                    steps = in_img.shape[0] * comfy.utils.get_tiled_scale_steps(
                        in_img.shape[3], in_img.shape[2],
                        tile_x=tile, tile_y=tile, overlap=overlap,
                    )
                    pbar = comfy.utils.ProgressBar(steps)
                    s = comfy.utils.tiled_scale(
                        in_img,
                        lambda a: upscale_model(a),
                        tile_x=tile, tile_y=tile,
                        overlap=overlap,
                        upscale_amount=upscale_model.scale,
                        pbar=pbar,
                    )
                    oom = False
                except model_management.OOM_EXCEPTION as e:
                    tile //= 2
                    if tile < 128:
                        raise e
        finally:
            upscale_model.to("cpu")

        return torch.clamp(s.movedim(-3, -1), min=0.0, max=1.0)

    @staticmethod
    def _resize_mask(mask, out_w, out_h):
        # mask: (B, H, W) -> add channel -> (B, 1, H, W)
        mask_4d = mask.unsqueeze(1)
        resized = F.interpolate(
            mask_4d,
            size=(out_h, out_w),
            mode="bilinear",
            align_corners=False,
        )
        return resized.squeeze(1)  # (B, out_h, out_w)
