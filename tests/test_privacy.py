"""Private projects: which service a request goes to, and which services a private project allows."""
from backend.privacy import allowed, parse, service


def test_service_is_where_the_request_goes():
    assert service({'name': 'OpenRouter · NVIDIA: Nemotron 3 Ultra (free)', 'local': False}) == 'OpenRouter'
    assert service({'name': 'ChatGPT (Codex) · gpt-6-astra', 'local': False}) == 'ChatGPT (Codex)'
    assert service({'name': 'Ollama · llama', 'local': True}) == 'local'


def test_unknown_modes_fail_closed():
    assert parse(None) == {'mode': 'open', 'trusted': []}
    assert parse({'mode': 'secret'}) == {'mode': 'private', 'trusted': []}


def test_only_trusted_services_and_local_models_are_allowed():
    private = parse({'mode': 'private', 'trusted': ['OpenRouter']})
    assert allowed({'name': 'OpenRouter · x', 'local': False}, private)
    assert not allowed({'name': 'Google AI Studio · y', 'local': False}, private)
    assert allowed({'name': 'Ollama · z', 'local': True}, private)
    assert allowed({'name': 'Google AI Studio · y', 'local': False}, parse(None)) and allowed({'name': 'G · y', 'local': False}, None)


def test_service_names_match_whatever_their_case():
    assert allowed({'name': 'OpenRouter · x', 'local': False}, parse({'mode': 'private', 'trusted': ['openrouter']}))
