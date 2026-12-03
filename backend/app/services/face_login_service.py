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


@lru_cache(maxsize=1)
def _models():
    if not DETECTOR_PATH.is_file() or not RECOGNIZER_PATH.is_file():
        raise FaceVerificationError("Face verification is not available. Please contact support.")
    detector = cv2.FaceDetectorYN.create(
        str(DETECTOR_PATH), "", (320, 320), 0.75, 0.3, 5000,
    )
    recognizer = cv2.FaceRecognizerSF.create(str(RECOGNIZER_PATH), "")
    return detector, recognizer


def _face_feature(image_bytes):
    encoded = np.frombuffer(image_bytes, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None or image.size == 0:
        raise FaceVerificationError("The face photo could not be read. Try again.")
    detector, recognizer = _models()
    height, width = image.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(image)
    if faces is None or len(faces) != 1:
        raise FaceVerificationError("Show one clear face in the camera and try again.")
    x, y, face_width, face_height = faces[0][:4]
    if min(face_width / width, face_height / height) < 0.12:
        raise FaceVerificationError("Move closer so your face is clear, then try again.")
    aligned = recognizer.alignCrop(image, faces[0])
    return recognizer.feature(aligned)


def verify(registration_photo, login_photo):
    """Return similarity score and 1:1 match decision using OpenCV SFace."""
    try:
        detector, recognizer = _models()
        registered = _face_feature(registration_photo)
        login = _face_feature(login_photo)
        score = float(recognizer.match(registered, login, cv2.FaceRecognizerSF_FR_COSINE))
    except FaceVerificationError:
        raise
    except Exception as exc:
        raise FaceVerificationError("Face comparison is temporarily unavailable. Try again.") from exc
    threshold = float(config.FACE_LOGIN_MATCH_THRESHOLD)
    return score, score >= threshold
