import numpy as np
import torch
from PIL import Image


# ─── 工具函数 ───────────────────────────────────────────────


def _hex_to_rgb(hex_str: str) -> tuple:
    """将十六进制颜色字符串转换为 (R, G, B) 元组。"""
    hex_str = hex_str.strip().lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join(c * 2 for c in hex_str)
    if len(hex_str) != 6:
        raise ValueError(f"无效的十六进制颜色: #{hex_str}")
    return (
        int(hex_str[0:2], 16),
        int(hex_str[2:4], 16),
        int(hex_str[4:6], 16),
    )


# PIL 插值方法映射
_RESAMPLE_METHODS = {
    "nearest-exact": Image.Resampling.NEAREST,
    "bilinear": Image.Resampling.BILINEAR,
    "bicubic": Image.Resampling.BICUBIC,
    "lanczos": Image.Resampling.LANCZOS,
}


def _tensor_to_pil(img: torch.Tensor) -> Image.Image:
    """ComfyUI IMAGE 单帧 (H, W, 3) float32 0..1 → PIL RGB。"""
    arr = img.detach().cpu().numpy()
    arr = np.clip(arr * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _pil_to_tensor(pil_img: Image.Image) -> torch.Tensor:
    """PIL RGB → (H, W, 3) float32 0..1。"""
    arr = np.array(pil_img.convert("RGB")).astype(np.float32) / 255.0
    return torch.from_numpy(arr)


# ─── 核心处理 ───────────────────────────────────────────────


def _resize_fill(
    pil_img: Image.Image,
    width: int,
    height: int,
    image_ratio: float,
    fill_color: tuple,
    resample,
) -> Image.Image:
    """
    将图片等比缩放后居中放置在纯色画布上。

    1. 计算图片允许的最大区域 = (width * ratio, height * ratio)
    2. 原图等比 contain 缩放到该区域
    3. 创建 width × height 纯色画布，居中粘贴
    """
    src_w, src_h = pil_img.size

    # 图片允许的最大区域
    max_w = max(1, int(width * image_ratio))
    max_h = max(1, int(height * image_ratio))

    # 等比 contain 缩放
    scale = min(max_w / src_w, max_h / src_h)
    new_w = max(1, int(src_w * scale))
    new_h = max(1, int(src_h * scale))

    resized = pil_img.resize((new_w, new_h), resample=resample)

    # 创建画布并居中粘贴
    canvas = Image.new("RGB", (width, height), fill_color)
    paste_x = (width - new_w) // 2
    paste_y = (height - new_h) // 2
    canvas.paste(resized, (paste_x, paste_y))

    return canvas


# ─── ComfyUI 节点 ──────────────────────────────────────────


class ImageResizeFillBackgroundNode:
    """将图像等比缩放并用纯色背景填充到指定尺寸，支持按比例缩小居中。"""

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),
                "width": ("INT", {"default": 512, "min": 1, "max": 8192, "step": 1}),
                "height": ("INT", {"default": 512, "min": 1, "max": 8192, "step": 1}),
                "image_ratio": (
                    "FLOAT",
                    {"default": 1.0, "min": 0.1, "max": 1.0, "step": 0.05},
                ),
                "fill_color": ("STRING", {"default": "#FFFFFF"}),
                "method": (
                    ["nearest-exact", "bilinear", "bicubic", "lanczos"],
                    {"default": "nearest-exact"},
                ),
            }
        }

    RETURN_TYPES = ("IMAGE", "INT", "INT")
    RETURN_NAMES = ("image", "WIDTH", "HEIGHT")
    FUNCTION = "process"
    CATEGORY = "image/transform"

    def process(
        self,
        image: torch.Tensor,
        width: int,
        height: int,
        image_ratio: float,
        fill_color: str,
        method: str,
    ):
        if not isinstance(image, torch.Tensor):
            raise TypeError("image 必须是 torch.Tensor")
        if image.ndim != 4 or image.shape[-1] != 3:
            raise ValueError(f"image 必须是 [B,H,W,3]，实际: {tuple(image.shape)}")

        rgb = _hex_to_rgb(fill_color)
        resample = _RESAMPLE_METHODS.get(method, Image.Resampling.NEAREST)

        batch_size = image.shape[0]
        out_list = []

        for i in range(batch_size):
            pil_in = _tensor_to_pil(image[i])
            pil_out = _resize_fill(pil_in, width, height, image_ratio, rgb, resample)
            out_list.append(_pil_to_tensor(pil_out))

        out = torch.stack(out_list, dim=0)  # (B, H, W, 3)
        return (out, width, height)


# ─── 注册 ──────────────────────────────────────────────────

NODE_CLASS_MAPPINGS = {
    "ImageResizeFillBackground": ImageResizeFillBackgroundNode,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "ImageResizeFillBackground": "Image Resize Fill Background",
}
