# Face verification models

- `face_detection_yunet_2023mar.onnx`: OpenCV Zoo YuNet face detector, used to locate and align one face.
- `face_recognition_sface_2021dec.onnx`: OpenCV Zoo SFace recognizer, used for 1:1 face comparison.

The SFace ONNX file must be the complete Git LFS object (38,696,353 bytes,
SHA-256 `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`).
The small Git LFS pointer text is not a usable model.

Both model files are from the OpenCV Zoo and are Apache-2.0 licensed. Source and model documentation:

- https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet
- https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface

The default cosine threshold follows the OpenCV Zoo SFace example (`0.363`). Set `FACE_LOGIN_MATCH_THRESHOLD` to tune it only after evaluating it on representative, consented enrollment/login samples. Login photos and feature vectors are processed in memory and are not stored.
