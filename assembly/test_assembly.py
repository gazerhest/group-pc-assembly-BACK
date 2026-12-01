import pytest
from rest_framework import status

from assembly.models import Category, Manufacturer, Part


# Pagination
@pytest.mark.django_db
def test_parts_pagination_positive(api_client):
    response = api_client.get('/api/v1/parts/?page=2&limit=5')
    assert response.status_code == status.HTTP_200_OK
    assert response.data['page'] == 2
    assert response.data['limit'] == 5
    assert response.data['total_items'] == 100
    assert response.data['total_pages'] == 20
    assert len(response.data['data']) == 5


@pytest.mark.django_db
def test_parts_pagination_invalid_params(api_client):
    response = api_client.get('/api/v1/parts/?page=0&limit=-5')
    assert response.status_code == status.HTTP_400_BAD_REQUEST

    response_non_int = api_client.get('/api/v1/parts/?page=abc')
    assert response_non_int.status_code == status.HTTP_400_BAD_REQUEST


# Compatible parts
@pytest.mark.django_db
def test_compatible_parts_filters_motherboards_by_cpu_socket(api_client):
    am5_cpu = Part.objects.filter(category__name='CPU', specs__socket='AM5').first()
    assert am5_cpu is not None

    response = api_client.get(
        f'/api/v1/parts/compatible/?category=Motherboard&selected_ids={am5_cpu.id}'
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data['category'] == 'Motherboard'
    assert response.data['total_items'] > 0
    for item in response.data['data']:
        assert item['specs']['socket'] == 'AM5'


@pytest.mark.django_db
def test_compatible_parts_filters_ram_by_motherboard_ddr_and_quantity(api_client):
    ddr4_mb_4slots = Part.objects.filter(
        category__name='Motherboard',
        specs__memory_type__0='DDR4',
        specs__memory_type__1=4,
    ).first()
    ddr4_kit = Part.objects.filter(
        category__name='RAM',
        specs__memory_type__0='DDR4',
        specs__memory_type__1=2,
    ).first()
    assert ddr4_mb_4slots is not None
    assert ddr4_kit is not None

    response = api_client.get(
        f'/api/v1/parts/compatible/?category=RAM&selected_ids={ddr4_mb_4slots.id},{ddr4_kit.id}'
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.data['total_items'] > 0
    for item in response.data['data']:
        assert item['specs']['memory_type'][0] == 'DDR4'

    # Repeating ddr4_kit.id twice means quantity=2 (4 sticks total on 4-slot motherboard)
    full_slots_response = api_client.get(
        f'/api/v1/parts/compatible/?category=RAM&selected_ids={ddr4_mb_4slots.id},{ddr4_kit.id},{ddr4_kit.id}'
    )
    assert full_slots_response.status_code == status.HTTP_200_OK
    assert full_slots_response.data['total_items'] == 0


@pytest.mark.django_db
def test_compatible_parts_negative_cases(api_client):
    missing_cat = api_client.get('/api/v1/parts/compatible/')
    assert missing_cat.status_code == status.HTTP_400_BAD_REQUEST

    unknown_cat = api_client.get('/api/v1/parts/compatible/?category=NonExistent')
    assert unknown_cat.status_code == status.HTTP_404_NOT_FOUND

    bad_ids = api_client.get('/api/v1/parts/compatible/?category=CPU&selected_ids=abc')
    assert bad_ids.status_code == status.HTTP_400_BAD_REQUEST

    missing_part = api_client.get('/api/v1/parts/compatible/?category=CPU&selected_ids=999999')
    assert missing_part.status_code == status.HTTP_404_NOT_FOUND


# Build check
@pytest.mark.django_db
def test_build_check_compatible_positive(api_client):
    cpu = Part.objects.filter(category__name='CPU', specs__socket='AM5').first()
    mobo = Part.objects.filter(category__name='Motherboard', specs__socket='AM5').first()
    ram = Part.objects.filter(category__name='RAM', specs__memory_type__0='DDR5').first()
    psu = Part.objects.filter(category__name='PSU', specs__power_watts__gte=750).first()

    payload = {
        'items': [
            {'part_id': cpu.id, 'quantity': 1},
            {'part_id': mobo.id, 'quantity': 1},
            {'part_id': ram.id, 'quantity': 1},
            {'part_id': psu.id, 'quantity': 1},
        ]
    }
    response = api_client.post('/api/v1/builds/check/', data=payload, format='json')
    assert response.status_code == status.HTTP_200_OK
    assert response.data['is_compatible'] is True
    assert response.data['errors'] == []
    assert response.data['total_tdp'] == cpu.specs['tdp_watts']
    assert response.data['recommended_psu_watts'] >= response.data['total_tdp']


@pytest.mark.django_db
def test_build_check_incompatible_negative(api_client):
    am5_cpu = Part.objects.filter(category__name='CPU', specs__socket='AM5').first()
    am4_mobo = Part.objects.filter(category__name='Motherboard', specs__socket='AM4').first()

    payload = {
        'items': [
            {'part_id': am5_cpu.id, 'quantity': 1},
            {'part_id': am4_mobo.id, 'quantity': 1},
        ]
    }
    response = api_client.post('/api/v1/builds/check/', data=payload, format='json')
    assert response.status_code == status.HTTP_200_OK
    assert response.data['is_compatible'] is False
    assert len(response.data['errors']) > 0


@pytest.mark.django_db
def test_build_check_invalid_payload(api_client):
    response = api_client.post('/api/v1/builds/check/', data={'items': []}, format='json')
    assert response.status_code == status.HTTP_400_BAD_REQUEST


# Authentication and permissions
@pytest.mark.django_db
def test_create_part_no_auth(api_client):
    category = Category.objects.first()
    manufacturer = Manufacturer.objects.first()
    response = api_client.post(
        '/api/v1/parts/',
        {
            'title': 'Test CPU',
            'category_id': category.id,
            'manufacturer_id': manufacturer.id,
            'price': '200.00',
            'specs': {'socket': 'AM5', 'tdp_watts': 65},
        },
        format='json',
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_create_part_invalid_token(api_client):
    category = Category.objects.first()
    manufacturer = Manufacturer.objects.first()
    api_client.credentials(HTTP_AUTHORIZATION='Bearer invalidtoken')
    response = api_client.post(
        '/api/v1/parts/',
        {
            'title': 'Test CPU',
            'category_id': category.id,
            'manufacturer_id': manufacturer.id,
            'price': '200.00',
            'specs': {'socket': 'AM5', 'tdp_watts': 65},
        },
        format='json',
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_create_part_regular_user_forbidden(auth_client):
    category = Category.objects.first()
    manufacturer = Manufacturer.objects.first()
    response = auth_client.post(
        '/api/v1/parts/',
        {
            'title': 'Test CPU',
            'category_id': category.id,
            'manufacturer_id': manufacturer.id,
            'price': '200.00',
            'specs': {'socket': 'AM5', 'tdp_watts': 65},
        },
        format='json',
    )
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
def test_create_part_admin_allowed(admin_client):
    category = Category.objects.first()
    manufacturer = Manufacturer.objects.first()
    response = admin_client.post(
        '/api/v1/parts/',
        {
            'title': 'Test CPU',
            'category_id': category.id,
            'manufacturer_id': manufacturer.id,
            'price': '200.00',
            'specs': {'socket': 'AM5', 'tdp_watts': 65},
        },
        format='json',
    )
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data['title'] == 'Test CPU'
