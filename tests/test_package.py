import ap_agent


def test_package_has_version():
    assert isinstance(ap_agent.__version__, str)
    assert ap_agent.__version__ == "0.1.0"
