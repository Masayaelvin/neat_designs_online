from io import BytesIO
import warnings

from PIL import Image as PILImage
from PIL import ImageOps
from PIL import UnidentifiedImageError

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile


MAX_UPLOAD_SIZE = 2 * 1024 * 1024
MAX_IMAGE_DIMENSION = 2000
MAX_IMAGE_PIXELS = 40_000_000

DISPLAY_MAX_SIZE = (1200, 1200)
THUMBNAIL_MAX_SIZE = (300, 400)

WEBP_QUALITY = 85
SUPPORTED_FORMATS = {"JPEG", "PNG", "WEBP"}


def _prepare_image(uploaded_file):
    """Open, validate and normalize an uploaded image."""
    if uploaded_file.size > MAX_UPLOAD_SIZE:
        raise ValidationError(
            "Image size cannot exceed 2 MB."
        )

    try:
        uploaded_file.seek(0)

        with warnings.catch_warnings():
            warnings.simplefilter(
                "error",
                PILImage.DecompressionBombWarning,
            )

            image = PILImage.open(uploaded_file)

            if image.format not in SUPPORTED_FORMATS:
                raise ValidationError(
                    "Please upload a JPEG, PNG or WebP image."
                )

            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValidationError(
                    "This image has too many pixels to process."
                )

            image.load()
            image = ImageOps.exif_transpose(image)

    except ValidationError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        PILImage.DecompressionBombError,
        PILImage.DecompressionBombWarning,
    ) as exc:
        raise ValidationError(
            "The uploaded file is not a valid supported image."
        ) from exc
    finally:
        uploaded_file.seek(0)

    # Preserve transparency where it exists.
    if image.mode not in ("RGB", "RGBA"):
        if "transparency" in image.info:
            image = image.convert("RGBA")
        else:
            image = image.convert("RGB")

    # Normalize very large dimensions before making derivatives.
    image.thumbnail(
        (MAX_IMAGE_DIMENSION, MAX_IMAGE_DIMENSION),
        PILImage.Resampling.LANCZOS,
    )

    return image


def _create_webp(image, max_size):
    """Create a proportional WebP derivative."""
    derivative = image.copy()

    derivative.thumbnail(
        max_size,
        PILImage.Resampling.LANCZOS,
    )

    buffer = BytesIO()

    derivative.save(
        buffer,
        format="WEBP",
        quality=WEBP_QUALITY,
        method=6,
    )

    return ContentFile(buffer.getvalue())


def generate_image_derivatives(uploaded_file):
    """
    Generate product display and checkout thumbnail images.

    The original upload is not modified.
    """
    image = _prepare_image(uploaded_file)

    return {
        "display_image": _create_webp(
            image,
            DISPLAY_MAX_SIZE,
        ),
        "thumbnail_image": _create_webp(
            image,
            THUMBNAIL_MAX_SIZE,
        ),
    }