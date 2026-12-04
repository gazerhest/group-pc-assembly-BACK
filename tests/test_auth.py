import pytest
from django.contrib.auth.models import User
from rest_framework import status
from rest_framework_simplejwt.tokens import AccessToken


@pytest.mark.django_db
class TestAuthPositive:
    def test_register_success_returns_user_and_tokens(self, api_client):
        payload = {
            'username': 'new_builder',
            'email': 'new_builder@example.com',
            'first_name': 'Dan',
            'last_name': 'Sol',
            'password': 'SecurePassword123!',
            'password_confirmation': 'SecurePassword123!',
        }
        response = api_client.post('/api/v1/auth/register/', payload)

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data['user']['username'] == 'new_builder'
        assert response.data['user']['email'] == 'new_builder@example.com'
        assert 'password' not in response.data['user']
        assert 'access' in response.data
        assert 'refresh' in response.data

        user = User.objects.get(username='new_builder')
        assert user.check_password('SecurePassword123!')

        # already loggged in afrer register
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        logout_resp = api_client.post(
            '/api/v1/auth/logout/',
            {'refresh': response.data['refresh']},
        )
        assert logout_resp.status_code == status.HTTP_200_OK

    def test_login_success(self, api_client, regular_user, admin_user):
        response = api_client.post(
            '/api/v1/auth/login/',
            {'username': regular_user.username, 'password': 'password123'},
        )
        assert response.status_code == status.HTTP_200_OK
        assert 'access' in response.data
        assert 'refresh' in response.data
        regular_token = AccessToken(response.data['access'])
        assert regular_token['username'] == regular_user.username
        assert regular_token['is_staff'] is False

        admin_resp = api_client.post(
            '/api/v1/auth/login/',
            {'username': admin_user.username, 'password': 'password123'},
        )
        assert admin_resp.status_code == status.HTTP_200_OK
        admin_token = AccessToken(admin_resp.data['access'])
        assert admin_token['username'] == admin_user.username
        assert admin_token['is_staff'] is True

    def test_refresh_token_success(self, api_client, regular_user):
        login_resp = api_client.post(
            '/api/v1/auth/login/',
            {'username': regular_user.username, 'password': 'password123'},
        )
        refresh_resp = api_client.post(
            '/api/v1/auth/refresh/',
            {'refresh': login_resp.data['refresh']},
        )
        assert refresh_resp.status_code == status.HTTP_200_OK
        assert 'access' in refresh_resp.data
        assert 'refresh' in refresh_resp.data

    def test_logout_blacklists_refresh_token(self, api_client, regular_user):
        login_resp = api_client.post(
            '/api/v1/auth/login/',
            {'username': regular_user.username, 'password': 'password123'},
        )
        access = login_resp.data['access']
        refresh = login_resp.data['refresh']

        api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        logout_resp = api_client.post(
            '/api/v1/auth/logout/',
            {'refresh': refresh},
        )
        assert logout_resp.status_code == status.HTTP_200_OK

        # blacklist check
        api_client.credentials()
        refresh_resp = api_client.post(
            '/api/v1/auth/refresh/',
            {'refresh': refresh},
        )
        assert refresh_resp.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
class TestAuthNegative:
    def test_register_duplicate_username_and_email(self, api_client, regular_user):
        dup_username = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': regular_user.username.upper(),
                'email': 'unique@example.com',
                'password': 'StrongPassword123!',
                'password_confirmation': 'StrongPassword123!',
            },
        )
        assert dup_username.status_code == status.HTTP_400_BAD_REQUEST
        assert 'username' in dup_username.data['details']

        dup_email = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': 'another_unique_user',
                'email': regular_user.email.upper(),
                'password': 'StrongPassword123!',
                'password_confirmation': 'StrongPassword123!',
            },
        )
        assert dup_email.status_code == status.HTTP_400_BAD_REQUEST
        assert 'email' in dup_email.data['details']

    def test_register_password_mismatch_and_short_password(self, api_client):
        mismatch = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': 'user_mismatch',
                'email': 'mismatch@example.com',
                'password': 'StrongPassword123!',
                'password_confirmation': 'DifferentPassword123!',
            },
        )
        assert mismatch.status_code == status.HTTP_400_BAD_REQUEST
        assert 'password_confirmation' in mismatch.data['details']

        too_short = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': 'user_short',
                'email': 'short@example.com',
                'password': '123',
                'password_confirmation': '123',
            },
        )
        assert too_short.status_code == status.HTTP_400_BAD_REQUEST
        assert 'password' in too_short.data['details']

    def test_register_invalid_username_and_weak_password(self, api_client):
        bad_username = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': 'bad user name',
                'email': 'baduser@example.com',
                'password': 'StrongPassword123!',
                'password_confirmation': 'StrongPassword123!',
            },
        )
        assert bad_username.status_code == status.HTTP_400_BAD_REQUEST
        assert 'username' in bad_username.data['details']

        weak_password = api_client.post(
            '/api/v1/auth/register/',
            {
                'username': 'valid_username',
                'email': 'weakpass@example.com',
                'password': '12345678',
                'password_confirmation': '12345678',
            },
        )
        assert weak_password.status_code == status.HTTP_400_BAD_REQUEST
        assert 'password' in weak_password.data['details']

    def test_login_invalid_credentials(self, api_client, regular_user):
        response = api_client.post(
            '/api/v1/auth/login/',
            {'username': regular_user.username, 'password': 'WrongPassword'},
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_logout_unauthorized_and_invalid_token(self, api_client, auth_client):
        anon_resp = api_client.post('/api/v1/auth/logout/', {'refresh': 'abc'})
        assert anon_resp.status_code == status.HTTP_401_UNAUTHORIZED

        missing_resp = auth_client.post('/api/v1/auth/logout/', {})
        assert missing_resp.status_code == status.HTTP_400_BAD_REQUEST

        bad_token_resp = auth_client.post(
            '/api/v1/auth/logout/',
            {'refresh': 'not-a-valid-jwt'},
        )
        assert bad_token_resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_logout_other_users_refresh_token_forbidden(
        self, api_client, regular_user, other_auth_client
    ):
        login_resp = api_client.post(
            '/api/v1/auth/login/',
            {'username': regular_user.username, 'password': 'password123'},
        )
        response = other_auth_client.post(
            '/api/v1/auth/logout/',
            {'refresh': login_resp.data['refresh']},
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN
