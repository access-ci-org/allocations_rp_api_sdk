import pytest
import respx

from support import BASE, Harness, json_response, site_document


@pytest.fixture
def router():
    with respx.mock(base_url=BASE, assert_all_called=False) as mock:
        mock.route(method="GET", path="/v1/me").mock(return_value=json_response(site_document()))
        yield mock


@pytest.fixture(params=["sync", "async"])
def kind(request):
    return request.param


@pytest.fixture
def harness(kind, router):
    return Harness(kind, router)


@pytest.fixture
def make_harness(kind, router):
    def build(**options):
        return Harness(kind, router, **options)

    return build
