import pytest
from rest_framework import status
from assembly.models import Category, Part


@pytest.mark.django_db
class TestCatalogPositive:
    def test_parts_list_filter_and_search(self, api_client, am5_cpu, am4_cpu, categories):
        response = api_client.get(
            f"/api/v1/parts/?category={categories['cpu'].id}&search=Test Ryzen 7 AM5"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data['total_items'] == 1
        assert response.data['data'][0]['id'] == am5_cpu.id
        assert response.data['data'][0]['title'] == am5_cpu.title

    def test_admin_can_create_update_delete_category_and_part(
        self, admin_client, manufacturer
    ):
        cat_create = admin_client.post(
            '/api/v1/categories/',
            {'name': '  Thermal Paste  ', 'description': 'Cooling paste'},
        )
        assert cat_create.status_code == status.HTTP_201_CREATED
        assert cat_create.data['name'] == 'Thermal Paste'
        cat_id = cat_create.data['id']

        part_create = admin_client.post(
            '/api/v1/parts/',
            {
                'title': 'MX-6 4g',
                'category_id': cat_id,
                'manufacturer_id': manufacturer.id,
                'price': '12.50',
                'specs': {'weight_g': 4},
            },
        )
        assert part_create.status_code == status.HTTP_201_CREATED
        part_id = part_create.data['id']

        part_patch = admin_client.patch(
            f'/api/v1/parts/{part_id}/',
            {'price': '14.00'},
        )
        assert part_patch.status_code == status.HTTP_200_OK
        assert part_patch.data['price'] == '14.00'

        assert admin_client.delete(f'/api/v1/parts/{part_id}/').status_code == status.HTTP_204_NO_CONTENT
        assert admin_client.delete(f'/api/v1/categories/{cat_id}/').status_code == status.HTTP_204_NO_CONTENT
        assert not Category.objects.filter(id=cat_id).exists()

    def test_part_compare_same_category(self, api_client, am5_cpu, am4_cpu):
        response = api_client.get(f'/api/v1/parts/compare/?ids={am5_cpu.id},{am4_cpu.id}')
        assert response.status_code == status.HTTP_200_OK
        assert len(response.data) == 2
        returned_ids = {item['id'] for item in response.data}
        assert returned_ids == {am5_cpu.id, am4_cpu.id}


@pytest.mark.django_db
class TestCatalogNegative:
    def test_catalog_write_permissions(self, api_client, auth_client, categories, manufacturer, am5_cpu):
        part_payload = {
            'title': 'Unauthorized CPU',
            'category_id': categories['cpu'].id,
            'manufacturer_id': manufacturer.id,
            'price': '200.00',
            'specs': {'socket': 'AM5', 'tdp_watts': 65},
        }
        assert api_client.post('/api/v1/categories/', {'name': 'NewCat'}).status_code == status.HTTP_401_UNAUTHORIZED
        assert auth_client.post('/api/v1/categories/', {'name': 'NewCat'}).status_code == status.HTTP_403_FORBIDDEN

        assert api_client.post('/api/v1/parts/', part_payload).status_code == status.HTTP_401_UNAUTHORIZED
        assert auth_client.post('/api/v1/parts/', part_payload).status_code == status.HTTP_403_FORBIDDEN
        assert auth_client.delete(f'/api/v1/parts/{am5_cpu.id}/').status_code == status.HTTP_403_FORBIDDEN

    def test_create_part_invalid_price_and_specs(self, admin_client, categories, manufacturer):
        bad_price = admin_client.post(
            '/api/v1/parts/',
            {
                'title': 'Bad Price CPU',
                'category_id': categories['cpu'].id,
                'manufacturer_id': manufacturer.id,
                'price': '0.00',
                'specs': {'socket': 'AM5', 'tdp_watts': 65},
            },
        )
        assert bad_price.status_code == status.HTTP_400_BAD_REQUEST
        assert 'price' in bad_price.data['details']

        empty_specs = admin_client.post(
            '/api/v1/parts/',
            {
                'title': 'Empty Specs CPU',
                'category_id': categories['cpu'].id,
                'manufacturer_id': manufacturer.id,
                'price': '100.00',
                'specs': {},
            },
        )
        assert empty_specs.status_code == status.HTTP_400_BAD_REQUEST
        assert 'specs' in empty_specs.data['details']

        neg_tdp = admin_client.post(
            '/api/v1/parts/',
            {
                'title': 'Neg TDP CPU',
                'category_id': categories['cpu'].id,
                'manufacturer_id': manufacturer.id,
                'price': '100.00',
                'specs': {'socket': 'AM5', 'tdp_watts': -10},
            },
        )
        assert neg_tdp.status_code == status.HTTP_400_BAD_REQUEST
        assert 'specs' in neg_tdp.data['details']

    def test_delete_protected_category_and_part_in_build_conflict(
        self, admin_client, categories, public_build, am5_cpu
    ):
        cat_del = admin_client.delete(f"/api/v1/categories/{categories['cpu'].id}/")
        assert cat_del.status_code == status.HTTP_409_CONFLICT

        part_del = admin_client.delete(f'/api/v1/parts/{am5_cpu.id}/')
        assert part_del.status_code == status.HTTP_409_CONFLICT
        assert Part.objects.filter(id=am5_cpu.id).exists()

    def test_part_compare_negative(self, api_client, am5_cpu, am5_mobo):
        assert api_client.get('/api/v1/parts/compare/').status_code == status.HTTP_400_BAD_REQUEST
        assert (
            api_client.get(f'/api/v1/parts/compare/?ids={am5_cpu.id},{am5_mobo.id}').status_code
            == status.HTTP_400_BAD_REQUEST
        )
        assert api_client.get('/api/v1/parts/compare/?ids=999999').status_code == status.HTTP_404_NOT_FOUND
