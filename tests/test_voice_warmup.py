from brain.voice_warmup import warm_voice_engines


class RecordingWarmUp:
    def __init__(self):
        self.calls = 0

    def warm_up(self):
        self.calls += 1


class ExplodingWarmUp:
    def warm_up(self):
        raise RuntimeError("model file is corrupt")


class NoWarmUp:
    pass


def test_warm_up_calls_both_engines():
    stt, tts = RecordingWarmUp(), RecordingWarmUp()
    report = warm_voice_engines(stt=stt, tts=tts)
    assert report == {"stt": "ready", "tts": "ready"}
    assert stt.calls == 1 and tts.calls == 1


def test_warm_up_failure_is_reported_and_not_raised():
    report = warm_voice_engines(stt=ExplodingWarmUp(), tts=NoWarmUp())
    assert report["stt"].startswith("failed: RuntimeError")
    assert report["tts"] == "no warm_up"


def test_warm_up_skips_absent_engines():
    assert warm_voice_engines() == {}
