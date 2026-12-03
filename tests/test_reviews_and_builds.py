from decimal import Decimal
import pytest
from rest_framework import status
from assembly.models import Build


@pytest.mark.django_db
class TestReviews:
    def test_create_and_delete_review_recalculates_rating(
        self, auth_client, other_auth_client, admin_client, am5_cpu
    ):
        r1 = auth_client.post(
            f'/api/v1/parts/{am5_cpu.id}/reviews/',
            {'rating': 5, 'comment': 'Great CPU'},
        )
        assert r1.status_code == status.HTTP_201_CREATED

        r2 = other_auth_client.post(
            f'/api/v1/parts/{am5_cpu.id}/reviews/',
            {'rating': 3, 'comment': 'Okay'},
        )
        assert r2.status_code == status.HTTP_201_CREATED

        am5_cpu.refresh_from_db()
        assert am5_cpu.rating == Decimal('4.00')

        del1 = auth_client.delete(f"/api/v1/reviews/{r1.data['id']}/")
        assert del1.status_code == status.HTTP_204_NO_CONTENT
        am5_cpu.refresh_from_db()
        assert am5_cpu.rating == Decimal('3.00')

        del2 = admin_client.delete(f"/api/v1/reviews/{r2.data['id']}/")
        assert del2.status_code == status.HTTP_204_NO_CONTENT
        am5_cpu.refresh_from_db()
        assert am5_cpu.rating == Decimal('0.00')

    def test_review_negative_cases(self, api_client, auth_client, other_auth_client, am5_cpu):
        anon_post = api_client.post(
            f'/api/v1/parts/{am5_cpu.id}/reviews/',
            {'rating': 5},
        )
        assert anon_post.status_code == status.HTTP_401_UNAUTHORIZED

        bad_rating = auth_client.post(
            f'/api/v1/parts/{am5_cpu.id}/reviews/',
            {'rating': 6},
        )
        assert bad_rating.status_code == status.HTTP_400_BAD_REQUEST

        created = auth_client.post(
            f'/api/v1/parts/{am5_cpu.id}/reviews/',
            {'rating': 4, 'comment': 'Solid'},
        )
        forbidden_del = other_auth_client.delete(f"/api/v1/reviews/{created.data['id']}/")
        assert forbidden_del.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
class TestBuildsAndCompatibility:
    def test_create_valid_build_calculates_metrics_and_share_token(
        self, auth_client, am5_cpu, am5_mobo, ddr5_ram, strong_psu
    ):
        payload = {
            'title': 'My AM5 Gaming PC',
            'is_public': True,
            'items': [
                {'part_id': am5_cpu.id},
                {'part_id': am5_mobo.id, 'quantity': 1},
                {'part_id': ddr5_ram.id, 'quantity': 2},
                {'part_id': strong_psu.id, 'quantity': 1},
            ],
        }
        response = auth_client.post('/api/v1/builds/', payload)
        assert response.status_code == status.HTTP_201_CREATED
        assert Decimal(response.data['total_price']) == Decimal('810.00')
        assert response.data['total_tdp'] == 120
        assert response.data['recommended_psu_watts'] == 144
        assert response.data['share_token']

    def test_build_list_visibility_by_role(
        self, api_client, auth_client, other_auth_client, admin_client, public_build, private_build
    ):
        anon_ids = {item['id'] for item in api_client.get('/api/v1/builds/').data['data']}
        assert public_build.id in anon_ids
        assert private_build.id not in anon_ids

        other_ids = {item['id'] for item in other_auth_client.get('/api/v1/builds/').data['data']}
        assert public_build.id in other_ids
        assert private_build.id not in other_ids

        owner_ids = {item['id'] for item in auth_client.get('/api/v1/builds/').data['data']}
        assert {public_build.id, private_build.id}.issubset(owner_ids)

        admin_ids = {item['id'] for item in admin_client.get('/api/v1/builds/').data['data']}
        assert {public_build.id, private_build.id}.issubset(admin_ids)

    def test_build_patch_and_delete_by_owner(self, auth_client, private_build):
        patch_resp = auth_client.patch(
            f'/api/v1/builds/{private_build.id}/',
            {'title': 'Renamed Private Build'},
        )
        assert patch_resp.status_code == status.HTTP_200_OK
        assert patch_resp.data['title'] == 'Renamed Private Build'

        del_resp = auth_client.delete(f'/api/v1/builds/{private_build.id}/')
        assert del_resp.status_code == status.HTTP_204_NO_CONTENT
        assert not Build.objects.filter(id=private_build.id).exists()

    def test_build_share_positive_and_negative(self, api_client, private_build):
        resp = api_client.get(f'/api/v1/builds/share/{private_build.share_token}/')
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data['id'] == private_build.id

        not_found = api_client.get('/api/v1/builds/share/non-existent-token/')
        assert not_found.status_code == status.HTTP_404_NOT_FOUND

    def test_private_build_access_control(
        self, api_client, other_auth_client, public_build, private_build
    ):
        assert api_client.get(f'/api/v1/builds/{private_build.id}/').status_code == status.HTTP_401_UNAUTHORIZED
        assert other_auth_client.get(f'/api/v1/builds/{private_build.id}/').status_code == status.HTTP_403_FORBIDDEN
        assert (
            other_auth_client.patch(
                f'/api/v1/builds/{private_build.id}/', {'title': 'Hacked'}
            ).status_code
            == status.HTTP_403_FORBIDDEN
        )
        assert (
            other_auth_client.delete(f'/api/v1/builds/{public_build.id}/').status_code
            == status.HTTP_403_FORBIDDEN
        )

    def test_build_compatibility_socket_mismatch(self, auth_client, am4_cpu, am5_mobo):
        response = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Bad Socket Build',
                'items': [
                    {'part_id': am4_cpu.id, 'quantity': 1},
                    {'part_id': am5_mobo.id, 'quantity': 1},
                ],
            },
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert 'compatibility' in response.data['details']

    def test_build_compatibility_ram_type_and_slots(
        self, auth_client, am5_mobo, ddr4_ram, ddr5_ram
    ):
        wrong_ddr = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Wrong DDR Build',
                'items': [
                    {'part_id': am5_mobo.id, 'quantity': 1},
                    {'part_id': ddr4_ram.id, 'quantity': 1},
                ],
            },
        )
        assert wrong_ddr.status_code == status.HTTP_400_BAD_REQUEST
        assert 'compatibility' in wrong_ddr.data['details']

        too_many_sticks = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Too Many Sticks Build',
                'items': [
                    {'part_id': am5_mobo.id, 'quantity': 1},
                    {'part_id': ddr5_ram.id, 'quantity': 3},
                ],
            },
        )
        assert too_many_sticks.status_code == status.HTTP_400_BAD_REQUEST
        assert 'compatibility' in too_many_sticks.data['details']

    def test_build_compatibility_insufficient_psu(self, auth_client, am5_cpu, weak_psu):
        response = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Weak PSU Build',
                'items': [
                    {'part_id': am5_cpu.id, 'quantity': 1},
                    {'part_id': weak_psu.id, 'quantity': 1},
                ],
            },
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert 'compatibility' in response.data['details']

    def test_build_compatibility_duplicate_part_and_two_cpus(
        self, auth_client, am5_cpu, am4_cpu
    ):
        dup_part = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Duplicate Part Build',
                'items': [
                    {'part_id': am5_cpu.id, 'quantity': 1},
                    {'part_id': am5_cpu.id, 'quantity': 1},
                ],
            },
        )
        assert dup_part.status_code == status.HTTP_400_BAD_REQUEST
        assert 'items' in dup_part.data['details']

        two_cpus = auth_client.post(
            '/api/v1/builds/',
            {
                'title': 'Two CPUs Build',
                'items': [
                    {'part_id': am5_cpu.id, 'quantity': 1},
                    {'part_id': am4_cpu.id, 'quantity': 1},
                ],
            },
        )
        assert two_cpus.status_code == status.HTTP_400_BAD_REQUEST
        assert 'compatibility' in two_cpus.data['details']
