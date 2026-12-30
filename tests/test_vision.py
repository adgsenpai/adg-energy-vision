"""Synthetic meter pictures. Accuracy on the real meter is in docs/test-results.md."""
import pytest

from server.demo import fake_photo, write_calibration
from server.vision import MeterReader, ReadError


@pytest.fixture(scope="module")
def reader(tmp_path_factory):
    d = tmp_path_factory.mktemp("cal")
    write_calibration(d)
    return MeterReader(d / "reference.jpg", d / "calibration.json")


@pytest.mark.parametrize("text", ["0.0", "9.8", "36.7", "162.5", "208.9", "777.7", "888.8", "1360.4", "2459.3", "60606.5"])
def test_digits(reader, text):
    r = reader.read(fake_photo(text))
    assert r["text"] == text and r["confidence"] > 0.6


@pytest.mark.parametrize("change", [{"blur": 9}, {"noise": 10}, {"light": 0.5}, {"scale": 0.6, "shift": (300, 100)},
                                    {"angle": 6}, {"scale": 0.75, "angle": -5, "shift": (200, -60), "blur": 4}])
def test_moved_or_worse_photo(reader, change):
    assert reader.read(fake_photo("362.8", **change))["text"] == "362.8"


def test_camera_taken_away(reader):
    with pytest.raises(ReadError):
        reader.read(fake_photo("162.5", light=0.01))
    with pytest.raises(ReadError):
        reader.read(fake_photo("162.5", shift=(-2600, 0)))
    with pytest.raises(ReadError):
        reader.read(b"not a photo")
