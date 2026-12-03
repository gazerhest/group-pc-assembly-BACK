import json
from decimal import Decimal
from unittest.mock import MagicMock, patch
from urllib.error import URLError
import pytest
from django.core.cache import cache
from rest_framework import status
from assembly.currency import NBU_CACHE_KEY, convert_usd_to_uah, get_usd_to_uah_rate


@patch('assembly.currency.urlopen')
def test_fetch_and_cache_nbu_usd_rate(mock_urlopen):
    cache.clear()
    mock_response = MagicMock()
    mock_response.read.return_value = json.dumps([
        {
            'r030': 840,
            'txt': 'Долар США',
            'rate': 41.25,
            'cc': 'USD',
            'exchangedate': '03.12.2026',
            'special': None,
        }
    ]).encode('utf-8')
    mock_urlopen.return_value.__enter__.return_value = mock_response
    first_result = convert_usd_to_uah(Decimal('100.00'))
    second_result = convert_usd_to_uah(Decimal('100.00'))

    assert first_result == Decimal('4125.00')
    assert second_result == Decimal('4125.00')
    assert mock_urlopen.call_count == 1


@patch('assembly.currency.urlopen', side_effect=URLError('network unreachable'))
def test_nbu_failure_returns_none_and_caches_fallback(mock_urlopen):
    cache.clear()
    assert get_usd_to_uah_rate() is None
    assert get_usd_to_uah_rate() is None
    assert mock_urlopen.call_count == 1


@pytest.mark.django_db
def test_part_detail_and_list_include_price_uah(api_client, am5_cpu):
    cache.set(NBU_CACHE_KEY, Decimal('40.00'))

    detail_resp = api_client.get(f'/api/v1/parts/{am5_cpu.id}/')
    assert detail_resp.status_code == status.HTTP_200_OK
    assert detail_resp.data['price'] == '300.00'
    assert detail_resp.data['price_uah'] == '12000.00'

    list_resp = api_client.get('/api/v1/parts/?search=Test Ryzen 7 AM5')
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.data['data'][0]['price_uah'] == '12000.00'

    cache.set(NBU_CACHE_KEY, None)
    fallback_resp = api_client.get(f'/api/v1/parts/{am5_cpu.id}/')
    assert fallback_resp.status_code == status.HTTP_200_OK
    assert fallback_resp.data['price'] == '300.00'
    assert fallback_resp.data['price_uah'] is None


@pytest.mark.django_db
def test_build_and_build_check_include_uah_prices(api_client, public_build, am5_cpu, am5_mobo):
    cache.set(NBU_CACHE_KEY, Decimal('40.00'))

    build_resp = api_client.get(f'/api/v1/builds/{public_build.id}/')
    assert build_resp.status_code == status.HTTP_200_OK
    assert build_resp.data['total_price'] == '500.00'
    assert build_resp.data['total_price_uah'] == '20000.00'
    item_prices_uah = {item['unit_price_uah'] for item in build_resp.data['items']}
    assert item_prices_uah == {'12000.00', '8000.00'}

    check_resp = api_client.post(
        '/api/v1/builds/check/',
        {
            'items': [
                {'part_id': am5_cpu.id, 'quantity': 1},
                {'part_id': am5_mobo.id, 'quantity': 1},
            ]
        },
    )
    assert check_resp.status_code == status.HTTP_200_OK
    assert check_resp.data['total_price'] == Decimal('500.00')
    assert check_resp.data['total_price_uah'] == Decimal('20000.00')
