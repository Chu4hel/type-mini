import numpy as np

from typemini import open_asr


def test_mel_filterbank_shape_and_non_negative():
    bank = open_asr.mel_filterbank()
    assert bank.shape == (161, 64)
    assert bank.dtype == np.float32
    assert float(bank.min()) >= 0.0
    assert (bank.sum(axis=1) > 0).sum() == 160


def test_extract_features_silence_and_short_audio():
    bank = open_asr.mel_filterbank()
    short = open_asr.extract_features(np.zeros(100, dtype=np.float32), bank)
    assert short.shape == (0, 64)
    silence = open_asr.extract_features(np.zeros(1600, dtype=np.float32), bank)
    assert silence.shape == (9, 64)
    np.testing.assert_allclose(silence, np.log(open_asr.LOG_FLOOR), rtol=0, atol=1e-4)


def test_extract_features_golden_snapshot():
    bank = open_asr.mel_filterbank()
    timeline = np.arange(8000, dtype=np.float32) / 16000
    audio = (0.3 * np.sin(2 * np.pi * 440 * timeline)).astype(np.float32)
    features = open_asr.extract_features(audio, bank)
    assert features.shape == (49, 64)
    assert features.dtype == np.float32
    np.testing.assert_allclose(
        features[0, :5], [-10.84546, -9.60159, -9.12885, -9.37211, -7.55077], rtol=0, atol=1e-4
    )
    np.testing.assert_allclose(
        features[0, 20:25], [-9.74418, -10.44615, -11.16767, -11.91386, -12.3449], rtol=0, atol=1e-4
    )
    np.testing.assert_allclose(features[-1, 30:33], [-15.38497, -15.61798, -15.9626], rtol=0, atol=1e-4)


def test_decode_logits_skips_blanks_and_control_tokens():
    vocab = ["<unk>", "пр", "ивет", "<blk>", " мир", "<s>"]
    logits = np.full((5, len(vocab)), -10.0, dtype=np.float32)
    for row, index in enumerate([1, 2, 3, 4, 0]):
        logits[row, index] = 10.0
    assert open_asr.decode_logits(logits, vocab) == "привет мир"
    assert open_asr.decode_logits(np.zeros((0, 3), dtype=np.float32), vocab) == ""
    assert open_asr.decode_logits(None, vocab) == ""
