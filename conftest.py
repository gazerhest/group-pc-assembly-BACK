from decimal import Decimal
import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from assembly.currency import NBU_CACHE_KEY


@pytest.fixture(autouse=True)
def mock_nbu_rate_cache():
    cache.clear()
    cache.set(NBU_CACHE_KEY, Decimal('41.50'))


@pytest.fixture(scope="function")
def api_client():
    return APIClient()


@pytest.fixture(scope="function")
def regular_user():
    return User.objects.create_user(
        username='regular_user',
        email='user@example.com',
        password='password123',
        is_staff=False,
    )


@pytest.fixture(scope="function")
def other_user():
    return User.objects.create_user(
        username='other_user',
        email='other@example.com',
        password='password123',
        is_staff=False,
    )


@pytest.fixture(scope="function")
def admin_user():
    return User.objects.create_user(
        username='admin_user',
        email='admin@example.com',
        password='password123',
        is_staff=True,
    )


def _authenticate_client(client, user, password):
    login_url = reverse('auth-login')
    tokens = client.post(
        login_url,
        {'username': user.username, 'password': password},
        format='json',
    ).data
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {tokens["access"]}')
    return client


@pytest.fixture(scope="function")
def auth_client(regular_user):
    return _authenticate_client(APIClient(), regular_user, 'password123')


@pytest.fixture(scope="function")
def other_auth_client(other_user):
    return _authenticate_client(APIClient(), other_user, 'password123')


@pytest.fixture(scope="function")
def admin_client(admin_user):
    return _authenticate_client(APIClient(), admin_user, 'password123')
