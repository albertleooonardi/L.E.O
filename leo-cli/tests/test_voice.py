import httpx
import pytest

from leo_cli import voice


ENV = {"LEO_VOICE_URL": "http://x/v1", "LEO_VOICE_API_KEY": "k"}


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def fake_nemo(monkeypatch):
    import sys, types

    calls = []

    class Model:
        def transcribe(self, paths):
            calls.append(paths)
            return [types.SimpleNamespace(text=" fix the login bug ")]

    asr = types.ModuleType("nemo.collections.asr")
    asr.models = types.SimpleNamespace(ASRModel=types.SimpleNamespace(from_pretrained=lambda model_name: Model()))
    for name, mod in (("nemo", types.ModuleType("nemo")), ("nemo.collections", types.ModuleType("nemo.collections")),
                      ("nemo.collections.asr", asr)):
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(voice, "_models", {})
    return calls


def test_settings_default_to_nemo_and_use_a_server_when_given_a_url(fake_nemo):
    assert voice.settings({}) == ("nemo", voice.DEFAULT_NEMO_MODEL)
    assert voice.settings({"LEO_VOICE_URL": "http://localhost:8000/v1/", "LEO_VOICE_MODEL": "small"}) == ("http", "http://localhost:8000/v1", None, "small")


def test_settings_explain_a_missing_nemo(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "nemo.collections.asr", None)
    with pytest.raises(voice.VoiceError, match="NeMo is not installed"):
        voice.settings({})


async def test_transcribe_runs_the_nemo_model(fake_nemo):
    assert await voice.transcribe(b"\0\0" * voice.RATE, {}) == "fix the login bug"
    assert len(fake_nemo) == 1 and fake_nemo[0][0].endswith("voice.wav")


async def test_transcribe_posts_a_wav_and_returns_the_text():
    seen = {}

    def handler(request):
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], request.content
        return httpx.Response(200, json={"text": " fix the login bug "})

    text = await voice.transcribe(b"\0\0" * voice.RATE, ENV, client(handler))
    assert text == "fix the login bug"
    assert seen["url"].endswith("/audio/transcriptions") and seen["auth"] == "Bearer k" and b"RIFF" in seen["body"]


@pytest.mark.parametrize("pcm, response, message", [
    (b"\0\0", httpx.Response(200, json={"text": "x"}), "too short"),
    (b"\0\0" * voice.RATE, httpx.Response(401, text="bad key"), "401"),
    (b"\0\0" * voice.RATE, httpx.Response(200, json={"text": " "}), "No speech"),
])
async def test_transcribe_explains_failures(pcm, response, message):
    with pytest.raises(voice.VoiceError, match=message):
        await voice.transcribe(pcm, ENV, client(lambda request: response))
