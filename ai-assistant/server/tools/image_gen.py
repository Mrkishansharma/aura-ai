"""
Image Generation — generate images from text prompts using Stable Diffusion
(via the 'diffusers' library from Hugging Face). 100% local, free, open-source.

First run:  automatically downloads the model (~4 GB) from Hugging Face.
GPU (CUDA): ~10-30 seconds per image.
CPU only:   ~5-15 minutes per image (slow but works).

Model is cached in memory after the first call — subsequent calls are fast.

Required packages (already in requirements.txt):
    diffusers, transformers, torch, accelerate, Pillow
"""

import io
import asyncio
from server.config import (
    IMAGE_GEN_MODEL, IMAGE_GEN_STEPS,
    IMAGE_GEN_WIDTH, IMAGE_GEN_HEIGHT,
    get_logger,
)

logger = get_logger(__name__)

# Lazy-loaded pipeline — loaded once on first generation request.
_pipeline = None
_pipeline_device = None


def _load_pipeline():
    """Load the Stable Diffusion pipeline (blocking). Called in executor."""
    global _pipeline, _pipeline_device
    if _pipeline is not None:
        logger.debug("Reusing cached diffusion pipeline on device=%s", _pipeline_device)
        return _pipeline

    logger.info("Loading image generation model: %s", IMAGE_GEN_MODEL)
    try:
        import torch
        from diffusers import StableDiffusionPipeline
    except ImportError as e:
        raise ImportError(
            "Image generation requires extra packages. Install them:\n"
            "  pip install diffusers transformers torch accelerate Pillow\n"
            f"Original error: {e}"
        )

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32

    logger.info(
        "Initializing Stable Diffusion pipeline: device=%s, dtype=%s, model=%s",
        device, dtype, IMAGE_GEN_MODEL,
    )
    logger.warning(
        "First run will download ~4 GB model from Hugging Face. "
        "Subsequent runs use the local cache."
    ) if not _pipeline else None

    pipe = StableDiffusionPipeline.from_pretrained(
        IMAGE_GEN_MODEL,
        torch_dtype=dtype,
        safety_checker=None,        # Disable NSFW filter (it adds latency; enable if needed)
        requires_safety_checker=False,
    )
    pipe = pipe.to(device)

    # Memory optimization for CPU / low-VRAM GPU
    if device == "cpu":
        logger.info("CPU mode: enabling attention slicing for lower RAM usage")
        pipe.enable_attention_slicing()

    _pipeline = pipe
    _pipeline_device = device
    logger.info("Diffusion pipeline ready on device=%s", device)
    return _pipeline


def _run_generation(prompt: str, negative_prompt: str, steps: int, width: int, height: int) -> bytes:
    """Run Stable Diffusion inference (blocking). Returns PNG bytes."""
    pipe = _load_pipeline()
    logger.info(
        "Generating image: steps=%d, size=%dx%d, prompt='%s'",
        steps, width, height, prompt[:80],
    )
    result = pipe(
        prompt=prompt,
        negative_prompt=negative_prompt or "",
        num_inference_steps=steps,
        width=width,
        height=height,
        guidance_scale=7.5,
    )
    image = result.images[0]

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    png_bytes = buf.read()
    logger.info("Image generation complete: %d bytes", len(png_bytes))
    return png_bytes


async def generate_image(
    prompt: str,
    negative_prompt: str = "",
    steps: int = IMAGE_GEN_STEPS,
    width: int = IMAGE_GEN_WIDTH,
    height: int = IMAGE_GEN_HEIGHT,
) -> bytes:
    """
    Generate an image from a text prompt using local Stable Diffusion.

    Args:
        prompt:          What to generate (e.g. "a cat on a mountain at sunset").
        negative_prompt: What to avoid (e.g. "blurry, low quality, deformed").
        steps:           Inference steps. More = higher quality, slower. Default 20.
        width/height:    Output image size. Must be multiples of 8. Default 512x512.

    Returns:
        PNG image as bytes.

    Raises:
        ImportError: If diffusers / torch are not installed.
        RuntimeError: If generation fails (e.g. out of memory).
    """
    if not prompt.strip():
        raise ValueError("Image generation prompt cannot be empty.")

    loop = asyncio.get_running_loop()
    try:
        png_bytes = await loop.run_in_executor(
            None,
            _run_generation,
            prompt,
            negative_prompt,
            steps,
            width,
            height,
        )
        return png_bytes
    except RuntimeError as e:
        if "out of memory" in str(e).lower():
            logger.error("GPU out of memory during image generation: %s", e)
            raise RuntimeError(
                "GPU ran out of memory. Try reducing steps or image size, "
                "or set IMAGE_GEN_WIDTH=384 IMAGE_GEN_HEIGHT=384 in .env"
            )
        logger.error("Image generation failed: %s", e)
        raise
