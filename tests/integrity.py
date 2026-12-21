"""Check failure paths with private, disposable copies. Do not write to models/."""
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "desktop"))
import engine
import setup_models

class Integrity(TestCase):
    def test_missing_and_modified_files(self):
        with TemporaryDirectory(dir=".work") as folder:
            f = Path(folder) / "image.onnx"
            with patch.object(setup_models, "MODELS", Path(folder)):
                with self.assertRaises(ValueError):
                    setup_models.verify("image")
                with self.assertRaises(FileNotFoundError):
                    engine._verify_model_file("image", f)
                data = bytearray(engine.IMAGE_MODEL_PATH.read_bytes())
                data[len(data) // 2] ^= 1
                f.write_bytes(data)
                with self.assertRaises(ValueError):
                    setup_models.verify("image")
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    engine._verify_model_file("image", f)
                f.write_bytes(b"bad")
                with self.assertRaises(ValueError):
                    engine._verify_model_file("image", f)

    def test_missing_model_contract(self):
        with patch.object(engine, "_MANIFEST_CACHE", {}):
            with self.assertRaisesRegex(ValueError, "registry"):
                engine._verify_model_file("image", engine.IMAGE_MODEL_PATH)

    def test_short_clip(self):
        with TemporaryDirectory(dir=".work") as folder:
            import av
            import numpy as np
            path = Path(folder) / "still.mp4"
            with av.open(str(path), mode="w") as out:
                stream = out.add_stream("libx264", rate=24)
                stream.width = stream.height = 64
                stream.pix_fmt = "yuv420p"
                frame = av.VideoFrame.from_ndarray(np.zeros((64,64,3), "uint8"), format="rgb24")
                for packet in stream.encode(frame) + stream.encode():
                    out.mux(packet)
            with self.assertRaisesRegex(ValueError, "Too few"):
                engine.analyze(str(path), "video")

if __name__ == "__main__":
    main()
