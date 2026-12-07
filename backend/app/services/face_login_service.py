"""Local face verification for users who explicitly opt in to biometric login.

YuNet locates and aligns one face. SFace produces identity features for a
1:1 comparison. The login image and computed features are never persisted.
"""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from app import config

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "face-verification"
DETECTOR_PATH = MODEL_DIR / "face_detection_yunet_2023mar.onnx"
RECOGNIZER_PATH = MODEL_DIR / "face_recognition_sface_2021dec.onnx"


class FaceVerificationError(ValueError):
    """A face could not be reliably detected or compared."""


class FaceVerificationUnavailable(FaceVerificationError):
    """The server could not load or run its face models."""


@lru_cache(maxsize=1)
def _models():
    if not DETECTOR_PATH.is_file() or not RECOGNIZER_PATH.is_file():
        raise FaceVerificationUnavailable("Face verification is not available. Please contact support.")
    try:
        detector = cv2.FaceDetectorYN.create(
            str(DETECTOR_PATH), "", (320, 320), 0.75, 0.3, 5000,
        )
        recognizer = cv2.FaceRecognizerSF.create(str(RECOGNIZER_PATH), "")
        return detector, recognizer
    except Exception as exc:
        raise FaceVerificationUnavailable("Face verification is temporarily unavailable. Please try again.") from exc


def _face_feature(image_bytes, photo_label="photo"):
    encoded = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise FaceVerificationError("The face photo could not be read. Try again.")
    detector, recognizer = _models()
    height, width = image.shape[:2]
    try:
        detector.setInputSize((width, height))
        _, faces = detector.detect(image)
    except Exception as exc:
        raise FaceVerificationUnavailable("Face detection is temporarily unavailable. Please try again.") from exc
    if faces is None or len(faces) == 0:
        raise FaceVerificationError(
            "We couldn't read a clear face. Center your face, improve the lighting, and try again."
        )
    if len(faces) > 1:
        raise FaceVerificationError(
            f"More than one face was detected in the {photo_label}. "
            "For sign-in, keep other faces and face images out of the frame and try again. "
            "If this is the saved registration selfie, update it in Profile settings or contact support if you cannot sign in."
        )
    x, y, face_width, face_height = faces[0][:4]
    if min(face_width / width, face_height / height) < 0.12:
        raise FaceVerificationError("Your face looks too far away. Move closer and try again.")
    try:
        aligned = recognizer.alignCrop(image, faces[0])
        return recognizer.feature(aligned)
    except Exception as exc:
        raise FaceVerificationUnavailable("Face comparison is temporarily unavailable. Please try again.") from exc


def verify(registration_photo, login_photo):
    """Return similarity score and 1:1 match decision using OpenCV SFace."""
    try:
        detector, recognizer = _models()
        registered = _face_feature(registration_photo, "saved registration selfie")
        login = _face_feature(login_photo, "current sign-in selfie")
        score = float(recognizer.match(registered, login, cv2.FaceRecognizerSF_FR_COSINE))
    except FaceVerificationError:
        raise
    except Exception as exc:
        raise FaceVerificationUnavailable("Face comparison is temporarily unavailable. Please try again.") from exc
    threshold = float(config.FACE_LOGIN_MATCH_THRESHOLD)
    return score, score >= threshold


def validate_face(photo):
    """Reject admin enrollment photos that do not contain one usable face."""
    _face_feature(photo)
