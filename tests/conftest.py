from decimal import Decimal
import pytest
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from assembly.models import Build, BuildItem, Category, Manufacturer, Part


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def regular_user(db):
    return User.objects.create_user(
        username='test_regular_user',
        email='regular@test.com',
        password='StrongPassword123!',
        is_staff=False,
    )


@pytest.fixture
def other_user(db):
    return User.objects.create_user(
        username='test_other_user',
        email='other@test.com',
        password='StrongPassword123!',
        is_staff=False,
    )


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        username='test_admin_user',
        email='admin@test.com',
        password='StrongPassword123!',
        is_staff=True,
    )


@pytest.fixture
def auth_client(regular_user):
    client = APIClient()
    client.force_authenticate(user=regular_user)
    return client


@pytest.fixture
def other_auth_client(other_user):
    client = APIClient()
    client.force_authenticate(user=other_user)
    return client


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    client.force_authenticate(user=admin_user)
    return client


@pytest.fixture
def categories(db):
    names = ['CPU', 'Motherboard', 'RAM', 'GPU', 'PSU', 'Case', 'Cooler']
    return {
        name.lower(): Category.objects.get_or_create(name=name)[0] for name in names
    }


@pytest.fixture
def manufacturer(db):
    obj, _ = Manufacturer.objects.get_or_create(name='TestBrand')
    return obj


@pytest.fixture
def am5_cpu(db, categories, manufacturer):
    return Part.objects.create(
        title='Test Ryzen 7 AM5',
        category=categories['cpu'],
        manufacturer=manufacturer,
        price=Decimal('300.00'),
        specs={'socket': 'AM5', 'tdp_watts': 120},
    )


@pytest.fixture
def am4_cpu(db, categories, manufacturer):
    return Part.objects.create(
        title='Test Ryzen 5 AM4',
        category=categories['cpu'],
        manufacturer=manufacturer,
        price=Decimal('150.00'),
        specs={'socket': 'AM4', 'tdp_watts': 65},
    )


@pytest.fixture
def am5_mobo(db, categories, manufacturer):
    return Part.objects.create(
        title='Test B650 AM5 Mobo',
        category=categories['motherboard'],
        manufacturer=manufacturer,
        price=Decimal('200.00'),
        specs={'socket': 'AM5', 'memory_type': ['DDR5', 4], 'form_factor': 'ATX'},
    )


@pytest.fixture
def ddr5_ram(db, categories, manufacturer):
    return Part.objects.create(
        title='Test DDR5 32GB Kit',
        category=categories['ram'],
        manufacturer=manufacturer,
        price=Decimal('100.00'),
        specs={'memory_type': ['DDR5', 2]},
    )


@pytest.fixture
def ddr4_ram(db, categories, manufacturer):
    return Part.objects.create(
        title='Test DDR4 16GB Kit',
        category=categories['ram'],
        manufacturer=manufacturer,
        price=Decimal('70.00'),
        specs={'memory_type': ['DDR4', 2]},
    )


@pytest.fixture
def strong_psu(db, categories, manufacturer):
    return Part.objects.create(
        title='Test PSU 750W',
        category=categories['psu'],
        manufacturer=manufacturer,
        price=Decimal('110.00'),
        specs={'power_watts': 750},
    )


@pytest.fixture
def weak_psu(db, categories, manufacturer):
    return Part.objects.create(
        title='Test PSU 100W',
        category=categories['psu'],
        manufacturer=manufacturer,
        price=Decimal('40.00'),
        specs={'power_watts': 100},
    )


@pytest.fixture
def public_build(db, regular_user, am5_cpu, am5_mobo):
    build = Build.objects.create(
        title='Test Public Build',
        author=regular_user,
        total_price=Decimal('500.00'),
        total_tdp=120,
        recommended_psu_watts=144,
        is_public=True,
        share_token='test-public-share-token',
    )
    BuildItem.objects.create(build=build, part=am5_cpu, quantity=1)
    BuildItem.objects.create(build=build, part=am5_mobo, quantity=1)
    return build


@pytest.fixture
def private_build(db, regular_user, am4_cpu):
    build = Build.objects.create(
        title='Test Private Build',
        author=regular_user,
        total_price=Decimal('150.00'),
        total_tdp=65,
        recommended_psu_watts=78,
        is_public=False,
        share_token='test-private-share-token',
    )
    BuildItem.objects.create(build=build, part=am4_cpu, quantity=1)
    return build
