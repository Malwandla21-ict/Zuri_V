"""Receiving image uploads: check the type and size, and stream them to disk."""

from pathlib import Path

from fastapi import HTTPException, UploadFile, status

ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def image_extension(image: UploadFile) -> str:
    """The file extension for an upload, or a 415 error if it isn't an image we take."""
    extension = ALLOWED_IMAGE_TYPES.get(image.content_type or "")
    if extension is None:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a JPEG, PNG or WebP image.")
    return extension


async def save_upload(upload: UploadFile, destination: Path, max_mb: int) -> None:
    """Stream the upload to disk in chunks, rejecting files that are too big."""
    max_bytes = max_mb * 1024 * 1024
    written = 0
    try:
        with destination.open("wb") as out:
            while chunk := await upload.read(1024 * 1024):
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE, f"The file is too large. The limit is {max_mb} MB."
                    )
                out.write(chunk)
    except HTTPException:
        destination.unlink(missing_ok=True)
        raise
    if written == 0:
        destination.unlink(missing_ok=True)
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The uploaded file is empty.")
