import numpy as np
import pytest

from app.routers.auth import _has_face_login
from app.services import face_login_service


@pytest.mark.parametrize(
    ("registration_photo", "login_photo", "bad_photo", "expected_label"),
    [
        (b"registration", b"sign-in", b"registration", "saved registration selfie"),
        (b"registration", b"sign-in", b"sign-in", "current sign-in selfie"),
    ],
)
def test_verify_identifies_which_selfie_has_multiple_faces(
    monkeypatch, registration_photo, login_photo, bad_photo, expected_label,
):
    class Detector:
        def setInputSize(self, size):
            pass

        def detect(self, image):
            face_count = 2 if image[0, 0, 0] == bad_photo[0] else 1
            faces = np.zeros((face_count, 15), dtype=np.float32)
            faces[:, :4] = [10, 10, 50, 50]
            return None, faces

    class Recognizer:
        def alignCrop(self, image, face):
            return image

        def feature(self, image):
            return np.ones((1, 4), dtype=np.float32)

        def match(self, registered, login, metric):
            return 1.0

    monkeypatch.setattr(
        face_login_service.cv2,
        "imdecode",
        lambda encoded, *_: np.full((100, 100, 3), encoded[0], dtype=np.uint8),
    )
    monkeypatch.setattr(face_login_service, "_models", lambda: (Detector(), Recognizer()))

    with pytest.raises(face_login_service.FaceVerificationError, match=expected_label):
        face_login_service.verify(registration_photo, login_photo)


def test_profile_face_reference_triggers_face_login_after_google():
    class User:
        face_login_enabled = True
        face_login_image = b"enrolled-face"
        face_login_image_storage_key = None
        face_image = None
        face_image_storage_key = None

    assert _has_face_login(User())
