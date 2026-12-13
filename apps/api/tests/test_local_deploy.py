from pathlib import Path

import yaml


def test_only_loopback_web_port_is_published():
    deploy = Path(__file__).resolve().parents[3] / "deploy"
    config = yaml.safe_load((deploy / "compose.yml").read_text())
    services = config["services"]
    assert set(services) == {"api", "web", "latex-compiler", "document-converter"}
    published = {name: data["ports"] for name, data in services.items() if "ports" in data}
    assert published == {"web": ["127.0.0.1:5173:80"]}
    assert services["api"]["network_mode"] == "service:web"
    proxy = (deploy / "nginx.conf").read_text()
    assert "proxy_set_header Host $http_host;" in proxy
    assert "proxy_pass http://127.0.0.1:8000/;" in proxy
    for name in ("latex-compiler", "document-converter"):
        service = services[name]
        assert service["read_only"]
        assert not service.get("volumes")
        assert all(config["networks"][network]["internal"] for network in service["networks"])
        assert not any("KEY" in key for key in service.get("environment", {}))


def test_converter_profile_is_optional():
    deploy = Path(__file__).resolve().parents[3] / "deploy"
    services = yaml.safe_load((deploy / "compose.yml").read_text())["services"]
    assert services["document-converter"]["profiles"] == ["authoring"]
    assert services["api"]["depends_on"]["document-converter"]["required"] is False
